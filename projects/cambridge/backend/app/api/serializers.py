"""Serialisation helpers. Answer keys are never included in exercise payloads."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.models import Attempt, Exercise, ExerciseItem, StudySession, TopicProgress
from app.engines.learning.progress import as_utc


def iso(value: datetime | None) -> str | None:
    normalised = as_utc(value)
    return normalised.isoformat() if normalised else None


def serialize_exercise(exercise: Exercise) -> dict[str, Any]:
    return {
        "id": exercise.id,
        "level": exercise.level_code,
        "skill": exercise.skill,
        "exam_type_id": exercise.exam_type_id,
        "part": exercise.part,
        "exercise_type": exercise.exercise_type,
        "title": exercise.title,
        "instructions": exercise.instructions,
        "context": exercise.context,
        "difficulty": exercise.difficulty,
        "topics": list(exercise.topic_ids or []),
        "objectives": list(exercise.objective_ids or []),
        "status": exercise.status,
        "source": exercise.source,
        "provider": exercise.provider,
        "model": exercise.model,
        "item_count": len(exercise.items),
        "items": [
            {
                "id": item.id,
                "position": item.position,
                "item_type": item.item_type,
                "prompt": item.prompt,
                "options": list(item.options or []),
                "max_score": item.max_score,
                "metadata": dict(item.metadata_json or {}),
            }
            for item in sorted(exercise.items, key=lambda item: item.position)
        ],
        "created_at": iso(exercise.created_at) or datetime.now(timezone.utc).isoformat(),
    }


def serialize_session(session: StudySession) -> dict[str, Any]:
    meta = dict(session.meta or {})
    return {
        "id": session.id,
        "mode": session.mode,
        "level_code": session.level_code,
        "target_exam": session.target_exam,
        "started_at": iso(session.started_at),
        "finished_at": iso(session.finished_at),
        "plan": meta.get("plan", []),
        "summary": meta.get("summary"),
    }


def serialize_attempt(attempt: Attempt, exercise: Exercise, item: ExerciseItem) -> dict[str, Any]:
    return {
        "id": attempt.id,
        "exercise_id": exercise.id,
        "exercise_title": exercise.title,
        "level": exercise.level_code,
        "skill": exercise.skill,
        "exercise_type": exercise.exercise_type,
        "item_id": item.id,
        "item_prompt": item.prompt,
        "answer": attempt.answer,
        "is_correct": attempt.is_correct,
        "score": attempt.score,
        "max_score": attempt.max_score,
        "feedback": attempt.feedback,
        "topics": list(attempt.topic_ids or []),
        "created_at": iso(attempt.created_at),
    }


def serialize_progress(progress: TopicProgress) -> dict[str, Any]:
    return {
        "topic_id": progress.topic_id,
        "attempts": progress.attempts,
        "correct": progress.correct,
        "incorrect": progress.incorrect,
        "accuracy": progress.accuracy,
        "mastery": progress.mastery,
        "confidence": progress.confidence,
        "streak": progress.streak,
        "last_attempt_at": iso(progress.last_attempt_at),
        "next_review_at": iso(progress.next_review_at),
    }
