"""Listening part specifications, per level.

Each Cambridge listening paper has a fixed shape: a part number implies one task
type, one item count and one instruction. Letting a caller (or a model) choose
an item type independently of the part produces practice that no real exam
contains, so the mapping lives in one place and everything else asks it.

The database copy of the exam structure is the source of truth when it exists,
because a catalogue update can then correct the formats without a code change.
The constant table below is the fallback for a fresh install and for catalogue
validation, which runs before the exam structures are imported. It mirrors the
**Cambridge** papers only; other languages rely on their imported structure.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import LEVEL_CODES
from app.models import ExamType


class ListeningPartError(Exception):
    """The requested part, item type or item count does not exist."""

    def __init__(self, message: str, *, code: str = "invalid_part") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ListeningPart:
    level: str
    part: int
    name: str
    task_type: str
    item_count: int
    exercise_types: tuple[str, ...]
    instructions: str

    def as_dict(self) -> dict[str, object]:
        return {
            "level": self.level,
            "part": self.part,
            "name": self.name,
            "task_type": self.task_type,
            "item_count": self.item_count,
            "exercise_types": list(self.exercise_types),
            "instructions": self.instructions,
        }


def _spec(
    level: str,
    part: int,
    name: str,
    task_type: str,
    item_count: int,
    instructions: str,
    *,
    exercise_types: tuple[str, ...] | None = None,
) -> ListeningPart:
    return ListeningPart(
        level=level,
        part=part,
        name=name,
        task_type=task_type,
        item_count=item_count,
        exercise_types=exercise_types or (task_type,),
        instructions=instructions,
    )


MC = "Choose the best answer for each question."
CLOZE = "Complete the notes or sentences with one or two words."
MATCH = "Match each question to the correct option."

# Mirrors data/syllabus/levels/*/exam_structure.json. Keep both in step: the
# test suite compares them.
FALLBACK_PARTS: dict[str, tuple[ListeningPart, ...]] = {
    "A2": (
        _spec("A2", 1, "Short dialogues", "MULTIPLE_CHOICE", 5, MC),
        _spec("A2", 2, "Gap fill", "OPEN_CLOZE", 5, CLOZE),
        _spec("A2", 3, "Multiple choice", "MULTIPLE_CHOICE", 5, MC),
        _spec("A2", 4, "Multiple choice", "MULTIPLE_CHOICE", 5, MC),
        _spec("A2", 5, "Matching", "MATCHING", 5, MATCH),
    ),
    "B1": (
        _spec("B1", 1, "Short extracts", "MULTIPLE_CHOICE", 7, MC),
        _spec("B1", 2, "Multiple choice", "MULTIPLE_CHOICE", 6, MC),
        _spec("B1", 3, "Gap fill", "OPEN_CLOZE", 6, CLOZE),
        _spec("B1", 4, "Multiple choice", "MULTIPLE_CHOICE", 6, MC),
    ),
    "B2": (
        _spec("B2", 1, "Short extracts", "MULTIPLE_CHOICE", 8, MC),
        _spec("B2", 2, "Sentence completion", "OPEN_CLOZE", 10, CLOZE),
        _spec("B2", 3, "Multiple matching", "MATCHING", 5, MATCH),
        _spec("B2", 4, "Multiple choice", "MULTIPLE_CHOICE", 7, MC),
    ),
    "C1": (
        _spec("C1", 1, "Short extracts", "MULTIPLE_CHOICE", 6, MC),
        _spec("C1", 2, "Sentence completion", "OPEN_CLOZE", 8, CLOZE),
        _spec("C1", 3, "Multiple choice", "MULTIPLE_CHOICE", 6, MC),
        _spec("C1", 4, "Multiple matching", "MATCHING", 10, MATCH),
    ),
    "C2": (
        _spec("C2", 1, "Multiple choice", "MULTIPLE_CHOICE", 6, MC),
        _spec("C2", 2, "Sentence completion", "OPEN_CLOZE", 9, CLOZE),
        _spec("C2", 3, "Multiple choice", "MULTIPLE_CHOICE", 5, MC),
        _spec("C2", 4, "Multiple matching", "MATCHING", 10, MATCH),
    ),
}


def _from_structure(level: str, exam: ExamType) -> tuple[ListeningPart, ...]:
    parts: list[ListeningPart] = []
    for section in (exam.structure or {}).get("sections", []):
        if section.get("skill") != "LISTENING":
            continue
        for raw in section.get("parts", []):
            try:
                part = int(raw.get("part", 0))
                item_count = int(raw.get("item_count", 0))
            except (TypeError, ValueError):
                continue
            task_type = str(raw.get("task_type", "")).strip()
            if not part or not task_type:
                continue
            declared = tuple(str(value) for value in raw.get("exercise_types") or [task_type])
            parts.append(
                _spec(
                    level,
                    part,
                    str(raw.get("name", f"Part {part}")),
                    task_type,
                    item_count,
                    str(raw.get("instructions", "")),
                    exercise_types=declared,
                )
            )
    return tuple(sorted(parts, key=lambda spec: spec.part))


def listening_parts(db: Session | None, level: str) -> tuple[ListeningPart, ...]:
    """Parts for a level, preferring the imported exam structure."""

    level = level.upper()
    if level not in LEVEL_CODES:
        raise ListeningPartError(f"Unknown level '{level}'", code="unknown_level")
    if db is not None:
        exam = db.scalar(select(ExamType).where(ExamType.level_code == level))
        if exam is not None:
            found = _from_structure(level, exam)
            if found:
                return found
    # The constant table below mirrors the Cambridge papers only. A language
    # whose shapes are not in code must have its exam structure imported; saying
    # so is better than a KeyError the caller cannot act on.
    fallback = FALLBACK_PARTS.get(level)
    if fallback is None:
        raise ListeningPartError(
            f"No listening parts are defined for {level}. Import its exam structure "
            "first (POST /api/catalog/import).",
            code="no_structure",
        )
    return fallback


def find_part(db: Session | None, level: str, part: int) -> ListeningPart:
    for spec in listening_parts(db, level):
        if spec.part == part:
            return spec
    available = ", ".join(str(spec.part) for spec in listening_parts(db, level))
    raise ListeningPartError(
        f"Listening part {part} does not exist at {level.upper()} (available: {available}).",
        code="invalid_part",
    )


def resolve_exercise_type(spec: ListeningPart, requested: str | None) -> str:
    """Return the item type for a part, refusing formats the exam does not use."""

    if not requested:
        return spec.task_type
    candidate = requested.strip().upper()
    if candidate not in spec.exercise_types:
        allowed = ", ".join(spec.exercise_types)
        raise ListeningPartError(
            f"Part {spec.part} of {spec.level} ({spec.name}) uses {allowed}, not {candidate}.",
            code="type_part_mismatch",
        )
    return candidate


def resolve_item_count(spec: ListeningPart, requested: int | None) -> int:
    """Return the item count for a part, defaulting to the exam's own count."""

    if requested is None or requested <= 0:
        return spec.item_count
    if requested != spec.item_count:
        raise ListeningPartError(
            f"Part {spec.part} of {spec.level} ({spec.name}) has {spec.item_count} items; "
            f"{requested} would not match the exam format.",
            code="item_count_mismatch",
        )
    return requested


def part_catalogue(db: Session | None, level: str) -> list[dict[str, object]]:
    return [spec.as_dict() for spec in listening_parts(db, level)]
