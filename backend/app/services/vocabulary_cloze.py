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
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Iterable, NamedTuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.db import SessionLocal
from app.engines.exercise.llm import get_provider
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable
from app.models import User, VocabularyCloze, VocabularyEntry
from app.models.vocabulary import CLOZE_GAP, DEFAULT_DIFFICULTY, DIFFICULTIES
from app.services import vocabulary as vocabulary_service
from app.services.vocabulary import VocabularyError

DISTRACTOR_COUNT = 3
OPTION_COUNT = DISTRACTOR_COUNT + 1
MAX_SENTENCE_CHARS = 400
MAX_OPTION_CHARS = 60
# Hard sentences are pickier: all three options have to be plausible, so more of
# them turn out to also fit the sentence and get rejected. One extra attempt is
# cheaper than a card that fails after a learner has waited for it.
STANDARD_MAX_ATTEMPTS = 2
HARD_MAX_ATTEMPTS = 3
# How many upcoming cards to write ahead. A learner reading the sentence and the
# options spends a few seconds per card, and one sentence takes a few seconds to
# write, so a window of three was not enough: answering quickly outran it and the
# next card waited anyway. The window covers most of a session, and a session is
# at most MAX_SESSION cards. Nothing is written for a word the session did not
# choose, and every sentence is cached for good, so an abandoned session leaves
# work that the next visit reuses rather than waste.
PREFETCH_AHEAD = 8
# Sentences written at the same time by the prefetch. One after another falls
# behind a learner who answers quickly; more than a handful upsets SQLite's
# write lock and gains little.
PREFETCH_WORKERS = 3
# How long a request waits for a sentence another request is already writing.
# Generous on purpose: the alternative is either a duplicate model call or an
# error on a card the learner is looking at.
WAIT_TIMEOUT_SECONDS = 40.0

CLOZE_SYSTEM = (
    "You write short English gap-fill exercises for learners, following the "
    "instructions exactly. Answer with JSON only."
)

VERIFY_SYSTEM = (
    "You check English gap-fill exercises for a single correct answer. Be strict "
    "about meaning: a word that makes the sentence true is a fitting word even "
    "when it is not the original. Answer with JSON only."
)

# How many times to ask for a new sentence when the one that came back has more
# than one fitting option. Bounded so a bad word cannot loop.
MAX_ATTEMPTS = STANDARD_MAX_ATTEMPTS

# Sentences being written right now, so two tabs cannot pay for the same one.
# Keyed by (entry, difficulty): the two are different exercises and may be
# written at the same time without either blocking the other.
_INFLIGHT: set[tuple[int, str]] = set()
_INFLIGHT_LOCK = threading.Lock()


def _difficulty(value: str | None) -> str:
    """Validate the requested mode, defaulting to the standard exercise."""

    chosen = (value or DEFAULT_DIFFICULTY).strip().lower()
    if chosen not in DIFFICULTIES:
        raise VocabularyError(
            f"Unknown exercise difficulty '{value}'.", code="invalid_difficulty"
        )
    return chosen


def _claim(entry_id: int, difficulty: str) -> bool:
    key = (entry_id, difficulty)
    with _INFLIGHT_LOCK:
        if key in _INFLIGHT:
            return False
        _INFLIGHT.add(key)
        return True


def _release(entry_id: int, difficulty: str) -> None:
    with _INFLIGHT_LOCK:
        _INFLIGHT.discard((entry_id, difficulty))


def _normalise(value: str | None) -> str:
    """Compare options the way a learner reads them, not byte for byte."""

    return " ".join((value or "").split()).casefold()


