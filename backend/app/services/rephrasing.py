"""Rephrasing practice: Cambridge key word transformations.

Each structure in the catalogue is one transformation the exam expects. Practising
it means generating, for that structure, a set of items in the Part 4 format:

    In:   I have never seen such a beautiful sunset.
    Word: NEVER
    Out:  ________________ such a beautiful sunset.

The exercise is stored as a normal `Exercise` of type KEY_WORD_TRANSFORMATION
attached to the grammar topics the items actually test, so correction, the error
bank and the statistics all work without a parallel code path.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Collection
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import PROMPT_VERSION, VALIDATOR_VERSION
from app.engines.exercise.llm import get_provider
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable
from app.engines.exercise.validator import validate_exercise
from app.models import (
    AnswerKey,
    Attempt,
    Exercise,
    ExerciseItem,
    ExamType,
    RephrasingStructure,
    Topic,
)
from app.models.vocabulary import CLOZE_GAP

ITEMS_PER_EXERCISE = 6
MAX_ITEMS = 10
# How many structures one request may ask for. The adaptive planner needs a
# couple of them; anything larger would be a different feature.
MAX_PICKS = 5

REPHRASING_SYSTEM = """You are an experienced Cambridge English item writer \
writing Use of English Part 4 (key word transformations).

For each item you are given a first sentence, and the learner must complete a
second sentence so that it means the same thing, using the given word, without
changing that word.

Rules you must follow:
- The second sentence must keep the same meaning as the first, exactly.
- The key word is printed in capitals and must be used as given; it may not be
  changed in any way, and it must appear inside the gap.
- Between two and five words go in the gap, never more. Contracted forms count as
  two words.
- The prompt item shows the second sentence with the answer removed and replaced
  by "___", and names the key word.
- Give every answer a learner could reasonably produce, not only your favourite:
  list all accepted variants in "answers".
- Exactly one transformation must be possible. If the gap could be filled in two
  different ways with different meanings, throw the item away and write another.
- The explanation states the grammar or lexis being tested and why the answer
  works.

