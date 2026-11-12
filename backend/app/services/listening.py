"""Listening access rules.

A listening exercise hides its transcript and script metadata until the learner
has submitted an attempt for that exercise. Playback is metered server-side so
the exam play limit cannot be bypassed from the browser.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Attempt, Exercise, User
from app.services.listening_audio import PlaybackState, playback_state


class ListeningError(Exception):
    pass


class ListeningNotFound(ListeningError):
    pass


def _summary(exercise: Exercise, state: PlaybackState, attempted: bool) -> dict[str, Any]:
    return {
        "id": exercise.id,
        "level": exercise.level_code,
        "part": exercise.part,
        "title": exercise.title,
        "instructions": exercise.instructions,
        "exercise_type": exercise.exercise_type,
        "item_count": len(exercise.items),
        "difficulty": exercise.difficulty,
        "audio_mode": state.audio_mode,
        "audio_available": state.audio_available,
        "audio_ref": exercise.audio_ref,
        "voice_hint": exercise.voice_hint,
        "play_limit": state.play_limit,
        "plays_used": state.plays_used,
        "plays_left": state.plays_left,
        "playback_unlimited": state.unlimited,
        "attempted": attempted,
        # Tasks built from the learner's own audio can be deleted; curated
        # content cannot.
        "custom": exercise.id.startswith("custom-"),
    }


def list_listening(db: Session, user: User, level: str) -> list[dict[str, Any]]:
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
            .where(Attempt.user_id == user.id)
            .group_by(Attempt.exercise_id)
        ).all()
    )

    return [
        _summary(exercise, playback_state(db, user, exercise), exercise.id in attempted)
        for exercise in exercises
    ]


def get_listening(db: Session, user: User, exercise_id: str) -> dict[str, Any]:
    exercise = load_exercise(db, exercise_id)

    attempt_count = (
        db.scalar(
            select(func.count(Attempt.id)).where(
                Attempt.user_id == user.id, Attempt.exercise_id == exercise_id
            )
        )
        or 0
    )
    revealed = attempt_count > 0
    state = playback_state(db, user, exercise)

    payload: dict[str, Any] = {
        **_summary(exercise, state, revealed),
        "topics": list(exercise.topic_ids or []),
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
        # The transcript is only sent once an attempt exists. The script is sent
        # only when the browser must synthesise the audio: a task with a real
        # recording never ships its transcript early.
        "transcript": exercise.transcript if revealed else None,
        "script": exercise.transcript if not state.audio_available else None,
    }
    return payload


def load_exercise(db: Session, exercise_id: str) -> Exercise:
    exercise = db.get(Exercise, exercise_id)
    if (
        exercise is None
        or exercise.skill != "LISTENING"
        or exercise.status not in {"VALIDATED", "PUBLISHED"}
    ):
        raise ListeningNotFound(f"Listening task '{exercise_id}' not found")
    return exercise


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
