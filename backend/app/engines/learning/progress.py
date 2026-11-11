"""Derive topic mastery from attempts.

Progress is always recomputed from the append-only attempt history, so it can
never silently drift from the evidence that produced it.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import MIN_ATTEMPTS_FOR_CONFIDENCE
from app.engines.learning.scheduler import next_review
from app.models import Attempt, ReviewSchedule, TopicProgress


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _attempts_for_topic(db: Session, user_id: int, topic_id: str) -> list[Attempt]:
    attempts = db.scalars(
        select(Attempt).where(Attempt.user_id == user_id).order_by(Attempt.created_at)
    ).all()
    return [attempt for attempt in attempts if topic_id in (attempt.topic_ids or [])]


def record_topic_progress(
    db: Session, user_id: int, topic_id: str, *, now: datetime | None = None
) -> TopicProgress | None:
    now = now or datetime.now(timezone.utc)
    attempts = _attempts_for_topic(db, user_id, topic_id)
    if not attempts:
        return None

    total = len(attempts)
    correct = sum(1 for attempt in attempts if attempt.is_correct)
    weighted_score = sum(attempt.score for attempt in attempts)
    weighted_total = sum(attempt.max_score for attempt in attempts)
    accuracy = weighted_score / weighted_total if weighted_total else 0.0
    confidence = 1.0 - math.exp(-total / float(MIN_ATTEMPTS_FOR_CONFIDENCE))
    mastery = accuracy * confidence + 0.5 * (1.0 - confidence)

    streak = 0
    for attempt in reversed(attempts):
        if attempt.is_correct:
            streak += 1
        else:
            break

    latest = attempts[-1]
    review = db.scalar(
        select(ReviewSchedule).where(
            ReviewSchedule.user_id == user_id, ReviewSchedule.topic_id == topic_id
        )
    )
    if review is None:
        review = ReviewSchedule(
            user_id=user_id,
            topic_id=topic_id,
            due_at=now,
            interval_days=1.0,
            ease=2.5,
            reps=0,
            lapses=0,
        )
        db.add(review)
        db.flush()

    update = next_review(
        correct=latest.is_correct,
        ease=review.ease,
        reps=review.reps,
        lapses=review.lapses,
        now=now,
    )
    review.due_at = update.due_at
    review.interval_days = update.interval_days
    review.ease = update.ease
    review.reps = update.reps
    review.lapses = update.lapses
    review.last_result = update.last_result

    progress = db.get(TopicProgress, (user_id, topic_id))
    if progress is None:
        progress = TopicProgress(user_id=user_id, topic_id=topic_id)
        db.add(progress)

    progress.attempts = total
    progress.correct = correct
    progress.incorrect = total - correct
    progress.weighted_score = round(weighted_score, 4)
    progress.weighted_total = round(weighted_total, 4)
    progress.accuracy = round(accuracy, 4)
    progress.mastery = round(mastery, 4)
    progress.confidence = round(confidence, 4)
    progress.streak = streak
    progress.last_attempt_at = as_utc(latest.created_at)
    progress.next_review_at = update.due_at

    db.commit()
    return progress