Reply with valid JSON only."""


class RephrasingError(Exception):
    """The request cannot be satisfied."""

    def __init__(self, message: str, *, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------


def catalogue(db: Session) -> list[dict[str, Any]]:
    """Every structure the learner can practise, grouped by level and category."""

    rows = db.execute(
        select(
            RephrasingStructure.level,
            RephrasingStructure.category,
            func.count(RephrasingStructure.id),
        )
        .where(RephrasingStructure.active.is_(True))
        .group_by(RephrasingStructure.level, RephrasingStructure.category)
        .order_by(RephrasingStructure.level, RephrasingStructure.category)
    ).all()

    by_level: dict[str, dict[str, int]] = {}
    for level, category, count in rows:
        by_level.setdefault(str(level), {})[str(category)] = int(count)

    return [
        {
            "level": level,
            "total": sum(categories.values()),
            "categories": [
                {"category": category, "count": count}
                for category, count in sorted(categories.items())
            ],
        }
        for level, categories in sorted(by_level.items())
    ]


def list_structures(
    db: Session,
    *,
    level: str,
    category: str | None = None,
    query: str | None = None,
    limit: int = 400,
) -> list[dict[str, Any]]:
    level = level.upper()
    stmt = select(RephrasingStructure).where(
        RephrasingStructure.active.is_(True), RephrasingStructure.level == level
    )
    if category:
        stmt = stmt.where(RephrasingStructure.category == category)
    if query:
        stmt = stmt.where(RephrasingStructure.text_key.like(f"%{query.strip().lower()}%"))

    rows = db.scalars(
        stmt.order_by(RephrasingStructure.category, RephrasingStructure.text).limit(limit)
    ).all()
    return [
        {
            "id": row.id,
            "level": row.level,
            "category": row.category,
            "text": row.text,
        }
        for row in rows
    ]


def _get_structure(db: Session, structure_id: int) -> RephrasingStructure:
    structure = db.get(RephrasingStructure, structure_id)
    if structure is None or not structure.active:
        raise RephrasingError("Structure not found.", code="not_found")
    return structure


# ---------------------------------------------------------------------------
# Choosing what to practise next
# ---------------------------------------------------------------------------


def _epoch(value: datetime | None) -> float:
    """Seconds since the epoch, reading naive values as UTC.

    SQLite drops the timezone from `DateTime(timezone=True)`, so a naive value
    here is UTC that has lost its label. Calling `timestamp()` on it directly
    would quietly apply the server's local offset.
    """
    if value is None:
        return 0.0
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).timestamp()


def _practice_times(
    db: Session, *, level: str, user_id: int | None
) -> dict[int, float]:
    """When each structure was last practised, as a sortable number.

    For a learner this means the last attempt they *submitted*: generating an
    exercise and closing the tab is not practice, so that structure keeps its
    place in the queue. Without a profile the generation time is the only
    evidence there is, and it is used instead.

    Timestamps come back as floats because SQLite stores naive datetimes and the
    only thing this map is used for is ordering.
    """
    rows = db.execute(
        select(Exercise.id, Exercise.generation_meta, Exercise.created_at).where(
            Exercise.exercise_type == "KEY_WORD_TRANSFORMATION",
            Exercise.level_code == level.upper(),
        )
    ).all()

    structure_of: dict[str, int] = {}
    generated_at: dict[str, float] = {}
    for exercise_id, meta, created_at in rows:
        structure_id = (meta or {}).get("structure_id")
        if not isinstance(structure_id, int):
            continue
        structure_of[exercise_id] = structure_id
        generated_at[exercise_id] = _epoch(created_at)

    if user_id is None:
        latest = dict.fromkeys(structure_of.values(), 0.0)
        for exercise_id, structure_id in structure_of.items():
            latest[structure_id] = max(latest[structure_id], generated_at[exercise_id])
        return latest

    if not structure_of:
        return {}

    attempts = db.execute(
        select(Attempt.exercise_id, func.max(Attempt.created_at))
        .where(
            Attempt.user_id == user_id,
            Attempt.exercise_id.in_(list(structure_of)),
        )
        .group_by(Attempt.exercise_id)
    ).all()

    latest: dict[int, float] = {}
    for exercise_id, stamp in attempts:
        structure_id = structure_of.get(exercise_id)
        if structure_id is None or stamp is None:
            continue
        latest[structure_id] = max(latest.get(structure_id, 0.0), _epoch(stamp))
    return latest


def pick_structures(
    db: Session,
    *,
    level: str,
    category: str | None = None,
    query: str | None = None,
    user_id: int | None = None,
    count: int = 1,
    exclude_ids: Collection[int] = (),
    rng: random.Random | None = None,
) -> list[dict[str, Any]]:
    """Structures to practise next: never practised first, then the stalest.

    The candidates are shuffled *before* the priority sort. That is what makes
    the choice random inside a priority tier: with two hundred unpractised
    structures, always taking the first one would serve the same four categories
    forever. A stable sort keeps that randomness and still puts every
    unpractised structure ahead of every practised one.
    """
    candidates = list_structures(
        db, level=level, category=category, query=query, limit=MAX_PICKS * 1000
    )
    excluded = set(exclude_ids)
    if excluded:
        candidates = [row for row in candidates if row["id"] not in excluded]
    if not candidates:
        return []

    last_practised = _practice_times(db, level=level, user_id=user_id)
    (rng or random).shuffle(candidates)
    candidates.sort(key=lambda row: last_practised.get(row["id"], 0.0))

    picked = candidates[: max(1, min(count, MAX_PICKS))]
    return [
        {**row, "last_practised_at": _iso(last_practised.get(row["id"]))}
        for row in picked
    ]


def _iso(stamp: float | None) -> str | None:
    if not stamp:
        return None
    return datetime.fromtimestamp(stamp, tz=UTC).isoformat()


def next_structure(
    db: Session,
    *,
    level: str,
    category: str | None = None,
    query: str | None = None,
    user_id: int | None = None,
    rng: random.Random | None = None,
) -> dict[str, Any]:
    """One structure for a "practise now" button."""

    picks = pick_structures(
        db,
        level=level,
        category=category,
        query=query,
        user_id=user_id,
        count=1,
        rng=rng,
    )
    if not picks:
        raise RephrasingError(
            "No structures match these filters. Import a list or clear the filters.",
            code="not_found",
        )
    return picks[0]


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


def _grammar_topics(db: Session, level: str) -> list[Topic]:
    """Topics the generated items may be attached to.

    Rephrasing is grammar work, so the exercise belongs to grammar topics rather
    than to an invented container. Only topics that exist at this level are
    offered, so progress lands where the learner will look for it.
    """

    topics = db.scalars(select(Topic).where(Topic.active.is_(True))).all()
    return [topic for topic in topics if level in (topic.levels or [])]


def generate_exercise(
    db: Session,
    settings: Settings,
    *,
    structure_id: int,
    item_count: int = ITEMS_PER_EXERCISE,
    provider=None,
) -> Exercise:
    """Write and store one rephrasing exercise for a structure."""

    structure = _get_structure(db, structure_id)
    item_count = max(1, min(item_count, MAX_ITEMS))

    llm = provider or get_provider(settings)
    topics = _grammar_topics(db, structure.level)
    if not topics:
        raise RephrasingError(
            f"The catalogue has no grammar topics at {structure.level} to attach the "
            "exercise to.",
            code="no_topics",
        )

    complete = getattr(llm, "complete_json", None)
    if complete is None:
        raise RephrasingError(
            "The configured provider cannot write exercises. Set "
            "CAMBRIDGE_LLM_PROVIDER to deepseek.",
            code="provider_unsupported",
        )

    try:
        raw = complete(
            _prompt(structure, item_count, [topic.id for topic in topics]),
            system=REPHRASING_SYSTEM,
        )
    except ExerciseGenerationUnavailable as exc:
        raise RephrasingError(str(exc), code="provider_error") from exc
    if not isinstance(raw, dict):
        raise RephrasingError(
            "The provider did not return a JSON object.", code="provider_error"
        )

    payload = _normalise(raw, structure, item_count)
    validation = validate_exercise(
        payload,
        expected_level=structure.level,
        expected_type="KEY_WORD_TRANSFORMATION",
        known_topic_ids={topic.id for topic in topics},
    )
    if not validation.valid:
        reasons = "; ".join(issue.message for issue in validation.errors[:3])
        raise RephrasingError(
            f"The generated exercise did not pass validation: {reasons}",
            code="invalid_generated",
        )

    return _store(db, payload, structure, llm, validation)


def _prompt(
    structure: RephrasingStructure, item_count: int, topic_ids: list[str]
) -> str:
    return (
        f"Level: {structure.level}\n"
        f"Structure to practise: {structure.text}\n"
        f"Category: {structure.category}\n"
        f"Number of items: {item_count}\n\n"
        f"Every item must test this structure specifically. Do not drift to other "
        f"transformations.\n\n"
        f"Choose the topics the items actually test from this list, and use only "
        f"these ids: {', '.join(topic_ids)}.\n\n"
        "Reply with this JSON shape:\n"
        "{\n"
        '  "title": string,\n'
        '  "instructions": string,\n'
        '  "difficulty": 1-5,\n'
        '  "topics": [TOPIC_ID, ...],\n'
        '  "items": [\n'
        "    {\n"
        '      "prompt": "first sentence (newline) second sentence with ___ for the gap (newline) KEY WORD",\n'
        '      "key_word": string,\n'
        '      "answers": [string, ...],\n'
        '      "explanation": string\n'
        "    }\n"
        "  ]\n"
        "}\n\n"
        "The prompt MUST be three separate lines, for example:\n"
        '"I have never seen such a beautiful sunset.\n'
        "At no time ___ such a beautiful sunset.\n"
        'NEVER"\n'
        "Put the two sentences on their own lines; do not join them with a space."
    )


def _clean_lines(value: str, key_word: str) -> str:
    """Trim every line, keep the line breaks, and rebuild a flattened prompt.

    The prompt is meant to be three lines: first sentence, second sentence with
    the gap, then the key word. Collapsing them into one paragraph makes the
    item unreadable on screen, so a single-line reply is split around the gap.

    The key word is *not* appended when the model left it out on its own lines:
    the validator rejects such an item, and quietly adding the word back would
    hide a model that printed a constraint it did not apply.
    """

    lines = [" ".join(line.split()) for line in value.splitlines() if line.strip()]
    if len(lines) >= 2:
        return "\n".join(lines)

    flat = " ".join(value.split())
    if not flat or CLOZE_GAP not in flat:
        return flat

    # The key word sometimes leaks onto the end of the paragraph.
    if key_word and flat.upper().endswith(" " + key_word.upper()):
        flat = flat[: -(len(key_word) + 1)].rstrip()
    pos = flat.index(CLOZE_GAP)
    cut = max(flat[:pos].rfind(". "), flat[:pos].rfind("? "), flat[:pos].rfind("! "))
    first, second = flat[: cut + 1].strip(), flat[cut + 1 :].strip()
    if cut < 0 or not first or not second:
        return flat
    return "\n".join([first, second, key_word] if key_word else [first, second])


def _normalise(
    raw: dict[str, Any], structure: RephrasingStructure, item_count: int
) -> dict[str, Any]:
    """Shape the model's reply into the validator's contract.

    The validator is strict about the envelope (level, skill, exercise type,
    topics), and it should not have to trust the model for any of it: those
    fields are decided here from the request.
    """

    items: list[dict[str, Any]] = []
    rejected = 0
    for entry in raw.get("items") or []:
        if not isinstance(entry, dict):
            rejected += 1
            continue
        answers = entry.get("answers")
        if not isinstance(answers, list):
            single = entry.get("answer")
            answers = [single] if isinstance(single, str) else []
        cleaned = [" ".join(str(value).split()) for value in answers if str(value).strip()]
        key_word = " ".join(str(entry.get("key_word") or "").split())
        prompt = _clean_lines(str(entry.get("prompt") or ""), key_word)
        if not prompt or not cleaned or not key_word:
            rejected += 1
            continue
        # A Part 4 item is unusable without the gap, and unreadable without the
        # two sentences on separate lines. Both are structural facts, so they are
        # checked here rather than hoped for.
        if CLOZE_GAP not in prompt or len(prompt.splitlines()) < 2:
            rejected += 1
            continue
        items.append(
            {
                "prompt": prompt,
                "key_word": key_word,
                "answers": cleaned,
                "explanation": " ".join(str(entry.get("explanation") or "").split()),
            }
        )

    if len(items) < item_count:
        raise RephrasingError(
            f"The provider returned {len(items)} usable items and {item_count} were "
            f"asked for ({rejected} rejected). Try again.",
            code="provider_error",
        )
    items = items[:item_count]

    return {
        "title": " ".join(str(raw.get("title") or "").split())
        or f"Rephrasing · {structure.text}",
        "level": structure.level,
        "skill": "USE_OF_ENGLISH",
        "exercise_type": "KEY_WORD_TRANSFORMATION",
        "part": 4,
        "difficulty": raw.get("difficulty") if isinstance(raw.get("difficulty"), int) else 3,
        "instructions": " ".join(str(raw.get("instructions") or "").split())
        or (
            "Complete the second sentence so that it means the same as the first, "
            "using the word given. Do not change the word given."
        ),
        "context": None,
        "topics": [str(value) for value in (raw.get("topics") or []) if isinstance(value, str)],
        "items": items,
    }


def _store(
    db: Session,
    payload: dict[str, Any],
    structure: RephrasingStructure,
    llm,
    validation,
) -> Exercise:
    exercise_id = uuid.uuid4().hex
    exam = db.scalar(select(ExamType).where(ExamType.level_code == structure.level))

    exercise = Exercise(
        id=exercise_id,
        level_code=structure.level,
        skill="USE_OF_ENGLISH",
        exam_type_id=exam.id if exam else None,
        part=4,
        exercise_type="KEY_WORD_TRANSFORMATION",
        title=payload["title"][:180],
        instructions=payload["instructions"],
        difficulty=payload["difficulty"],
        topic_ids=payload["topics"],
        objective_ids=[],
        status="VALIDATED" if validation.valid else "REJECTED",
        source="LLM",
        provider=getattr(llm, "name", "unknown"),
        model=str(getattr(llm, "model", "unknown"))[:80],
        prompt_version=PROMPT_VERSION,
        validator_version=VALIDATOR_VERSION,
        generation_meta={
            "structure_id": structure.id,
            "structure_text": structure.text,
            "structure_category": structure.category,
            "requested_items": len(payload["items"]),
        },
        validation=validation.as_dict(),
    )

    for position, entry in enumerate(payload["items"], start=1):
        item = ExerciseItem(
            id=f"{exercise_id}-{position}",
            exercise_id=exercise_id,
            position=position,
            item_type="KEY_WORD_TRANSFORMATION",
            prompt=entry["prompt"],
            options=[],
            max_score=1.0,
            metadata_json={"key_word": entry["key_word"]},
        )
        item.answer_key = AnswerKey(
            accepted_answers=entry["answers"],
            explanation=entry["explanation"],
            rule="NORMALIZED",
            score=1.0,
            criteria_version="v1",
        )
        exercise.items.append(item)

    db.add(exercise)
    db.commit()
    db.refresh(exercise)
    return exercise


# ---------------------------------------------------------------------------
# Progress per structure
# ---------------------------------------------------------------------------


def structure_progress(db: Session, *, level: str) -> dict[int, dict[str, int]]:
    """How many exercises were generated per structure, for the catalogue list."""

    rows = db.execute(
        select(Exercise.generation_meta, Exercise.id).where(
            Exercise.exercise_type == "KEY_WORD_TRANSFORMATION",
            Exercise.level_code == level.upper(),
        )
    ).all()

    counts: dict[int, dict[str, int]] = {}
    for meta, _ in rows:
        structure_id = (meta or {}).get("structure_id")
        if not isinstance(structure_id, int):
            continue
        entry = counts.setdefault(structure_id, {"exercises": 0})
        entry["exercises"] += 1
    return counts
