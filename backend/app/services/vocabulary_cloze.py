"""Fill-the-gap exercises for the word review.

A word card asks "do you know this?", and a learner can answer that by feel. A
gap in a sentence cannot be bluffed: the word has to fit grammatically *and*
mean the right thing, and the three wrong options turn recall into a decision.

The distractors are not three random words. One of them is meant to catch a
learner who half-knows the word — same part of speech, fits the gap, wrong
meaning — and the other two are meant to be clearly wrong, so the exercise has
one real decision in it rather than four guesses.

The sentence is written by the configured model and stored on the entry, so a
word costs one model call ever, for every profile sharing this database.
"""

from __future__ import annotations

import json
import random
import threading
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.engines.exercise.llm import get_provider
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable
from app.models import User, VocabularyCloze, VocabularyEntry
from app.models.vocabulary import CLOZE_GAP
from app.services import vocabulary as vocabulary_service
from app.services.vocabulary import VocabularyError

DISTRACTOR_COUNT = 3
OPTION_COUNT = DISTRACTOR_COUNT + 1
MAX_SENTENCE_CHARS = 400
MAX_OPTION_CHARS = 60

CLOZE_SYSTEM = (
    "You write short English gap-fill exercises for learners, following the "
    "instructions exactly. Answer with JSON only."
)

# Sentences being written right now, so two tabs cannot pay for the same one.
_INFLIGHT: set[int] = set()
_INFLIGHT_LOCK = threading.Lock()


def _claim(entry_id: int) -> bool:
    with _INFLIGHT_LOCK:
        if entry_id in _INFLIGHT:
            return False
        _INFLIGHT.add(entry_id)
        return True


def _release(entry_id: int) -> None:
    with _INFLIGHT_LOCK:
        _INFLIGHT.discard(entry_id)


def _normalise(value: str | None) -> str:
    """Compare options the way a learner reads them, not byte for byte."""

    return " ".join((value or "").split()).casefold()


