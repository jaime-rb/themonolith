"""The listening part map must match the imported exam structures.

`FALLBACK_PARTS` exists so catalogue validation works before the exam structures
are imported, and `_from_structure` is preferred at runtime. If the two drift
apart, a task can pass validation and then be refused by the generator, so the
suite compares them level by level.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.constants import levels_for
from app.db import SessionLocal
from app.engines.exam.listening_parts import (
    FALLBACK_PARTS,
    ListeningPartError,
    find_part,
    listening_parts,
    part_catalogue,
    resolve_exercise_type,
    resolve_item_count,
)
from app.models import ExamType

# The exam structures are imported by the application bootstrap, so every test
# in this module needs the shared client to have started the app at least once.
pytestmark = pytest.mark.usefixtures("client")


def _structure_parts(level: str) -> list[dict[str, object]]:
    with SessionLocal() as db:
        exam = db.scalar(select(ExamType).where(ExamType.level_code == level))
        assert exam is not None, f"{level} exam structure should be imported"
        parts: list[dict[str, object]] = []
        for section in exam.structure.get("sections", []):
            if section.get("skill") == "LISTENING":
                parts.extend(section.get("parts", []))
        return parts


def test_every_english_level_defines_four_or_five_parts():
    # FALLBACK_PARTS mirrors the Cambridge papers only: other languages must
    # import their exam structure, and listening_parts() says so explicitly.
    # A1 has no Cambridge listening paper — the A1 band exists for the grammar
    # guide, not for an exam — so it is the one English level with no parts.
    assert set(FALLBACK_PARTS) == set(levels_for("en")) - {"A1"}
    for level, parts in FALLBACK_PARTS.items():
        numbers = [spec.part for spec in parts]
        assert numbers == sorted(numbers), level
        assert numbers == list(range(1, len(parts) + 1)), f"{level} parts must be contiguous"
        assert all(spec.item_count > 0 for spec in parts)
        assert all(spec.task_type in spec.exercise_types for spec in parts)


def test_fallback_matches_the_imported_exam_structure():
    problems: list[str] = []
    # A1 is excluded: it has no imported exam structure and no Cambridge paper.
    for level in [item for item in levels_for("en") if item in FALLBACK_PARTS]:
        expected = {spec.part: spec for spec in FALLBACK_PARTS[level]}
        for raw in _structure_parts(level):
            part = int(raw["part"])
            spec = expected.get(part)
            if spec is None:
                problems.append(f"{level} part {part} is in the structure but not in the fallback")
                continue
            if spec.task_type != raw["task_type"]:
                problems.append(
                    f"{level} part {part}: fallback {spec.task_type} vs structure {raw['task_type']}"
                )
            if spec.item_count != int(raw["item_count"]):
                problems.append(
                    f"{level} part {part}: fallback {spec.item_count} vs structure "
                    f"{raw['item_count']} items"
                )
            if list(spec.exercise_types) != list(raw.get("exercise_types") or [raw["task_type"]]):
                problems.append(
                    f"{level} part {part}: exercise types differ "
                    f"({spec.exercise_types} vs {raw.get('exercise_types')})"
                )
        if len(expected) != len(_structure_parts(level)):
            problems.append(f"{level}: fallback has {len(expected)} parts, structure has "
                            f"{len(_structure_parts(level))}")
    assert not problems, "\n".join(problems)


def test_cambridge_formats_per_level():
    """Spot-check the published shapes so a silent edit cannot pass unnoticed."""

    shapes = {
        "A2": [(1, "MULTIPLE_CHOICE", 5), (2, "OPEN_CLOZE", 5), (5, "MATCHING", 5)],
        "B1": [(1, "MULTIPLE_CHOICE", 7), (3, "OPEN_CLOZE", 6)],
        "B2": [(1, "MULTIPLE_CHOICE", 8), (2, "OPEN_CLOZE", 10), (3, "MATCHING", 5)],
        "C1": [(1, "MULTIPLE_CHOICE", 6), (2, "OPEN_CLOZE", 8), (4, "MATCHING", 10)],
        "C2": [(2, "OPEN_CLOZE", 9), (4, "MATCHING", 10)],
    }
    with SessionLocal() as db:
        for level, expected in shapes.items():
            for part, task_type, items in expected:
                spec = find_part(db, level, part)
                assert (spec.task_type, spec.item_count) == (task_type, items), f"{level} p{part}"


def test_resolve_exercise_type_rejects_the_wrong_format():
    with SessionLocal() as db:
        spec = find_part(db, "C1", 3)
        assert resolve_exercise_type(spec, None) == "MULTIPLE_CHOICE"
        assert resolve_exercise_type(spec, "multiple_choice") == "MULTIPLE_CHOICE"
        with pytest.raises(ListeningPartError) as error:
            resolve_exercise_type(spec, "OPEN_CLOZE")
        assert error.value.code == "type_part_mismatch"
        assert "Part 3" in str(error.value)


def test_resolve_item_count_refuses_a_different_length():
    with SessionLocal() as db:
        spec = find_part(db, "B2", 2)
        assert resolve_item_count(spec, None) == 10
        assert resolve_item_count(spec, 10) == 10
        with pytest.raises(ListeningPartError) as error:
            resolve_item_count(spec, 4)
        assert error.value.code == "item_count_mismatch"


def test_unknown_part_lists_what_exists():
    with SessionLocal() as db:
        with pytest.raises(ListeningPartError) as error:
            find_part(db, "B1", 9)
        assert "available: 1, 2, 3, 4" in str(error.value)


def test_unknown_level_is_rejected():
    with pytest.raises(ListeningPartError) as error:
        listening_parts(None, "Z9")
    assert error.value.code == "unknown_level"


def test_part_catalogue_is_serialisable():
    with SessionLocal() as db:
        catalogue = part_catalogue(db, "C1")
    assert [entry["part"] for entry in catalogue] == [1, 2, 3, 4]
    assert all("item_count" in entry and "exercise_types" in entry for entry in catalogue)
