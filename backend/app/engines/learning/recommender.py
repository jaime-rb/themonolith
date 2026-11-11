"""Choose what the learner should practise next.

Recommendations combine due reviews, weak topics and new content. They are
suggestions only: the learner can always pick a different session.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.learning.progress import as_utc
from app.models import ReviewSchedule, Topic, TopicProgress


@dataclass
class Recommendation:
    topic_id: str
    name: str
    level: str
    category: str
    reason: str
    priority: float
    mastery: float
    attempts: int
    due_at: str | None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def recommend_topics(
    db: Session,
    user_id: int,
    level: str,
    *,
    limit: int = 3,
    now: datetime | None = None,
    available_topic_ids: set[str] | None = None,
) -> list[Recommendation]:
    now = now or datetime.now(timezone.utc)
    topics = db.scalars(
        select(Topic).where(Topic.active.is_(True), Topic.difficulty <= 5)
    ).all()
    topics = [topic for topic in topics if level in topic.levels]
    if available_topic_ids is not None:
        topics = [topic for topic in topics if topic.id in available_topic_ids]
    if not topics:
        return []

    progress_rows = db.scalars(
        select(TopicProgress).where(TopicProgress.user_id == user_id)
    ).all()
    progress = {row.topic_id: row for row in progress_rows}
    reviews = {
        row.topic_id: row
        for row in db.scalars(select(ReviewSchedule).where(ReviewSchedule.user_id == user_id)).all()
    }

    recommendations: list[Recommendation] = []
    for topic in topics:
        row = progress.get(topic.id)
        review = reviews.get(topic.id)
        due_at = as_utc(review.due_at) if review else None
        reason = "new"
        priority = 30.0

        if row is None or row.attempts == 0:
            reason = "new"
            priority = 30.0
        elif due_at is not None and due_at <= now:
            overdue_days = (now - due_at).total_seconds() / 86400
            reason = "review_due"
            priority = 110.0 + min(overdue_days, 10.0)
        elif row.mastery < 0.7:
            reason = "weak"
            priority = 60.0 + (0.7 - row.mastery) * 100.0
        elif row.mastery >= 0.85 and row.streak >= 3:
            reason = "consolidate"
            priority = 10.0
        else:
            reason = "keep_practising"
            priority = 20.0

        recommendations.append(
            Recommendation(
                topic_id=topic.id,
                name=topic.name,
                level=level,
                category=topic.category,
                reason=reason,
                priority=round(priority, 2),
                mastery=round(row.mastery, 3) if row else 0.0,
                attempts=row.attempts if row else 0,
                due_at=due_at.isoformat() if due_at else None,
            )
        )

    recommendations.sort(key=lambda item: item.priority, reverse=True)
    return recommendations[:limit]