def build_or_get(
    db: Session,
    *,
    entry_id: int,
    settings: Settings,
    provider=None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Return the exercise for a word, writing it the first time it is needed.

    The options are shuffled on every call, so a learner who retries the card
    does not learn "the answer is the second button".
    """

    entry = db.get(VocabularyEntry, entry_id)
    if entry is None or not entry.active:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")

    cloze = db.scalar(
        select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
    )
    if cloze is None:
        if not _claim(entry_id):
            # Another request is writing this one; report it rather than
            # spending a second model call on the same sentence.
            raise VocabularyError(
                "This exercise is still being written. Try again in a moment.",
                code="cloze_pending",
            )
        try:
            # Re-check under the claim: the other request may have just finished.
            cloze = db.scalar(
                select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
            )
            if cloze is None:
                cloze = _write(db, entry, provider or get_provider(settings))
        finally:
            _release(entry_id)

    return _payload(entry, cloze, rng=rng, include_answer=False)


def answer(
    db: Session,
    user: User,
    *,
    entry_id: int,
    choice: str,
) -> dict[str, Any]:
    """Grade one choice and move the spaced-repetition schedule accordingly.

    Grading happens here rather than in the browser for the same reason every
    other exercise in the app is graded on the server: the answer key is not
    something a client should be trusted with, and `review_word` already knows
    how to turn a right or wrong answer into an interval.
    """

    entry = db.get(VocabularyEntry, entry_id)
    if entry is None or not entry.active:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")

    cloze = db.scalar(
        select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
    )
    if cloze is None:
        raise VocabularyError(
            "This word has no gap exercise yet. Open it again to write one.",
            code="cloze_missing",
        )

    correct = _normalise(choice) == _normalise(cloze.answer)
    graded = vocabulary_service.review_word(
        db, user, entry_id=entry_id, result="known" if correct else "forgot"
    )
    payload = _payload(entry, cloze, include_answer=True)
    payload["correct"] = correct
    payload["choice"] = choice
    payload["review"] = graded
    return payload


def reset(db: Session, *, entry_id: int) -> None:
    """Forget a generated exercise, which is what a retry after a bad one means."""

    cloze = db.scalar(
        select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
    )
    if cloze is not None:
        db.delete(cloze)
        db.commit()


def _payload(
    entry: VocabularyEntry,
    cloze: VocabularyCloze,
    *,
    rng: random.Random | None = None,
    include_answer: bool,
) -> dict[str, Any]:
    distractors = _load_distractors(cloze)
    options = [cloze.answer, *distractors]
    (rng.shuffle if rng is not None else random.shuffle)(options)

    payload: dict[str, Any] = {
        "entry_id": entry.id,
        "level": entry.cefr_level,
        "part_of_speech": entry.part_of_speech,
        "topic": entry.topic,
        "sentence": cloze.sentence,
        "gap": CLOZE_GAP,
        "options": options,
        "option_count": len(options),
        "source": cloze.source,
    }
    if include_answer:
        # Only after grading: the word itself is the answer, so showing it
        # before would give the exercise away.
        payload["answer"] = cloze.answer
        payload["word"] = entry.display
        payload["definition"] = entry.definition
        payload["example"] = entry.example
    return payload


def _load_distractors(cloze: VocabularyCloze) -> list[str]:
    try:
        raw = json.loads(cloze.distractors)
    except (TypeError, ValueError):
        return []
    return [str(value) for value in raw] if isinstance(raw, list) else []


def _write(
    db: Session, entry: VocabularyEntry, llm
) -> VocabularyCloze:
    complete = getattr(llm, "complete_json", None)
    if complete is None:
        raise VocabularyError(
            "The configured provider cannot write gap exercises. Set "
            "CAMBRIDGE_LLM_PROVIDER to deepseek.",
            code="provider_unsupported",
        )

    try:
        raw = complete(_prompt(entry), system=CLOZE_SYSTEM)
    except ExerciseGenerationUnavailable as exc:
        raise VocabularyError(str(exc), code="provider_error") from exc
    if not isinstance(raw, dict):
        raise VocabularyError(
            "The provider did not return a JSON object.", code="provider_error"
        )

    sentence, answer, distractors = _validated(raw, entry)

    cloze = VocabularyCloze(
        entry_id=entry.id,
        sentence=sentence,
        answer=answer,
        distractors=json.dumps(distractors, ensure_ascii=False),
        source=f"ai:{getattr(llm, 'name', 'unknown')}/{getattr(llm, 'model', 'unknown')}",
    )
    db.add(cloze)
    db.commit()
    db.refresh(cloze)
    return cloze


def _validated(
    raw: dict[str, Any], entry: VocabularyEntry
) -> tuple[str, str, list[str]]:
    """Trust nothing the model wrote; reject anything the exercise needs.

    A gap exercise with the wrong answer in the gap, or with two identical
    options, is worse than no exercise: it teaches the wrong thing and the
    learner cannot tell it is broken.
    """

    sentence = " ".join(str(raw.get("sentence") or "").split())
    if not sentence:
        raise VocabularyError(
            "The provider returned no sentence for this word.", code="provider_error"
        )
    if CLOZE_GAP not in sentence:
        raise VocabularyError(
            f"The provider's sentence for '{entry.display}' has no {CLOZE_GAP} gap.",
            code="provider_error",
        )
    if len(sentence) > MAX_SENTENCE_CHARS:
        raise VocabularyError(
            "The provider's sentence is too long to display.", code="provider_error"
        )

    answer = " ".join(str(raw.get("answer") or entry.display).split())
    if not answer or len(answer) > MAX_OPTION_CHARS:
        raise VocabularyError(
            "The provider returned no usable answer.", code="provider_error"
        )
    # The sentence must not still contain the word somewhere else, or the gap is
    # a formality and the answer is printed in the sentence.
    remainder = sentence.replace(CLOZE_GAP, " ")
    if _normalise(answer) and _normalise(answer) in _normalise(remainder):
        raise VocabularyError(
            "The provider left the answer elsewhere in the sentence.",
            code="provider_error",
        )

    raw_distractors = raw.get("distractors")
    if not isinstance(raw_distractors, list):
        raise VocabularyError(
            "The provider returned no wrong options.", code="provider_error"
        )

    seen = {_normalise(answer)}
    distractors: list[str] = []
    for candidate in raw_distractors:
        option = " ".join(str(candidate or "").split())
        key = _normalise(option)
        if not option or len(option) > MAX_OPTION_CHARS or key in seen:
            continue
        seen.add(key)
        distractors.append(option)

    if len(distractors) != DISTRACTOR_COUNT:
        raise VocabularyError(
            f"The provider returned {len(distractors)} usable wrong options and "
            f"{DISTRACTOR_COUNT} are needed. Try again.",
            code="provider_error",
        )
    return sentence, answer, distractors


def _prompt(entry: VocabularyEntry) -> str:
    sense = " / ".join(
        part
        for part in (entry.part_of_speech, entry.guideword and f"({entry.guideword})")
        if part
    )
    definition = entry.definition or "(not available)"
    return (
        f"Headword: {entry.display}\n"
        f"Part of speech: {sense or 'unknown'}\n"
        f"CEFR level: {entry.cefr_level}\n"
        f"Meaning: {definition}\n\n"
        f"Write ONE natural sentence at {entry.cefr_level} level that uses the "
        f"headword in this exact sense, then replace the headword with "
        f"{CLOZE_GAP}. The rest of the sentence, including any article or "
        f"preposition that belongs to it, must stay grammatical for all four "
        "options; do not leave the headword anywhere else in the sentence.\n\n"
        f"Then write exactly {DISTRACTOR_COUNT} wrong options to fill that gap:\n"
        "- two that cannot work in that sentence at all: a different word class, "
        "or a meaning that makes the sentence impossible. Not a synonym, and not "
        "a word that would also fit the gap.\n"
        "- one that is a real trap: the same word class as the answer, "
        "grammatically possible in the gap, and wrong only because of its "
        "meaning.\n"
        "The options must be single words or short phrases, never sentences, and "
        "must never repeat the answer. Only one option may be correct.\n\n"
        'Answer as {"sentence": "...", "answer": "...", "distractors": ["...", '
        '"...", "..."]}.'
    )
