"""Structural and pedagogical validation of generated exercises.

Validation is intentionally deterministic. The LLM is never trusted to decide
whether its own output is correct.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.constants import (
    EXERCISE_TYPES,
    SKILLS,
    VALIDATOR_VERSION,
    language_has_skill,
    level_cefr,
    level_language,
)
from app.engines.exercise.normalization import normalize_answer

_CAPITAL_STEM = re.compile(r"\(([A-Z][A-Z '\-]{1,30})\)")


@dataclass
class ValidationIssue:
    severity: str  # "error" | "warning"
    code: str
    message: str
    item_index: int | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"severity": self.severity, "code": self.code, "message": self.message}
        if self.item_index is not None:
            data["item_index"] = self.item_index
        return data


@dataclass
class ValidationResult:
    valid: bool
    issues: list[ValidationIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[ValidationIssue]:
        return [issue for issue in self.issues if issue.severity == "error"]

    def as_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "validator_version": VALIDATOR_VERSION,
            "issues": [issue.as_dict() for issue in self.issues],
        }


def _error(issues: list[ValidationIssue], code: str, message: str, item_index: int | None = None) -> None:
    issues.append(ValidationIssue("error", code, message, item_index))


def _warning(issues: list[ValidationIssue], code: str, message: str, item_index: int | None = None) -> None:
    issues.append(ValidationIssue("warning", code, message, item_index))


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def _validate_item(
    raw_item: dict[str, Any], exercise_type: str, index: int, issues: list[ValidationIssue]
) -> None:
    prompt = str(raw_item.get("prompt", "")).strip()
    if len(prompt) < 3:
        _error(issues, "empty_prompt", "Item prompt is empty or too short", index)

    explanation = str(raw_item.get("explanation", "")).strip()
    if len(explanation) < 10:
        _error(issues, "missing_explanation", "Each item needs an explanation of at least 10 characters", index)

    # A contrast item is answered with a competing structure, so a learner
    # cannot pass a lesson by matching every blank to the lesson's tense. The
    # validator does not judge the linguistics; it refuses a marker that
    # explains nothing.
    tests_contrast = bool(raw_item.get("tests_contrast"))
    contrast_with = str(raw_item.get("contrast_with") or "").strip()
    if tests_contrast and not contrast_with:
        _error(
            issues,
            "missing_contrast_with",
            "A contrast item must name the competing structure in contrast_with",
            index,
        )
    elif contrast_with and normalize_answer(contrast_with) not in normalize_answer(explanation):
        _warning(
            issues,
            "contrast_not_explained",
            f"The explanation does not mention the competing structure '{contrast_with}'",
            index,
        )

    if exercise_type == "TRUE_FALSE":
        options = _string_list(raw_item.get("options"))
        if len(options) != 2:
            _error(
                issues,
                "true_false_needs_two_options",
                "A true/false item must offer exactly two options",
                index,
            )

    if exercise_type == "MULTIPLE_CHOICE":
        options = _string_list(raw_item.get("options"))
        if len(options) < 2:
            _error(issues, "missing_options", "Multiple-choice items need at least two options", index)
            return
        if len(options) > 6:
            _error(issues, "too_many_options", "Multiple-choice items should not exceed six options", index)
        normalised = [normalize_answer(option) for option in options]
        if len(set(normalised)) != len(normalised):
            _error(issues, "duplicate_options", "Options must be distinct", index)
        answer = str(raw_item.get("answer", "")).strip()
        if not answer:
            _error(issues, "missing_answer", "Multiple-choice items need an answer", index)
        elif normalize_answer(answer) not in normalised:
            _error(issues, "answer_not_in_options", "The answer must be one of the options", index)
        return

    answers = _string_list(raw_item.get("answers"))
    if not answers and raw_item.get("answer"):
        answers = [str(raw_item["answer"]).strip()]
    if not answers:
        _error(issues, "missing_answer", "The item needs at least one accepted answer", index)
        return

    normalised_answers = [normalize_answer(answer) for answer in answers]
    if any(not answer for answer in normalised_answers):
        _error(issues, "empty_answer", "Accepted answers cannot be empty", index)
    if len(set(normalised_answers)) != len(normalised_answers):
        _error(issues, "duplicate_answers", "Accepted answers must be distinct", index)

    if exercise_type == "OPEN_CLOZE":
        for answer in answers:
            if len(answer.split()) > 5:
                _warning(
                    issues,
                    "long_open_cloze_answer",
                    f"Open cloze answer '{answer}' is longer than expected",
                    index,
                )

    if exercise_type == "WORD_FORMATION" and not _CAPITAL_STEM.search(prompt):
        _warning(
            issues,
            "missing_stem",
            "Word formation prompts normally include the base word in capitals, e.g. (DEVELOP)",
            index,
        )

    if exercise_type == "KEY_WORD_TRANSFORMATION":
        key_word = str(raw_item.get("key_word", "")).strip()
        if not key_word:
            _error(issues, "missing_key_word", "Key word transformation items need a key_word", index)
        elif normalize_answer(key_word) not in normalize_answer(prompt):
            _error(issues, "key_word_not_in_prompt", "The key word must appear in the prompt", index)
        for answer in answers:
            if len(answer.split()) > 15:
                _warning(issues, "long_key_word_answer", "Transformation answer looks unusually long", index)


def validate_exercise(
    raw: dict[str, Any],
    *,
    expected_level: str,
    expected_type: str | None = None,
    known_topic_ids: set[str] | None = None,
    require_topics: bool = True,
    require_contrast: bool = False,
) -> ValidationResult:
    """Validate a structured exercise before it is shown to a learner.

    ``require_topics`` is False for practice generated from a guide block that
    has no catalogue topic. Such an exercise is tagged with the block instead,
    so demanding a topic would reject every one of them.

    ``require_contrast`` is True for lesson practice: the exercise should include
    at least one item whose answer is a competing structure. A missing contrast
    item is a warning, not an error, because rejecting the exercise would leave
    the learner with nothing to practise when a model ignores the instruction.
    """

    issues: list[ValidationIssue] = []

    if not isinstance(raw, dict):
        _error(issues, "invalid_payload", "The generated exercise must be a JSON object")
        return ValidationResult(False, issues)

    title = str(raw.get("title", "")).strip()
    if len(title) < 3:
        _error(issues, "missing_title", "The exercise needs a title")

    # Compare CEFR bands, not level keys. The model is asked for "B1"; the
    # stored key may be "NO:B1", and treating those as different rejected every
    # Norwegian exercise at validation.
    level = str(raw.get("level", "")).strip()
    if level_cefr(level) != level_cefr(expected_level):
        _error(issues, "level_mismatch", f"Expected level {expected_level}, got '{level}'")

    skill = str(raw.get("skill", "USE_OF_ENGLISH")).strip()
    language = level_language(expected_level)
    if skill not in SKILLS:
        _error(issues, "invalid_skill", f"Unknown skill '{skill}'")
    elif not language_has_skill(language, skill):
        # Norskprøven has no Use of English paper; an item claiming one is
        # mislabelled, not merely unusual.
        _error(
            issues,
            "skill_not_in_language",
            f"'{skill}' is not examined in {language}",
        )

    exercise_type = str(raw.get("exercise_type", "")).strip()
    if exercise_type not in EXERCISE_TYPES:
        _error(issues, "invalid_exercise_type", f"Unknown exercise type '{exercise_type}'")
    if expected_type and exercise_type != expected_type:
        _error(
            issues,
            "exercise_type_mismatch",
            f"Expected {expected_type}, got '{exercise_type}'",
        )

    instructions = str(raw.get("instructions", "")).strip()
    if len(instructions) < 10:
        _error(issues, "missing_instructions", "Instructions are missing or too short")

    difficulty = raw.get("difficulty", 2)
    if not isinstance(difficulty, int) or not 1 <= difficulty <= 5:
        _error(issues, "invalid_difficulty", "Difficulty must be an integer between 1 and 5")

    topics = _string_list(raw.get("topics"))
    if not topics:
        if require_topics:
            _error(
                issues,
                "missing_topics",
                "The exercise must assess at least one topic",
            )
    elif known_topic_ids is not None:
        for topic_id in topics:
            if topic_id not in known_topic_ids:
                _error(issues, "unknown_topic", f"Topic '{topic_id}' is not in the catalogue")

    items = raw.get("items")
    if not isinstance(items, list) or not items:
        _error(issues, "missing_items", "The exercise must contain at least one item")
        return ValidationResult(False, issues)
    if len(items) > 20:
        _error(issues, "too_many_items", "Exercises should not exceed twenty items")

    for index, item in enumerate(items):
        if not isinstance(item, dict):
            _error(issues, "invalid_item", "Each item must be an object", index)
            continue
        _validate_item(item, exercise_type, index, issues)

    if require_contrast and not any(
        isinstance(item, dict) and item.get("tests_contrast") for item in items
    ):
        _warning(
            issues,
            "no_contrast_item",
            "Lesson practice should include at least one item answered with a "
            "competing structure, not only the structure the lesson teaches",
        )

    return ValidationResult(not any(issue.severity == "error" for issue in issues), issues)