def build_or_get(
    db: Session,
    *,
    entry_id: int,
    settings: Settings,
    difficulty: str = DEFAULT_DIFFICULTY,
    provider=None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """Return the exercise for a word, writing it the first time it is needed.

    ``difficulty`` selects between two different exercises: the standard one, whose
    wrong options can mostly be ruled out at a glance, and the hard one, where
    every option fits the grammar and only close knowledge of the word decides.
    They are cached separately, so turning the option on never destroys the
    sentence a learner already had.

    The options are shuffled on every call, so a learner who retries the card
    does not learn "the answer is the second button".
    """

    mode = _difficulty(difficulty)
    entry = db.get(VocabularyEntry, entry_id)
    if entry is None or not entry.active:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")

    cloze = db.scalar(
        select(VocabularyCloze).where(
            VocabularyCloze.entry_id == entry_id,
            VocabularyCloze.difficulty == mode,
        )
    )
    if cloze is None:
        if not _claim(entry_id, mode):
            # Another request is already writing this one, almost always the
            # prefetch. Waiting is the right answer: the learner has this card
            # on screen and the sentence is seconds away, so an error here would
            # be a worse experience than a short pause for something that is
            # already being paid for.
            cloze = _wait_for_cloze(db, entry_id, mode)
            if cloze is None:
                raise VocabularyError(
                    "This exercise is taking longer than expected. Try again in a moment.",
                    code="cloze_pending",
                )
        else:
            try:
                # Re-check under the claim: the other request may have just finished.
                cloze = db.scalar(
                    select(VocabularyCloze).where(
                        VocabularyCloze.entry_id == entry_id,
                        VocabularyCloze.difficulty == mode,
                    )
                )
                if cloze is None:
                    cloze = _write(db, entry, provider or get_provider(settings), mode)
            finally:
                _release(entry_id, mode)

    return _payload(entry, cloze, rng=rng, include_answer=False)


def _wait_for_cloze(
    db: Session, entry_id: int, difficulty: str, timeout: float = WAIT_TIMEOUT_SECONDS
) -> VocabularyCloze | None:
    """Block until another request stores this sentence, or give up."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        # A rollback ends the read transaction, so the next read can see what the
        # other connection committed instead of this session's first snapshot.
        db.rollback()
        cloze = db.scalar(
            select(VocabularyCloze).where(
                VocabularyCloze.entry_id == entry_id,
                VocabularyCloze.difficulty == difficulty,
            )
        )
        if cloze is not None:
            return cloze
        time.sleep(0.25)
    return None


def prefetch(
    entry_ids: Iterable[int], difficulty: str = DEFAULT_DIFFICULTY
) -> int:
    """Write the sentences the next cards will need, after the reply is sent.

    This is only worth doing because the learner chose Fill the gap: every card
    in the session will need a sentence, so it is not a guess about what they
    might study. Writing three at a time is what keeps up with a learner who
    answers quickly; done one after another, the queue falls behind and the later
    cards wait exactly as they did before.

    Failures are swallowed on purpose. This runs in a thread with nobody waiting
    for it, and the card asks for the same sentence when it is opened if this did
    not manage to write it.
    """

    try:
        mode = _difficulty(difficulty)
    except VocabularyError:
        return 0

    # Hard sentences are billed like any other, so a stale client must not be able
    # to queue them for a whole list of words it is not going to reach.
    ids = list(dict.fromkeys(entry_ids))[:PREFETCH_AHEAD]
    if not ids:
        return 0

    try:
        llm = get_provider(get_settings())
    except Exception:  # a misconfigured provider must not break the review
        return 0
    if getattr(llm, "complete_json", None) is None:
        return 0

    claimed = [entry_id for entry_id in ids if _claim(entry_id, mode)]
    if not claimed:
        return 0

    written = 0
    try:
        # Bounded: SQLite tolerates a few concurrent short writes, and the
        # provider is happier with a handful of requests than with eight.
        with ThreadPoolExecutor(max_workers=min(PREFETCH_WORKERS, len(claimed))) as pool:
            for result in pool.map(
                lambda entry_id: _write_one(entry_id, llm, mode), claimed
            ):
                written += 1 if result else 0
    finally:
        for entry_id in claimed:
            _release(entry_id, mode)
    return written


def _write_one(entry_id: int, llm, difficulty: str) -> bool:
    """Write one prefetched sentence, swallowing every failure."""

    try:
        with SessionLocal() as db:
            if db.scalar(
                select(VocabularyCloze).where(
                    VocabularyCloze.entry_id == entry_id,
                    VocabularyCloze.difficulty == difficulty,
                )
            ) is not None:
                return False
            entry = db.get(VocabularyEntry, entry_id)
            if entry is None or not entry.active:
                return False
            _write(db, entry, llm, difficulty)
            return True
    except Exception:
        # A bad sentence for a card nobody has opened yet must not turn into an
        # error anywhere; the request that needs it will retry.
        return False


def answer(
    db: Session,
    user: User,
    *,
    entry_id: int,
    choice: str,
    difficulty: str = DEFAULT_DIFFICULTY,
) -> dict[str, Any]:
    """Grade one choice and move the spaced-repetition schedule accordingly.

    Grading happens here rather than in the browser for the same reason every
    other exercise in the app is graded on the server: the answer key is not
    something a client should be trusted with, and `review_word` already knows
    how to turn a right or wrong answer into an interval.

    ``difficulty`` is required to identify which of the two sentences for the
    word is being graded; defaulting silently would grade the learner against an
    exercise they were never shown.
    """

    mode = _difficulty(difficulty)
    entry = db.get(VocabularyEntry, entry_id)
    if entry is None or not entry.active:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")

    cloze = db.scalar(
        select(VocabularyCloze).where(
            VocabularyCloze.entry_id == entry_id,
            VocabularyCloze.difficulty == mode,
        )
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


def reset(db: Session, *, entry_id: int, difficulty: str = DEFAULT_DIFFICULTY) -> None:
    """Forget a generated exercise, which is what a retry after a bad one means.

    Only the exercise the learner was looking at goes: the other difficulty is a
    different sentence and there is no reason to make them pay for it again.
    """

    mode = _difficulty(difficulty)
    cloze = db.scalar(
        select(VocabularyCloze).where(
            VocabularyCloze.entry_id == entry_id,
            VocabularyCloze.difficulty == mode,
        )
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
        "difficulty": cloze.difficulty,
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
    db: Session, entry: VocabularyEntry, llm, difficulty: str
) -> VocabularyCloze:
    complete = getattr(llm, "complete_json", None)
    if complete is None:
        raise VocabularyError(
            "The configured provider cannot write gap exercises. Set "
            "CAMBRIDGE_LLM_PROVIDER to deepseek.",
            code="provider_unsupported",
        )

    attempts = HARD_MAX_ATTEMPTS if difficulty == "hard" else STANDARD_MAX_ATTEMPTS
    # Structural checks catch a broken sentence; they cannot catch a sentence
    # where a second option is also true ("The apple is ___" with both red and
    # blue offered). That needs a second pass with the finished options in front
    # of it, because the model that wrote them is blind to its own ambiguity.
    last_reason = "the provider returned no usable exercise"
    for _ in range(attempts):
        try:
            raw = complete(_prompt(entry, difficulty), system=CLOZE_SYSTEM)
        except ExerciseGenerationUnavailable as exc:
            raise VocabularyError(str(exc), code="provider_error") from exc
        if not isinstance(raw, dict):
            last_reason = "the provider did not return a JSON object"
            continue

        try:
            sentence, answer, distractors = _validated(raw, entry)
        except VocabularyError as exc:
            # A broken shape is worth one more attempt too: a missing gap is
            # usually bad luck rather than this word being impossible.
            last_reason = str(exc)
            continue

        # One repair round per sentence: the sentence is usually good and only a
        # distractor is wrong, so replacing that option is cheaper and keeps the
        # natural sentence that the model already wrote.
        for round_index in range(2):
            report = _fitting_options(
                complete, sentence, [answer, *distractors], offset=entry.id
            )
            if report is None or report.fitting == {answer}:
                # `None` means the check itself could not be read. The exercise
                # has passed every structural rule by this point, so it is
                # accepted rather than turning a flaky check into a broken mode.
                cloze = VocabularyCloze(
                    entry_id=entry.id,
                    difficulty=difficulty,
                    sentence=sentence,
                    answer=answer,
                    distractors=json.dumps(distractors, ensure_ascii=False),
                    source=(
                        f"ai:{getattr(llm, 'name', 'unknown')}/"
                        f"{getattr(llm, 'model', 'unknown')}"
                    ),
                )
                db.add(cloze)
                db.commit()
                db.refresh(cloze)
                return cloze

            # If the intended answer itself was reported as not fitting, the
            # sentence is the problem and no distractor swap can save it.
            if answer not in report.fitting:
                last_reason = f"'{answer}' does not fit its own sentence"
                break

            spare = [option for option in distractors if option in report.fitting]
            if round_index == 1 or not spare:
                last_reason = f"{len(report.fitting)} of the four options fit the gap"
                break

            replacements = _replacement_distractors(
                complete,
                sentence,
                answer,
                [*distractors],
                len(spare),
                difficulty,
            )
            if replacements is None:
                last_reason = f"{len(report.fitting)} of the four options fit the gap"
                break
            distractors = [
                option for option in distractors if option not in spare
            ] + replacements

    raise VocabularyError(
        f"Could not write an exercise for '{entry.display}' with a single correct "
        f"answer ({last_reason}). Try again.",
        code="provider_error",
    )


def _replacement_distractors(
    complete,
    sentence: str,
    answer: str,
    existing: list[str],
    count: int,
    difficulty: str,
) -> list[str] | None:
    """Ask for new wrong options to replace ones that turned out to fit."""

    # A hard exercise keeps being hard when an option is replaced: asking for
    # something "that can be ruled out immediately" would quietly turn the card
    # back into the standard one.
    requirement = (
        "Each one must fit the grammar of the gap perfectly and be plausible at "
        "first glance, yet be wrong in this sentence for a precise reason: the "
        "collocation, the dependent preposition, countability or transitivity, "
        "the register, or a difference in meaning that only the sentence's own "
        "cue settles. Do not offer an option that would also make the sentence "
        "true, and do not reuse any option listed above."
        if difficulty == "hard"
        else (
            "Each one must be both ungrammatical in the gap and untrue of the "
            "sentence, so it can be ruled out immediately. Do not offer a synonym "
            "of the answer or another word that would also make the sentence "
            "true, and do not reuse any option listed above."
        )
    )
    prompt = (
        f"Sentence with a gap:\n{sentence}\n\n"
        f"The word that belongs in the gap is: {answer}\n"
        f"Options already used, which are all wrong: {', '.join(existing)}\n\n"
        f"Write {count} more wrong option(s) for that gap. {requirement}\n\n"
        'Answer as {"distractors": ["..."]}.'
    )
    try:
        raw = complete(prompt, system=CLOZE_SYSTEM)
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    proposed = raw.get("distractors")
    if not isinstance(proposed, list):
        return None

    seen = {_normalise(answer), *(_normalise(option) for option in existing)}
    cleaned: list[str] = []
    for candidate in proposed:
        option = " ".join(str(candidate or "").split())
        key = _normalise(option)
        if not option or len(option) > MAX_OPTION_CHARS or key in seen:
            continue
        seen.add(key)
        cleaned.append(option)
    return cleaned[:count] if len(cleaned) >= count else None


class _FitReport(NamedTuple):
    """What the verification pass saw: which letters fit, mapped to words."""

    fitting: set[str]


def _fitting_options(
    complete, sentence: str, options: list[str], *, offset: int = 0
) -> _FitReport | None:
    """Report which options fit the gap, as words rather than letters.

    The answer is passed first but *shown* in a rotated position. A checker that
    always replies "A" is the obvious failure mode, and with the answer pinned to
    the first slot that reply looks correct; rotating makes it wrong for three
    words in four. Letters instead of words keep the wording out of the decision.
    """

    letters = "ABCD"
    ordered = options[offset % len(options) :] + options[: offset % len(options)]
    listed = "\n".join(
        f"{letter}. {option}" for letter, option in zip(letters, ordered)
    )
    prompt = (
        f"Sentence with a gap:\n{sentence}\n\n"
        f"Options:\n{listed}\n\n"
        "Which of these options could fill the gap so that the sentence is both "
        "grammatical and true? Count a word that would also make sense, even if it "
        "is not the word the sentence was written for. Watch the tense and the "
        "grammar, not only the meaning. Do not judge quality or style, only "
        "whether the sentence would be correct.\n\n"
        'Answer as {"fitting": ["A"]} with the letters that fit.'
    )
    try:
        raw = complete(prompt, system=VERIFY_SYSTEM)
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    reported = raw.get("fitting")
    if not isinstance(reported, list):
        return None

    fitting = {
        ordered[letters.index(letter)]
        for letter in (
            str(value).strip().upper()[:1] for value in reported
        )
        if letter in letters
    }
    return _FitReport(fitting=fitting) if fitting else None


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


def _prompt(entry: VocabularyEntry, difficulty: str = DEFAULT_DIFFICULTY) -> str:
    sense = " / ".join(
        part
        for part in (entry.part_of_speech, entry.guideword and f"({entry.guideword})")
        if part
    )
    definition = entry.definition or "(not available)"
    # The two modes differ only in what the wrong options are allowed to look
    # like. The sentence, the answer and the "exactly one option" rule are the
    # same, because a hard exercise that is ambiguous is a broken exercise.
    if difficulty == "hard":
        options_brief = (
            f"Then write exactly {DISTRACTOR_COUNT} wrong options to fill that gap, "
            "and make the exercise hard on purpose:\n"
            "- every wrong option must belong to the same word class as the answer "
            "and be grammatically possible in the gap, so none of them can be "
            "eliminated on grammar alone;\n"
            "- each one must be a word learners genuinely confuse with the answer: "
            "a near-synonym, a word from the same family, or a word that "
            "collocates with something similar;\n"
            "- each one must be wrong for a precise, subtle reason the sentence "
            "itself reveals: a fixed collocation, a dependent preposition, "
            "countability or transitivity, register, or a shade of meaning "
            "(intensity, formality, positive or negative connotation) that the "
            "cue in the sentence rules out;\n"
            "- build the sentence so that cue is present. A collocation or a "
            "dependent preposition is ideal, because it decides the answer "
            "without spelling it out;\n"
            "- no wrong option may be a word that would also make the sentence "
            "true or equally natural.\n"
            "A learner must know the word to answer this; eliminating absurd "
            "options must not be enough."
        )
    else:
        options_brief = (
            f"Then write exactly {DISTRACTOR_COUNT} wrong options to fill that gap:\n"
            "- two that cannot work in that sentence at all: a different word class, "
            "or a meaning that makes the sentence impossible. Not a synonym, and not "
            "a word that would also fit the gap.\n"
            "- one that is a real trap: the same word class as the answer, "
            "grammatically possible in the gap, and wrong only because of its "
            "meaning.\n"
            "The options must be single words or short phrases, never sentences, and "
            "must never repeat the answer. Only one option may be correct."
        )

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
        "The sentence must make exactly one option possible. If the headword is a "
        "colour, a number, a name or anything else where several words would all "
        "be true of the sentence, add a detail that pins the exact word (for "
        "example 'Her dress was a deep ___' for 'blue'), or choose distractors "
        "from a different area entirely. Never offer a second word that would "
        "also make the sentence true.\n\n"
        f"{options_brief}\n\n"
        'Answer as {"sentence": "...", "answer": "...", "distractors": ["...", '
        '"...", "..."]}.'
    )
