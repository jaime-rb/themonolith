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


def _contrast_payload(
    *, with_contrast: bool = True, contrast_with: str | None = "present continuous"
) -> dict:
    """One multiple-choice item whose answer competes with the lesson's tense."""

    item = {
        "prompt": "Be quiet! The baby ___ a nap right now.",
        "options": ["is having", "has", "have", "having"],
        "answer": "is having",
        "explanation": "Right now needs the present continuous, not the present simple.",
    }
    if with_contrast:
        item["tests_contrast"] = True
        if contrast_with is not None:
            item["contrast_with"] = contrast_with
    return {
        "title": "Present forms",
        "level": "B1",
        "skill": "USE_OF_ENGLISH",
        "exercise_type": "MULTIPLE_CHOICE",
        "part": None,
        "difficulty": 2,
        "instructions": "Choose the correct form of the verb.",
        "context": None,
        "topics": ["PRESENT_TENSES"],
        "items": [item],
    }


def _true_false_payload(*, options: list[str]) -> dict:
    return {
        "title": "Present simple or continuous",
        "level": "B1",
        "skill": "USE_OF_ENGLISH",
        "exercise_type": "TRUE_FALSE",
        "part": None,
        "difficulty": 2,
        "instructions": "Say whether each statement about the sentence is true.",
        "context": None,
        "topics": ["PRESENT_TENSES"],
        "items": [
            {
                "prompt": "Statement: 'She is knowing the answer' is correct English.",
                "options": options,
                "answer": options[0],
                "explanation": "Know is a stative verb, so it is not used in the continuous.",
            }
        ],
    }


def test_accepts_a_true_false_item_with_two_options():
    result = validate_exercise(
        _true_false_payload(options=["False", "True"]),
        expected_level="B1",
        expected_type="TRUE_FALSE",
        known_topic_ids=KNOWN | {"PRESENT_TENSES"},
    )
    assert result.valid
    assert not result.errors


def test_rejects_a_true_false_item_with_three_options():
    result = validate_exercise(
        _true_false_payload(options=["False", "True", "Sometimes"]),
        expected_level="B1",
        expected_type="TRUE_FALSE",
        known_topic_ids=KNOWN | {"PRESENT_TENSES"},
    )
    assert not result.valid
    assert any(
        issue.code == "true_false_needs_two_options" for issue in result.errors
    )


def test_accepts_a_contrast_item_named_in_the_explanation():
    result = validate_exercise(
        _contrast_payload(),
        expected_level="B1",
        expected_type="MULTIPLE_CHOICE",
        known_topic_ids=KNOWN | {"PRESENT_TENSES"},
        require_contrast=True,
    )
    assert result.valid
    assert not result.errors


def test_rejects_a_contrast_item_without_a_named_structure():
    result = validate_exercise(
        _contrast_payload(contrast_with=None),
        expected_level="B1",
        expected_type="MULTIPLE_CHOICE",
        known_topic_ids=KNOWN | {"PRESENT_TENSES"},
        require_contrast=True,
    )
    assert not result.valid
    assert any(issue.code == "missing_contrast_with" for issue in result.errors)


def test_warns_when_lesson_practice_has_no_contrast_item():
    """A missing contrast is a warning: rejecting would leave nothing to do."""

    result = validate_exercise(
        _contrast_payload(with_contrast=False),
        expected_level="B1",
        expected_type="MULTIPLE_CHOICE",
        known_topic_ids=KNOWN | {"PRESENT_TENSES"},
        require_contrast=True,
    )
    assert result.valid
    assert any(issue.code == "no_contrast_item" for issue in result.issues)


def test_warns_when_the_competing_structure_is_not_explained():
    payload = _contrast_payload()
    payload["items"][0]["explanation"] = "The cue at the moment decides it."
    result = validate_exercise(
        payload,
        expected_level="B1",
        expected_type="MULTIPLE_CHOICE",
        known_topic_ids=KNOWN | {"PRESENT_TENSES"},
        require_contrast=True,
    )
    assert result.valid  # a warning, not an error
    assert any(issue.code == "contrast_not_explained" for issue in result.issues)


def test_the_shipped_contrast_exercise_passes_lesson_validation():
    raw = _curated("B1", "b1_present_tense_contrast_mc.json")
    result = validate_exercise(
        raw,
        expected_level="B1",
        expected_type="MULTIPLE_CHOICE",
        known_topic_ids=KNOWN | {"PRESENT_TENSES"},
        require_contrast=True,
    )
    assert result.valid
    assert not any(issue.code == "no_contrast_item" for issue in result.issues)
