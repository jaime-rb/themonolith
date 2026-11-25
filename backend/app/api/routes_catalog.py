from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_optional_profile
from app.config import get_settings
from app.constants import CATEGORIES, EXERCISE_TYPES, LEVEL_CODES
from app.db import get_db
from app.engines.knowledge.catalog_loader import CatalogError
from app.engines.knowledge.importer import import_catalog
from app.engines.exercise.llm import is_stub_provider
from app.engines.exercise.llm.stub import bank_coverage
from app.engines.learning.progress import as_utc
from app.models import ExamType, Exercise, Level, Topic, TopicProgress, TopicRelation, User
from app.schemas.catalog import ImportReportOut, LevelOut, TopicDetail, TopicSummary
from app.services import topic_explanations
from app.services.objectives import list_objectives

router = APIRouter(tags=["catalogue"])


@router.get("/levels", response_model=list[LevelOut])
def list_levels(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    topics = db.scalars(select(Topic).where(Topic.active.is_(True))).all()
    levels = db.scalars(select(Level).order_by(Level.sort_order)).all()
    return [
        {
            "code": level.code,
            "name": level.name,
            "exam_name": level.exam_name,
            "language": level.language,
            "sort_order": level.sort_order,
            "topics_count": sum(1 for topic in topics if level.code in (topic.levels or [])),
        }
        for level in levels
    ]


@router.get("/catalog/categories")
def list_categories() -> dict[str, list[str]]:
    return {"categories": list(CATEGORIES), "exercise_types": list(EXERCISE_TYPES)}


def _matches(topic: Topic, level: str | None, category: str | None, query: str | None) -> bool:
    if not topic.active:
        return False
    if level and level not in (topic.levels or []):
        return False
    if category and topic.category != category:
        return False
    if query:
        needle = query.casefold()
        haystack = " ".join([topic.id, topic.name, topic.description, " ".join(topic.tags or [])]).casefold()
        if needle not in haystack:
            return False
    return True


@router.get("/topics", response_model=list[TopicSummary])
def list_topics(
    level: str | None = Query(default=None),
    category: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=200, ge=1, le=500),
    profile: User | None = Depends(get_optional_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    """Topics that match the filters, with when the profile last practised each.

    The timestamp is what lets the practice screen say "hace 3 días" and put the
    topics that have never been touched first, so it is part of the summary
    rather than a second request per topic.
    """

    if level:
        level = level.upper()
        if level not in LEVEL_CODES:
            raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")
    topics = db.scalars(select(Topic).order_by(Topic.category, Topic.name)).all()
    filtered = [topic for topic in topics if _matches(topic, level, category, q)]

    # Which topics have a lesson behind them. Only meaningful for a single
    # level: without one the list mixes levels that differ in guidance.
    with_lesson = (
        topic_explanations.lesson_topic_ids(db, get_settings(), level) if level else frozenset()
    )

    practised: dict[str, datetime | None] = {}
    if profile is not None and filtered:
        rows = db.execute(
            select(TopicProgress.topic_id, TopicProgress.last_attempt_at).where(
                TopicProgress.user_id == profile.id,
                TopicProgress.topic_id.in_([topic.id for topic in filtered]),
            )
        ).all()
        practised = {topic_id: last for topic_id, last in rows}

    return [
        {
            "id": topic.id,
            "name": topic.name,
            "description": topic.description,
            "category": topic.category,
            "difficulty": topic.difficulty,
            "levels": list(topic.levels or []),
            "subtopics": list(topic.subtopics or []),
            "tags": list(topic.tags or []),
            "exercise_types": list(topic.exercise_types or []),
            # SQLite stores naive datetimes; without a timezone the browser
            # reads the value as local time and the label is off by the offset.
            "last_practised_at": as_utc(practised.get(topic.id)),
            "has_lesson": topic.id in with_lesson,
        }
        for topic in filtered[:limit]
    ]


@router.get("/topics/{topic_id}", response_model=TopicDetail)
def get_topic(
    topic_id: str,
    profile: User | None = Depends(get_optional_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    topic = db.get(Topic, topic_id)
    if topic is None or not topic.active:
        raise HTTPException(status_code=404, detail="Topic not found")

    progress = (
        db.get(TopicProgress, (profile.id, topic_id)) if profile is not None else None
    )
    exercises = db.scalars(select(Exercise).where(Exercise.status == "VALIDATED")).all()
    exercise_count = sum(1 for exercise in exercises if topic_id in (exercise.topic_ids or []))

    relations = db.scalars(
        select(TopicRelation).where(
            (TopicRelation.topic_id == topic_id) | (TopicRelation.related_topic_id == topic_id)
        )
    ).all()
    related = []
    for relation in relations:
        other_id = relation.related_topic_id if relation.topic_id == topic_id else relation.topic_id
        other = db.get(Topic, other_id)
        if other:
            related.append(
                {
                    "topic_id": other.id,
                    "name": other.name,
                    "relation_type": relation.relation_type,
                }
            )

    return {
        "id": topic.id,
        "name": topic.name,
        "description": topic.description,
        "category": topic.category,
        "difficulty": topic.difficulty,
        "levels": list(topic.levels or []),
        "level_requirements": dict(topic.level_requirements or {}),
        "subtopics": list(topic.subtopics or []),
        "tags": list(topic.tags or []),
        "exercise_types": list(topic.exercise_types or []),
        "prerequisites": list(topic.prerequisites or []),
        "examples": list(topic.examples or []),
        "version": topic.version,
        "exercise_count": exercise_count,
        # The detail screen shows the same tag as the list. A topic is not a
        # level, so "has a lesson" is asked for every level it belongs to and
        # answered for the first one: the guide is per level, and the card has
        # to say something definite.
        "has_lesson": any(
            topic.id in topic_explanations.lesson_topic_ids(db, get_settings(), band)
            for band in (topic.levels or [])
            if band in LEVEL_CODES
        ),
        "related_topics": related,
        "progress": (
            {
                "attempts": progress.attempts,
                "correct": progress.correct,
                "accuracy": progress.accuracy,
                "mastery": progress.mastery,
                "confidence": progress.confidence,
                "streak": progress.streak,
                "next_review_at": as_utc(progress.next_review_at).isoformat()
                if progress.next_review_at
                else None,
            }
            if progress
            else None
        ),
    }


@router.get("/catalog/objectives/{level}")
def get_objectives(level: str, db: Session = Depends(get_db)) -> dict[str, object]:
    level = level.upper()
    if level not in LEVEL_CODES:
        raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")

    objectives = list_objectives(db, level)
    if objectives:
        return {
            "level": level,
            "version": objectives[0].version,
            "source": "database",
            "objectives": [
                {
                    "id": objective.id,
                    "statement": objective.statement,
                    "skill": objective.skill,
                    "topics": list(objective.topic_ids or []),
                    "success_criteria": objective.success_criteria,
                }
                for objective in objectives
            ],
        }

    path: Path = get_settings().syllabus_dir / "levels" / level / "learning_objectives.json"
    if not path.exists():
        raise HTTPException(status_code=404, detail=f"No learning objectives for {level}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["source"] = "file"
    return payload


@router.get("/exams/options")
def exam_options(db: Session = Depends(get_db)) -> list[dict[str, str]]:
    exams = db.scalars(select(ExamType).order_by(ExamType.level_code)).all()
    return [
        {"id": exam.id, "level": exam.level_code, "name": exam.name, "version": exam.version}
        for exam in exams
    ]


@router.get("/catalog/coverage/{level}")
def get_bank_coverage(level: str) -> dict[str, object]:
    level = level.upper()
    if level not in LEVEL_CODES:
        raise HTTPException(status_code=400, detail=f"Unknown level '{level}'")
    settings = get_settings()
    if not is_stub_provider(settings.llm_provider):
        return {
            "level": level,
            "provider": settings.llm_provider,
            "unrestricted": True,
            "topics": {},
            "covered_topic_count": 0,
        }
    coverage = bank_coverage(settings.examples_dir, level)
    return {
        "level": level,
        "provider": "stub",
        "unrestricted": False,
        "topics": coverage,
        "covered_topic_count": len(coverage),
    }


@router.get("/exams")
def list_exams(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    exams = db.scalars(select(ExamType).order_by(ExamType.level_code)).all()
    return [
        {
            "id": exam.id,
            "level": exam.level_code,
            "name": exam.name,
            "version": exam.version,
            "structure": exam.structure,
        }
        for exam in exams
    ]


@router.get("/exams/{level}")
def get_exam(level: str, db: Session = Depends(get_db)) -> dict[str, object]:
    level = level.upper()
    exam = db.scalar(select(ExamType).where(ExamType.level_code == level))
    if exam is None:
        raise HTTPException(status_code=404, detail=f"No exam structure for {level}")
    return {
        "id": exam.id,
        "level": exam.level_code,
        "name": exam.name,
        "version": exam.version,
        "structure": exam.structure,
    }


@router.post("/catalog/import", response_model=ImportReportOut)
def import_catalog_endpoint(db: Session = Depends(get_db)) -> dict[str, object]:
    settings = get_settings()
    try:
        report = import_catalog(db, settings.syllabus_dir)
    except CatalogError as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return report.as_dict()
