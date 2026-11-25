"""Deterministic correction for objective exercise types."""

from __future__ import annotations

from dataclasses import dataclass

from app.engines.exercise.normalization import normalize_answer
from app.models import AnswerKey, ExerciseItem

_MC_LETTERS = "ABCDEFGH"


@dataclass
class CorrectionResult:
    is_correct: bool
    score: float
    max_score: float
    normalized_answer: str
    feedback: str
    explanation: str
    rule: str


def _resolve_multiple_choice(item: ExerciseItem, answer: str) -> str:
    """Allow learners to answer with an option letter or the option text."""

    stripped = answer.strip()
    options = list(item.options or [])
    if len(stripped) == 1:
        letter = stripped.upper()
        if letter in _MC_LETTERS[: len(options)]:
            return options[_MC_LETTERS.index(letter)]
    return answer


def correct_answer(item: ExerciseItem, key: AnswerKey, answer: str | None) -> CorrectionResult:
    max_score = item.max_score or 1.0
    raw_answer = (answer or "").strip()

    if not raw_answer:
        return CorrectionResult(
            is_correct=False,
            score=0.0,
            max_score=max_score,
            normalized_answer="",
            feedback="No answer was provided.",
            explanation=key.explanation,
            rule=key.rule,
        )

    candidate = raw_answer
    if item.item_type == "MULTIPLE_CHOICE" or item.options:
        candidate = _resolve_multiple_choice(item, raw_answer)

    normalized = normalize_answer(candidate)
    accepted = [normalize_answer(value) for value in (key.accepted_answers or [])]

    if key.rule == "EXACT":
        is_correct = candidate == (key.accepted_answers or [""])[0]
    else:
        is_correct = normalized in accepted

    if is_correct:
        feedback = "Correct."
    else:
        expected = key.accepted_answers[0] if key.accepted_answers else ""
        feedback = f"Not quite. The correct answer is: {expected}"

    return CorrectionResult(
        is_correct=is_correct,
        score=max_score if is_correct else 0.0,
        max_score=max_score,
        normalized_answer=normalized,
        feedback=feedback,
        explanation=key.explanation,
        rule=key.rule,
    )
