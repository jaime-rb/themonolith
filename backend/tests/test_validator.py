from __future__ import annotations

import json
from pathlib import Path

from app.config import get_settings
from app.engines.exercise.validator import validate_exercise


def _curated(level: str, filename: str) -> dict:
    path = get_settings().examples_dir / "exercises" / filename
    return json.loads(Path(path).read_text(encoding="utf-8"))


KNOWN = {"PAST_PERFECT", "PAST_TENSES", "INVERSION", "WORD_FORMATION", "RELATIVE_CLAUSES"}


def test_accepts_valid_multiple_choice():
    raw = _curated("B1", "b1_past_perfect_mc.json")
    result = validate_exercise(
        raw, expected_level="B1", expected_type="MULTIPLE_CHOICE", known_topic_ids=KNOWN
    )
    assert result.valid
    assert not result.errors


def test_rejects_answer_not_in_options():
    raw = _curated("B1", "b1_past_perfect_mc.json")
    raw["items"][0]["answer"] = "will start"
    result = validate_exercise(
        raw, expected_level="B1", expected_type="MULTIPLE_CHOICE", known_topic_ids=KNOWN
    )
    assert not result.valid
    assert any(issue.code == "answer_not_in_options" for issue in result.errors)


def test_rejects_duplicate_options():
    raw = _curated("B1", "b1_past_perfect_mc.json")
    raw["items"][0]["options"] = ["had started", "Had started", "started", "started"]
    result = validate_exercise(
        raw, expected_level="B1", expected_type="MULTIPLE_CHOICE", known_topic_ids=KNOWN
    )
    assert not result.valid
    assert any(issue.code == "duplicate_options" for issue in result.errors)


def test_rejects_missing_explanation():
    raw = _curated("C1", "c1_inversion_mc.json")
    raw["items"][0]["explanation"] = ""
    result = validate_exercise(
        raw, expected_level="C1", expected_type="MULTIPLE_CHOICE", known_topic_ids=KNOWN
    )
    assert not result.valid
    assert any(issue.code == "missing_explanation" for issue in result.errors)


def test_rejects_level_mismatch():
    raw = _curated("C1", "c1_inversion_mc.json")
    result = validate_exercise(raw, expected_level="B1", expected_type="MULTIPLE_CHOICE")
    assert not result.valid
    assert any(issue.code == "level_mismatch" for issue in result.errors)


def test_rejects_unknown_topic():
    raw = _curated("C1", "c1_inversion_mc.json")
    raw["topics"] = ["TOPIC_THAT_DOES_NOT_EXIST"]
    result = validate_exercise(
        raw, expected_level="C1", expected_type="MULTIPLE_CHOICE", known_topic_ids=KNOWN
    )
    assert not result.valid
    assert any(issue.code == "unknown_topic" for issue in result.errors)


def test_rejects_key_word_transformation_without_key_word():
    raw = _curated("C1", "c1_key_word_transformations.json")
    raw["items"][0]["key_word"] = ""
    result = validate_exercise(
        raw, expected_level="C1", expected_type="KEY_WORD_TRANSFORMATION", known_topic_ids=KNOWN
    )
    assert not result.valid
    assert any(issue.code == "missing_key_word" for issue in result.errors)


def test_accepts_valid_open_cloze_with_multiple_answers():
    raw = _curated("B1", "b1_relative_clauses_open_cloze.json")
    result = validate_exercise(
        raw, expected_level="B1", expected_type="OPEN_CLOZE", known_topic_ids=KNOWN
    )
    assert result.valid
