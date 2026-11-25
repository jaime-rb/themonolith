"""Lesson endpoints: the theory behind a task."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_optional_profile
from app.api.serializers import serialize_exercise
from app.config import get_settings
from app.constants import LANGUAGES, LEVEL_CODES, normalise_level
from app.db import get_db
from app.engines.exercise.generator import (
    ExerciseGenerator,
    ExerciseValidationError,
    InvalidGenerationRequest,
)
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable
from app.models import User
from app.services import lessons as service
from app.services import topic_explanations as guides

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


# --- Guide-driven lessons ---------------------------------------------------
#
# These coexist with the hand-written lessons above and answer a different
# question: the routes above return curated lessons for a topic, while these
# return the imported grammar syllabus itself, one block at a time.


def _language(value: str) -> str:
    language = (value or "en").strip().lower()
    if language not in LANGUAGES:
        raise HTTPException(status_code=400, detail=f"Unknown language '{value}'")
    return language


def _guide_fail(exc: guides.GuideError) -> HTTPException:
    status = 404 if exc.code == "not_found" else 400
    return HTTPException(status_code=status, detail={"message": str(exc), "code": exc.code})


@router.get("/guides")
def list_guides(
    language: str = Query(default="en", description="Language code, e.g. en or no"),
    level: str | None = Query(
        default=None,
        description=(
            "Only this level's syllabus. The lessons screen always sends the "
            "level being practised, so it never shows the whole library."
        ),
    ),
    profile: User | None = Depends(get_optional_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """The grammar syllabus: categories and blocks, in guide order.

    The profile is optional because the syllabus is content, not progress: it
    can be listed before anyone has signed in. When there is a profile, each
    block reports when it was last practised.
    """

    try:
        return guides.list_guides(
            db,
            get_settings(),
            language=_language(language),
            user_id=profile.id if profile else None,
            # The level is filtered in the service so only its guide file is
            # read: filtering here after loading all five was wasted work.
            level=_level(level) if level else None,
        )
    except guides.GuideError as exc:
        raise _guide_fail(exc) from exc


@router.get("/guides/{level}/{slug}")
def guide_block(
    level: str,
    slug: str,
    language: str = Query(default="en"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """One block's explanation, if it has been generated already.

    This never calls the model: opening the list must not cost anything. The
    client asks for generation explicitly when the learner opens the block.
    """

    try:
        block = guides.guide_block(get_settings(), _language(language), _level(level), slug)
    except guides.GuideError as exc:
        raise _guide_fail(exc) from exc
    row = guides.get_explanation(
        db, language=_language(language), level=_level(level), slug=slug
    )
    payload = guides.serialise_explanation(row, block=block)
    # What the screen may offer as a format. The topic link is resolved first so
    # a stale id cannot advertise formats the generator would then refuse.
    payload["exercise_types"] = guides.exercise_options(
        db,
        get_settings(),
        language=_language(language),
        level=_level(level),
        topic_id=guides.resolve_topic_id(db, _level(level), block["topic_id"]),
    )
    return payload


@router.post("/guides/{level}/{slug}/explain")
def explain_guide_block(
    level: str,
    slug: str,
    language: str = Query(default="en"),
    force: bool = Query(default=False, description="Regenerate an existing explanation"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Generate the explanation for a block, or return the cached one.

    The expensive path is deliberately a POST: it writes a row and may call a
    paid model, so it must not happen on a page load or a crawler.
    """

    try:
        return guides.explain(
            db,
            get_settings(),
            language=_language(language),
            level=_level(level),
            slug=slug,
            force=force,
        )
    except guides.GuideError as exc:
        raise _guide_fail(exc) from exc
    except ExerciseGenerationUnavailable as exc:
        raise HTTPException(
            status_code=503, detail={"message": str(exc), **exc.details}
        ) from exc


class GuidePracticeRequest(BaseModel):
    exercise_type: str | None = None
    difficulty: int | None = Field(default=None, ge=1, le=5)


@router.post("/guides/{level}/{slug}/practice")
def practice_guide_block(
    level: str,
    slug: str,
    payload: GuidePracticeRequest | None = None,
    language: str = Query(default="en"),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Generate an exercise for the block the learner just read.

    Every block is practicable. When the block maps to a catalogue topic that
    topic is used, so the attempt feeds topic progress and review scheduling as
    any other practice does. When it does not, the exercise is generated from the
    block itself — its name as the topic, its subtopics as the focus — and tagged
    with the block instead of a topic.
    """

    body = payload or GuidePracticeRequest()
    key = _level(level)
    try:
        block = guides.guide_block(get_settings(), _language(language), key, slug)
        topic_id = guides.resolve_topic_id(db, key, block["topic_id"])
        generator = ExerciseGenerator(db, get_settings())
        exercise = generator.generate(
            level=key,
            topic_id=topic_id,
            exercise_type=body.exercise_type,
            difficulty=body.difficulty,
            block_label=block["topic"],
            # Subtopics when the guide lists them, otherwise the block's one-line
            # description: the exercise must be about this block either way.
            focus=guides.block_focus(block),
            guide_block=guides.block_key(_language(language), key, slug),
        )
    except guides.GuideError as exc:
        raise _guide_fail(exc) from exc
    except InvalidGenerationRequest as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except ExerciseGenerationUnavailable as exc:
        raise HTTPException(
            status_code=503, detail={"message": str(exc), **exc.details}
        ) from exc
    except ExerciseValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "message": str(exc),
                "exercise_id": exc.exercise_id,
                "issues": exc.issues,
            },
        ) from exc

    return serialize_exercise(exercise)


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
