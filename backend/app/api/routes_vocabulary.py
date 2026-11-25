"""Vocabulary review endpoints.

Content is whatever was imported with `scripts/import_wordlist.py`; this module
never ships a word list of its own. Progress is per profile like everything else.
"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.config import get_settings
from app.db import get_db
from app.models import User
from app.services import vocabulary as service
from app.services import vocabulary_cloze as cloze_service

router = APIRouter(prefix="/vocabulary", tags=["vocabulary"])

_STATUS_FOR = {
    "not_found": 404,
    "unknown_level": 400,
    "invalid_result": 400,
    "invalid_difficulty": 400,
    "definition_pending": 409,
    "cloze_pending": 409,
    "cloze_missing": 409,
    "provider_unsupported": 503,
    "provider_error": 502,
}


def _fail(exc: service.VocabularyError) -> HTTPException:
    return HTTPException(
        status_code=_STATUS_FOR.get(exc.code, 400),
        detail={"message": str(exc), "code": exc.code},
    )


class ReviewRequest(BaseModel):
    entry_id: int
    result: str = Field(description="known, forgot or unsure")


class ClozeAnswerRequest(BaseModel):
    choice: str = Field(description="The option the learner picked")
    difficulty: str = Field(
        default="standard",
        description="standard or hard: which of the two exercises is being graded",
    )


class ClozePrefetchRequest(BaseModel):
    entry_ids: list[int] = Field(
        default_factory=list, description="Cards the learner is about to reach"
    )
    difficulty: str = Field(
        default="standard", description="Which exercise the cards will need"
    )


@router.get("/session")
def session(
    levels: str | None = Query(
        default=None, description="Comma separated CEFR levels, e.g. B1,B2,C1"
    ),
    level: str | None = Query(default=None, description="Deprecated: use levels"),
    limit: int = Query(default=service.MAX_SESSION, ge=1, le=service.MAX_SESSION),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Words due now plus a few new ones from the levels the learner picked.

    The selection is independent of the practice level in the header, and it is
    taken literally: B1,B2,C1 reviews those three and nothing else. With no
    selection the profile's own level is used, alone.
    """

    try:
        selected = service.parse_levels(
            levels or level, default=profile.preferred_level or "B1"
        )
        return service.due_words(db, profile, levels=selected, limit=limit)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.post("/review")
def review(
    payload: ReviewRequest,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return service.review_word(
            db, profile, entry_id=payload.entry_id, result=payload.result
        )
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.post("/{entry_id}/define")
def define(
    entry_id: int,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Write the meaning of a word the imported list left blank.

    Called when the learner says they do not know the word, which is the only
    moment a model call is worth paying for. The result is stored on the entry,
    so the same word is never paid for twice by any profile using this database.
    """

    try:
        return service.describe_word(
            db, profile, entry_id=entry_id, settings=get_settings()
        )
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.post("/cloze/prefetch")
def prefetch_clozes(
    payload: ClozePrefetchRequest,
    background: BackgroundTasks,
    profile: User = Depends(get_current_profile),
) -> dict[str, object]:
    """Write the sentences for the cards the learner is about to reach.

    The reply is sent first and the model works afterwards, so opening the next
    card finds the exercise already stored instead of waiting for it. Only cards
    without a sentence are written, and only the first few ids are used.
    """

    pending = [entry_id for entry_id in payload.entry_ids if entry_id > 0]
    if pending:
        background.add_task(
            cloze_service.prefetch, pending, payload.difficulty
        )
    return {"queued": min(len(pending), cloze_service.PREFETCH_AHEAD)}


@router.get("/{entry_id}/cloze")
def cloze(
    entry_id: int,
    difficulty: str = Query(
        default="standard",
        description=(
            "standard rules options out at a glance; hard makes every option "
            "plausible and decides on collocation or a subtle difference in meaning"
        ),
    ),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """The fill-the-gap exercise for a word, written the first time it is asked for.

    The word itself is not in the payload: it is the answer. It appears in the
    response to an answer, together with the meaning, so the learner can see what
    the sentence was actually saying.

    Two exercises exist per word, one per difficulty, and they are cached
    separately: turning the hard mode on never overwrites the standard sentence.
    """

    try:
        return cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            difficulty=difficulty,
        )
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.post("/{entry_id}/cloze/answer")
def answer_cloze(
    entry_id: int,
    payload: ClozeAnswerRequest,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Grade a choice and move the word's schedule, exactly as a card does."""

    try:
        return cloze_service.answer(
            db,
            profile,
            entry_id=entry_id,
            choice=payload.choice,
            difficulty=payload.difficulty,
        )
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.delete("/{entry_id}/cloze", status_code=200)
def reset_cloze(
    entry_id: int,
    difficulty: str = Query(default="standard"),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Throw away a sentence that does not work, so the next request writes a new one."""

    try:
        cloze_service.reset(db, entry_id=entry_id, difficulty=difficulty)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc
    return {"entry_id": entry_id, "difficulty": difficulty, "reset": True}


@router.post("/{entry_id}/dismiss")
def dismiss(
    entry_id: int,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """I already knew this one: skip it without pretending it was a review."""

    try:
        return service.dismiss_word(db, profile, entry_id=entry_id)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.delete("/{entry_id}/state", status_code=200)
def reset(
    entry_id: int,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return service.reset_word(db, profile, entry_id=entry_id)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.get("/words")
def words(
    level: str | None = Query(default=None),
    status: str | None = Query(default=None),
    topic: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    if status and status not in {"new", "learning", "known"}:
        raise HTTPException(status_code=400, detail="status must be new, learning or known")
    return service.list_words(
        db,
        profile,
        level=level.upper() if level else None,
        status=status,
        topic=topic,
        query=q,
        limit=limit,
        offset=offset,
    )


@router.get("/stats")
def stats(
    levels: str | None = Query(default=None),
    level: str | None = Query(default=None, description="Deprecated: use levels"),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Counts over a level selection, or over the whole list when none is given."""

    try:
        selected = service.parse_levels(levels or level) if (levels or level) else None
        return service.stats(db, profile, levels=selected)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc


@router.get("/topics")
def topics(
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    return service.topics(db)


@router.get("/levels")
def levels(
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    """Words available per level, so the picker can total a selection itself."""

    return service.level_counts(db)


# Declared last on purpose: "/{entry_id}" would otherwise capture "/levels",
# "/words", "/stats" and "/topics", and FastAPI answers 422 instead of falling
# through to the static route.
@router.get("/{entry_id}")
def entry(
    entry_id: int,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """One word with its meaning and this profile's schedule.

    Used by the adaptive session, which needs a card for a word it has already
    chosen. It reads only: nothing is written and no model is called, so opening
    a step cannot fail on a provider.
    """

    try:
        return service.entry_detail(db, profile, entry_id=entry_id)
    except service.VocabularyError as exc:
        raise _fail(exc) from exc
