"""Lesson endpoints: the theory behind a task."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.constants import LEVEL_CODES, normalise_level
from app.db import get_db
from app.services import lessons as service

router = APIRouter(prefix="/lessons", tags=["lessons"])


def _fail(exc: service.LessonError) -> HTTPException:
    status = 404 if exc.code == "not_found" else 400
    return HTTPException(status_code=status, detail={"message": str(exc), "code": exc.code})


def _level(value: str) -> str:
    key = normalise_level(value)
    if key not in LEVEL_CODES:
        raise HTTPException(status_code=400, detail=f"Unknown level '{value}'")
    return key


@router.get("")
def list_lessons(
    level: str | None = Query(default=None, description="CEFR level key, e.g. B1 or NO:B1"),
    topic_id: str | None = Query(default=None),
    task_type: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    """Lessons, newest catalogue first, filtered by level, topic or task.

    With no level the whole catalogue is listed; the client normally passes the
    active level so the list matches what the learner is practising.
    """

    return service.list_lessons(
        db,
        level=_level(level) if level else None,
        topic_id=topic_id,
        task_type=task_type,
        query=q,
        limit=limit,
    )


@router.get("/for-topic")
def lesson_for_topic(
    level: str = Query(description="CEFR level key, e.g. B1 or NO:B1"),
    topic_id: str = Query(description="Topic id the exercise practises"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """The lesson behind a topic at a level, or null when there is none.

    This is what the practice screen calls before generating an exercise: "read
    this first" should be offered when it exists, and simply absent when it does
    not. It is not an error to have no lesson.
    """

    lesson = service.lesson_for_topic(db, level=_level(level), topic_id=topic_id)
    return {"lesson": lesson}


@router.get("/coverage")
def coverage(
    level: str = Query(description="CEFR level key, e.g. B1 or NO:B1"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """How much of a level's catalogue has a lesson behind it."""

    return service.coverage(db, level=_level(level))


@router.get("/languages")
def lesson_languages() -> dict[str, list[str]]:
    """Languages that have a lesson catalogue, so the client can hide empty tabs."""

    return {"languages": ["en", "no"]}


# Declared after the static paths and last among the slug routes: "/{lesson_id}"
# is int-typed, so "/languages" would otherwise be parsed as an id and 422.
@router.get("/{lesson_id}")
def get_lesson(
    lesson_id: int,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return service.get_lesson(db, lesson_id)
    except service.LessonError as exc:
        raise _fail(exc) from exc


@router.get("/by-slug/{slug}")
def get_lesson_by_slug(
    slug: str,
    level: str = Query(description="CEFR level key, e.g. B1 or NO:B1"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """A lesson by its stable slug, so a URL can be readable and shareable."""

    key = _level(level)
    found = service.list_lessons(db, level=key, limit=500)
    match = next((row for row in found if row["slug"] == slug.lower()), None)
    if match is None:
        raise HTTPException(
            status_code=404,
            detail={"message": f"No lesson '{slug}' at {key}.", "code": "not_found"},
        )
    return service.get_lesson(db, int(match["id"]))
