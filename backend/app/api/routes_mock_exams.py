"""Mock exam endpoints.

The server owns the clock: remaining time, expiry and marking all happen here,
so a paused tab or a changed system clock cannot extend the exam. Answer keys
are only returned after submission — that is what "helps are locked" means in
this build, and it is enforced by the API rather than by hiding buttons.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_profile
from app.config import get_settings
from app.constants import LEVEL_CODES
from app.db import get_db
from app.models import MockExam, User
from app.services import mock_exams

router = APIRouter(prefix="/mock-exams", tags=["mock exams"])

_STATUS_FOR = {
    "not_found": 404,
    "not_in_progress": 409,
    "time_expired": 409,
    "no_content": 409,
}


def _fail(exc: mock_exams.MockExamError) -> HTTPException:
    return HTTPException(
        status_code=_STATUS_FOR.get(exc.code, 400),
        detail={"message": str(exc), "code": exc.code},
    )


def _level(value: str | None, fallback: str | None) -> str:
    resolved = (value or fallback or "B1").upper()
    if resolved not in LEVEL_CODES:
        raise HTTPException(status_code=400, detail=f"Unknown level '{value}'")
    return resolved


class StartMockRequest(BaseModel):
    level: str | None = None
    skill: str = Field(default="USE_OF_ENGLISH")


class SaveAnswersRequest(BaseModel):
    answers: dict[str, str] = Field(default_factory=dict)


class SubmitRequest(BaseModel):
    answers: dict[str, str] | None = None


def _payload(db: Session, mock: MockExam, *, content: bool = False) -> dict[str, object]:
    payload = mock_exams.serialize(mock, include_answers=True)
    if content:
        payload["content"] = mock_exams.exam_content(db, mock)
    return payload


@router.get("/sections")
def sections(
    level: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    """Which sections can be sat as a mock, and with how much coverage."""

    resolved = _level(level, profile.preferred_level)
    result: list[dict[str, object]] = []
    for skill in mock_exams.mockable_skills(db, resolved):
        try:
            availability = mock_exams.section_availability(db, resolved, skill)
        except mock_exams.MockExamError:
            continue
        availability["supported"] = True
        result.append(availability)

    # Writing and Speaking are reported so the UI can explain why they are not
    # offered, instead of silently omitting them.
    for skill, reason in (
        (
            "WRITING",
            "Writing mock exams need a different timer and review flow; use the "
            "Writing section for now.",
        ),
        ("SPEAKING", "Speaking has no written paper to time; use the Speaking section."),
    ):
        result.append(
            {
                "level": resolved,
                "skill": skill,
                "name": skill.title(),
                "duration_minutes": 0,
                "parts": [],
                "available_items": 0,
                "total_items": 0,
                "coverage": 0.0,
                "available": False,
                "supported": False,
                "reason": reason,
            }
        )
    return result


@router.post("", status_code=201)
def start_mock(
    payload: StartMockRequest,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        mock = mock_exams.create_mock(
            db,
            get_settings(),
            profile,
            level=_level(payload.level, profile.preferred_level),
            skill=payload.skill,
        )
    except mock_exams.MockExamError as exc:
        raise _fail(exc) from exc
    return _payload(db, mock, content=True)


@router.get("")
def list_mocks(
    limit: int = Query(default=20, ge=1, le=100),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    mocks = mock_exams.list_mocks(db, profile.id, limit=limit)
    return [mock_exams.serialize(mock, include_answers=False) for mock in mocks]


@router.get("/history")
def mock_history(
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return mock_exams.history(db, profile.id)


@router.get("/readiness")
def readiness(
    level: str | None = Query(default=None),
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    return mock_exams.readiness(db, profile.id, _level(level, profile.preferred_level))


@router.get("/{mock_id}")
def get_mock(
    mock_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        mock = mock_exams.get_mock(db, profile.id, mock_id)
        mock = mock_exams.expire_if_needed(db, mock)
    except mock_exams.MockExamError as exc:
        raise _fail(exc) from exc
    return _payload(db, mock, content=not mock.graded)


@router.patch("/{mock_id}")
def save_answers(
    mock_id: str,
    payload: SaveAnswersRequest,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Autosave. Partial progress is the normal state, not an error."""

    try:
        mock = mock_exams.save_answers(db, profile.id, mock_id, payload.answers)
    except mock_exams.MockExamError as exc:
        raise _fail(exc) from exc
    return mock_exams.serialize(mock, include_answers=True)


@router.post("/{mock_id}/submit")
def submit(
    mock_id: str,
    payload: SubmitRequest | None = None,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        mock = mock_exams.submit_mock(
            db,
            profile.id,
            mock_id,
            answers=(payload.answers if payload else None),
        )
    except mock_exams.MockExamError as exc:
        raise _fail(exc) from exc
    return _payload(db, mock)


@router.delete("/{mock_id}", status_code=204)
def delete_mock(
    mock_id: str,
    profile: User = Depends(get_current_profile),
    db: Session = Depends(get_db),
) -> None:
    try:
        mock_exams.delete_mock(db, profile.id, mock_id)
    except mock_exams.MockExamError as exc:
        raise _fail(exc) from exc
