"""Learning objective lookups.

Objectives are the pedagogical target behind a topic list. They let the
application link a generated exercise to the syllabus statements it assesses,
which in turn allows objective-level reporting later.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LearningObjective


def list_objectives(db: Session, level: str) -> list[LearningObjective]:
    return list(
        db.scalars(
            select(LearningObjective)
            .where(LearningObjective.level_code == level, LearningObjective.active.is_(True))
            .order_by(LearningObjective.id)
        ).all()
    )


def objectives_for_topics(db: Session, level: str, topic_ids: list[str]) -> list[str]:
    """Return the ids of objectives at ``level`` that mention any topic."""

    if not topic_ids:
        return []
    wanted = set(topic_ids)
    return [
        objective.id
        for objective in list_objectives(db, level)
        if wanted.intersection(objective.topic_ids or [])
    ]
