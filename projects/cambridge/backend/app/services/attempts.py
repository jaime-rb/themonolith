"""Submit answers: correct deterministically, record attempts and update learning."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.exercise.corrector import correct_answer
from app.engines.learning.progress import record_topic_progress
from app.models import Attempt, ErrorRecord, Exercise, StudySession, Topic


class AttemptError(Exception):
    """Base class for submission errors."""


class ExerciseNotFound(AttemptError):
    pass


class InvalidAttempt(AttemptError):
    pass


def submit_attempts(
    db: Session,
    *,
    user_id: int,
    exercise_id: str,
    answers: dict[str, str],
    session_id: str | None = None,
) -> dict[str, Any]:
    exercise = db.get(Exercise, exercise_id)
    if exercise is None:
        raise ExerciseNotFound(f"Exercise '{exercise_id}' not found")
    if exercise.status not in {"VALIDATED", "PUBLISHED"}:
        raise InvalidAttempt("This exercise did not pass validation and cannot be practised")

    if session_id:
        session = db.get(StudySession, session_id)
        if session is None or session.user_id != user_id:
            raise InvalidAttempt(f"Study session '{session_id}' not found")
        if session.finished_at is not None:
            raise InvalidAttempt("This study session is already finished")

    items = sorted(exercise.items, key=lambda item: item.position)
    item_map = {item.id: item for item in items}
    expected_ids = set(item_map)
    provided_ids = set(answers)
    missing = expected_ids - provided_ids
    unknown = provided_ids - expected_ids
    if missing:
        raise InvalidAttempt(f"Missing answers for {len(missing)} item(s)")
    if unknown:
        raise InvalidAttempt(f"Unknown item(s): {', '.join(sorted(unknown)[:3])}")

    topic_ids = [topic_id for topic_id in (exercise.topic_ids or []) if topic_id]
    topic_rows = db.scalars(select(Topic).where(Topic.id.in_(topic_ids))).all() if topic_ids else []
    topics = {topic.id: topic for topic in topic_rows}
    primary_topic = next((topics[topic_id] for topic_id in topic_ids if topic_id in topics), None)

    results: list[dict[str, Any]] = []
    total_score = 0.0
    total_max = 0.0

    for item in items:
        key = item.answer_key
        user_answer = answers[item.id] or ""
        if key is None:
            results.append(
                {
                    "item_id": item.id,
                    "position": item.position,
                    "prompt": item.prompt,
                    "options": list(item.options or []),
                    "user_answer": user_answer,
                    "is_correct": False,
                    "score": 0.0,
                    "max_score": item.max_score,
                    "feedback": "No answer key is available for this item.",
                    "explanation": "",
                    "correct_answers": [],
                }
            )
            total_max += item.max_score
            continue

        correction = correct_answer(item, key, user_answer)
        attempt_id = uuid.uuid4().hex

        db.add(
            Attempt(
                id=attempt_id,
                session_id=session_id,
                user_id=user_id,
                exercise_id=exercise.id,
                item_id=item.id,
                topic_ids=topic_ids,
                answer=user_answer,
                normalized_answer=correction.normalized_answer,
                is_correct=correction.is_correct,
                score=correction.score,
                max_score=correction.max_score,
                feedback=correction.feedback,
                correction_rule=correction.rule,
                criteria_version=key.criteria_version,
            )
        )

        if not correction.is_correct:
            expected = key.accepted_answers[0] if key.accepted_answers else ""
            db.add(
                ErrorRecord(
                    attempt_id=attempt_id,
                    user_id=user_id,
                    topic_id=primary_topic.id if primary_topic else None,
                    category=primary_topic.category if primary_topic else "GRAMMAR",
                    description=(
                        f"Answer '{user_answer or '(blank)'}' was incorrect. "
                        f"Expected: {expected}. {key.explanation}"
                    ).strip(),
                )
            )

        total_score += correction.score
        total_max += correction.max_score
        results.append(
            {
                "item_id": item.id,
                "position": item.position,
                "prompt": item.prompt,
                "options": list(item.options or []),
                "user_answer": user_answer,
                "is_correct": correction.is_correct,
                "score": correction.score,
                "max_score": correction.max_score,
                "feedback": correction.feedback,
                "explanation": correction.explanation,
                "correct_answers": list(key.accepted_answers or []),
            }
        )

    db.commit()

    for topic_id in topic_ids:
        if topic_id in topics:
            record_topic_progress(db, user_id, topic_id)

    correct_count = sum(1 for result in results if result["is_correct"])
    return {
        "exercise": {
            "id": exercise.id,
            "title": exercise.title,
            "level": exercise.level_code,
            "skill": exercise.skill,
            "exercise_type": exercise.exercise_type,
            "part": exercise.part,
        },
        "session_id": session_id,
        "topics": [
            {"id": topic_id, "name": topics[topic_id].name}
            for topic_id in topic_ids
            if topic_id in topics
        ],
        "item_count": len(results),
        "correct_count": correct_count,
        "score": round(total_score, 3),
        "max_score": round(total_max, 3),
        "percentage": round((total_score / total_max) * 100, 1) if total_max else 0.0,
        "results": results,
        "submitted_at": datetime.now(timezone.utc).isoformat(),
    }
