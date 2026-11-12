"""Listening access rules.

A listening exercise hides its transcript and script metadata until the learner
has submitted an attempt for that exercise. Playback settings are shared so the
client cannot grant itself extra plays in exam mode.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Attempt, Exercise


class ListeningError(Exception):
    pass


class ListeningNotFound(ListeningError):
    pass


def list_listening(db: Session, user_id: int, level: str) -> list[dict[str, Any]]:
    exercises = db.scalars(
        select(Exercise)
        .where(
            Exercise.level_code == level,
            Exercise.skill == "LISTENING",
            Exercise.status == "VALIDATED",
        )
        .order_by(Exercise.part, Exercise.title)
    ).all()

    attempted = set(
        db.scalars(
            select(Attempt.exercise_id)
            .where(Attempt.user_id == user_id)
            .group_by(Attempt.exercise_id)
        ).all()
    )

    return [
        {
            "id": exercise.id,
            "level": exercise.level_code,
            "part": exercise.part,
            "title": exercise.title,
            "instructions": exercise.instructions,
            "exercise_type": exercise.exercise_type,
            "item_count": len(exercise.items),
            "difficulty": exercise.difficulty,
            "audio_mode": exercise.audio_mode,
            "audio_ref": exercise.audio_ref,
            "voice_hint": exercise.voice_hint,
            "play_limit": exercise.play_limit,
            "attempted": exercise.id in attempted,
        }
        for exercise in exercises
    ]


def get_listening(db: Session, user_id: int, exercise_id: str) -> dict[str, Any]:
    exercise = db.get(Exercise, exercise_id)
    if (
        exercise is None
        or exercise.skill != "LISTENING"
        or exercise.status not in {"VALIDATED", "PUBLISHED"}
    ):
        raise ListeningNotFound(f"Listening task '{exercise_id}' not found")

    attempt_count = (
        db.scalar(
            select(func.count(Attempt.id)).where(
                Attempt.user_id == user_id, Attempt.exercise_id == exercise_id
            )
        )
        or 0
    )
    revealed = attempt_count > 0

    payload: dict[str, Any] = {
        "id": exercise.id,
        "level": exercise.level_code,
        "part": exercise.part,
        "title": exercise.title,
        "instructions": exercise.instructions,
        "exercise_type": exercise.exercise_type,
        "difficulty": exercise.difficulty,
        "topics": list(exercise.topic_ids or []),
        "audio_mode": exercise.audio_mode,
        "audio_ref": exercise.audio_ref,
        "voice_hint": exercise.voice_hint,
        "play_limit": exercise.play_limit,
        "attempted": revealed,
        "items": [
            {
                "id": item.id,
                "position": item.position,
                "item_type": item.item_type,
                "prompt": item.prompt,
                "options": list(item.options or []),
                "max_score": item.max_score,
            }
            for item in sorted(exercise.items, key=lambda entry: entry.position)
        ],
        # The transcript is only sent once an attempt exists, and its script is
        # only sent when the client needs to synthesise the audio.
        "transcript": exercise.transcript if revealed else None,
        "script": exercise.transcript if exercise.audio_mode == "SYNTHESISED" and exercise.audio_ref is None else None,
    }
    return payload


def reveal_transcript(db: Session, user_id: int, exercise_id: str) -> dict[str, Any]:
    exercise = db.get(Exercise, exercise_id)
    if exercise is None or exercise.skill != "LISTENING":
        raise ListeningNotFound(f"Listening task '{exercise_id}' not found")
    attempts = (
        db.scalar(
            select(func.count(Attempt.id)).where(
                Attempt.user_id == user_id, Attempt.exercise_id == exercise_id
            )
        )
        or 0
    )
    if attempts == 0:
        raise ListeningError("Submit your answers before revealing the transcript.")
    return {"exercise_id": exercise_id, "transcript": exercise.transcript or ""}
