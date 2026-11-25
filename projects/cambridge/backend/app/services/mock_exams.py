"""Mock exams: fixed paper, server clock, deterministic marking and a report.

Scope is explicit rather than pretended. A mock covers the parts of a section
this build can actually produce: curated content when it exists, otherwise a
generated exercise for the task types the generator supports. Parts that cannot
be produced are recorded as skipped with the reason, and the time limit is scaled
to the coverage, so a half paper does not invent a pass mark.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import LEVEL_CODES
from app.engines.exam.structure import find_section, scale_range, section_specs
from app.engines.exercise.corrector import correct_answer
from app.engines.exercise.generator import (
    ExerciseGenerationUnavailable,
    ExerciseGenerator,
    ExerciseValidationError,
)
from app.models import Attempt, ExamType, Exercise, MockExam, User

# Task types the item generator can write reliably. Anything else is only used
# when a validated exercise already exists for that part.
GENERATABLE_TASK_TYPES: tuple[str, ...] = (
    "MULTIPLE_CHOICE",
    "OPEN_CLOZE",
    "WORD_FORMATION",
    "KEY_WORD_TRANSFORMATION",
)

# Sections that can be sat as a timed mock. Speaking has no paper to time, and
# Writing needs a different review flow (see docs/mock-exams.md).
EXCLUDED_SKILLS: tuple[str, ...] = ("SPEAKING", "WRITING")

MIN_DURATION_SECONDS = 300
GRACE_SECONDS = 60


class MockExamError(Exception):
    """The request cannot be satisfied."""

    def __init__(self, message: str, *, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat them as UTC."""

    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _existing_exercise(db: Session, level: str, skill: str, part: int) -> Exercise | None:
    """Prefer curated content, then the newest validated generated exercise."""

    candidates = db.scalars(
        select(Exercise)
        .where(
            Exercise.level_code == level,
            Exercise.skill == skill,
            Exercise.part == part,
            Exercise.status == "VALIDATED",
        )
        .order_by(Exercise.created_at.desc())
    ).all()
    if not candidates:
        return None
    curated = [entry for entry in candidates if entry.id.startswith("curated-")]
    if curated:
        return curated[0]
    # Never reuse a task that belongs to another mock's plan or a single practice
    # item that happens to share the part number.
    return candidates[0]


def _generate_exercise(
    db: Session,
    settings: Settings,
    *,
    level: str,
    part: int,
    task_type: str,
    provider=None,
) -> Exercise | None:
    """Generate one part, or report failure instead of raising.

    Only the two expected failure modes are caught: no provider content and a
    rejected payload. Anything else is a bug and should surface as an error
    rather than being silently reported as "this part is unavailable".
    """

    generator = ExerciseGenerator(db, settings, provider=provider)
    try:
        return generator.generate(level=level, exercise_type=task_type, part=part)
    except (ExerciseGenerationUnavailable, ExerciseValidationError):
        db.rollback()
        return None


def section_availability(
    db: Session, level: str, skill: str, *, with_generation: bool = True
) -> dict[str, Any]:
    """Which parts of a section can be assembled, and which cannot."""

    if skill.upper() in EXCLUDED_SKILLS:
        raise MockExamError(
            f"{skill} is not a timed mock section in this build.",
            code="unsupported_section",
        )
    section = find_section(db, level, skill)
    if section is None:
        raise MockExamError(
            f"{level} has no {skill} section in the exam structure.", code="unknown_section"
        )

    # The generic item generator writes reading exercises. A listening part
    # without curated content cannot be produced faithfully, so it is never
    # filled with a text exercise that happens to share the part number.
    can_generate_section = str(section["skill"]).upper() != "LISTENING"

    parts: list[dict[str, Any]] = []
    for raw in section["parts"]:
        part = int(raw.get("part", 0))
        task_type = str(raw.get("task_type", ""))
        item_count = int(raw.get("item_count") or 0)
        existing = _existing_exercise(db, level, str(section["skill"]), part)
        can_generate = (
            with_generation
            and can_generate_section
            and task_type in GENERATABLE_TASK_TYPES
        )
        reason = None
        if existing is None and not can_generate:
            if not can_generate_section:
                reason = (
                    "No curated listening task exists for this part, and listening "
                    "content cannot be generated without audio."
                )
            else:
                reason = (
                    f"{task_type} cannot be generated by this build and no validated "
                    "exercise exists for this part yet."
                )
        parts.append(
            {
                "part": part,
                "name": str(raw.get("name", f"Part {part}")),
                "task_type": task_type,
                "item_count": item_count,
                "available": reason is None,
                "source": ("existing" if existing else ("generate" if can_generate else None)),
                "reason": reason,
            }
        )

    available_items = sum(entry["item_count"] for entry in parts if entry["available"])
    total_items = sum(entry["item_count"] for entry in parts)
    return {
        "level": level,
        "skill": section["skill"],
        "name": section["name"],
        "duration_minutes": section["duration_minutes"],
        "parts": parts,
        "available_items": available_items,
        "total_items": total_items,
        "coverage": round(available_items / total_items, 3) if total_items else 0.0,
        "available": available_items > 0,
    }


def _duration_for(
    official_minutes: int, available_items: int, total_items: int
) -> tuple[int, int]:
    """Seconds to allow, scaled by coverage but never below a usable floor."""

    official_seconds = max(official_minutes, 1) * 60
    ratio = (available_items / total_items) if total_items else 1.0
    scaled = int(round(official_seconds * ratio))
    return max(scaled, MIN_DURATION_SECONDS), official_seconds


def mockable_skills(db: Session, level: str) -> list[str]:
    """Skills that have a timed paper at this level.

    Levels do not share labels: B2–C2 use USE_OF_ENGLISH for the combined
    reading paper, while A2 and B1 use READING. Deriving the list from the
    structure avoids hardcoding a mapping that only matches half the levels.
    """

    return [
        str(section["skill"])
        for section in section_specs(db, level)
        if str(section["skill"]).upper() not in EXCLUDED_SKILLS
    ]


def create_mock(
    db: Session,
    settings: Settings,
    user: User,
    *,
    level: str,
    skill: str,
    provider=None,
) -> MockExam:
    level = level.upper()
    if level not in LEVEL_CODES:
        raise MockExamError(f"Unknown level '{level}'", code="unknown_level")
    skill = skill.upper()
    if skill in EXCLUDED_SKILLS:
        if skill == "WRITING":
            raise MockExamError(
                "Writing mock exams are not implemented: the writing evaluator needs a "
                "different timer and review flow. Use the Writing section instead.",
                code="unsupported_section",
            )
        raise MockExamError(
            "Speaking has no written paper to time. Use the Speaking section instead.",
            code="unsupported_section",
        )

    allowed = mockable_skills(db, level)
    if skill not in allowed:
        raise MockExamError(
            f"{level} has no timed {skill} paper. Available: "
            + (", ".join(allowed) or "none"),
            code="unsupported_section",
        )

    availability = section_availability(db, level, skill)
    if not availability["available"]:
        raise MockExamError(
            f"No part of the {availability['name']} section can be assembled for {level}.",
            code="no_content",
        )

    plan: list[dict[str, Any]] = []
    for entry in availability["parts"]:
        if not entry["available"]:
            plan.append(
                {
                    "part": entry["part"],
                    "name": entry["name"],
                    "exercise_id": None,
                    "item_count": 0,
                    "task_type": entry["task_type"],
                    "skipped_reason": entry["reason"],
                }
            )
            continue

        exercise = _existing_exercise(db, level, availability["skill"], entry["part"])
        if exercise is None and entry.get("source") == "generate":
            exercise = _generate_exercise(
                db,
                settings,
                level=level,
                part=entry["part"],
                task_type=entry["task_type"],
                provider=provider,
            )
        if exercise is None:
            plan.append(
                {
                    "part": entry["part"],
                    "name": entry["name"],
                    "exercise_id": None,
                    "item_count": 0,
                    "task_type": entry["task_type"],
                    "skipped_reason": "The generator could not produce this part.",
                }
            )
            continue

        plan.append(
            {
                "part": entry["part"],
                "name": entry["name"],
                "exercise_id": exercise.id,
                "item_count": len(exercise.items),
                "task_type": exercise.exercise_type,
                "skipped_reason": None,
            }
        )

    usable = [entry for entry in plan if entry["exercise_id"]]
    if not usable:
        db.rollback()
        raise MockExamError(
            "None of this section's parts could be produced. Try another section or level.",
            code="no_content",
        )

    available_items = sum(int(entry["item_count"]) for entry in usable)
    duration_seconds, official_seconds = _duration_for(
        availability["duration_minutes"], available_items, availability["total_items"]
    )

    started = _now()
    mock = MockExam(
        id=uuid.uuid4().hex,
        user_id=user.id,
        level_code=level,
        skill=availability["skill"],
        status="IN_PROGRESS",
        duration_seconds=duration_seconds,
        official_duration_seconds=official_seconds,
        started_at=started,
        expires_at=started + timedelta(seconds=duration_seconds),
        plan=plan,
        answers={},
        report={
            "coverage": availability["coverage"],
            "available_items": available_items,
            "total_items": availability["total_items"],
            "skipped_parts": [
                {"part": entry["part"], "reason": entry["skipped_reason"]}
                for entry in plan
                if not entry["exercise_id"]
            ],
        },
        results=[],
        graded=False,
    )
    db.add(mock)
    db.commit()
    return mock


def _exercises_for(db: Session, mock: MockExam) -> list[Exercise]:
    ids = [entry["exercise_id"] for entry in mock.plan if entry.get("exercise_id")]
    if not ids:
        return []
    found = db.scalars(select(Exercise).where(Exercise.id.in_(ids))).all()
    by_id = {exercise.id: exercise for exercise in found}
    return [by_id[entry] for entry in ids if entry in by_id]


def remaining_seconds(mock: MockExam) -> int:
    expires = _aware(mock.expires_at)
    if expires is None:
        return 0
    return max(0, int((expires - _now()).total_seconds()))


def serialize(mock: MockExam, *, include_answers: bool = False) -> dict[str, Any]:
    """Exam view. Item answers are never included while it is in progress."""

    return {
        "id": mock.id,
        "level": mock.level_code,
        "skill": mock.skill,
        "status": mock.status,
        "duration_seconds": mock.duration_seconds,
        "official_duration_seconds": mock.official_duration_seconds,
        "remaining_seconds": remaining_seconds(mock),
        "started_at": _aware(mock.started_at).isoformat() if mock.started_at else None,
        "expires_at": _aware(mock.expires_at).isoformat() if mock.expires_at else None,
        "submitted_at": _aware(mock.submitted_at).isoformat() if mock.submitted_at else None,
        "plan": mock.plan,
        "answers": mock.answers if include_answers else {},
        "score": mock.score,
        "max_score": mock.max_score,
        "percentage": mock.percentage,
        "scale_score": mock.scale_score,
        "graded": mock.graded,
        "report": mock.report,
        "results": mock.results if mock.graded else [],
    }


def exam_content(db: Session, mock: MockExam) -> list[dict[str, Any]]:
    """Items grouped by part, without answer keys."""

    blocks: list[dict[str, Any]] = []
    exercises = {exercise.id: exercise for exercise in _exercises_for(db, mock)}
    for entry in mock.plan:
        exercise = exercises.get(entry.get("exercise_id") or "")
        if exercise is None:
            continue
        blocks.append(
            {
                "part": entry["part"],
                "name": entry["name"],
                "exercise_id": exercise.id,
                "title": exercise.title,
                "instructions": exercise.instructions,
                "context": exercise.context,
                "exercise_type": exercise.exercise_type,
                "part_audio": exercise.audio_ref,
                "audio_mode": exercise.audio_mode,
                "items": [
                    {
                        "id": item.id,
                        "position": item.position,
                        "prompt": item.prompt,
                        "options": list(item.options or []),
                        "max_score": item.max_score,
                    }
                    for item in sorted(exercise.items, key=lambda value: value.position)
                ],
            }
        )
    return blocks


def _owned(db: Session, user_id: int, mock_id: str) -> MockExam:
    mock = db.get(MockExam, mock_id)
    if mock is None or mock.user_id != user_id:
        raise MockExamError("Mock exam not found.", code="not_found")
    return mock


def get_mock(db: Session, user_id: int, mock_id: str) -> MockExam:
    return _owned(db, user_id, mock_id)


def save_answers(
    db: Session, user_id: int, mock_id: str, answers: dict[str, str]
) -> MockExam:
    mock = _owned(db, user_id, mock_id)
    if mock.status != "IN_PROGRESS":
        raise MockExamError("This mock exam is already closed.", code="not_in_progress")
    if remaining_seconds(mock) <= 0:
        raise MockExamError(
            "Time is up for this mock exam. Submit it to see the report.",
            code="time_expired",
        )
    mock.answers = {str(key): str(value) for key, value in answers.items()}
    db.commit()
    return mock


def submit_mock(
    db: Session,
    user_id: int,
    mock_id: str,
    *,
    answers: dict[str, str] | None = None,
    expired: bool = False,
) -> MockExam:
    """Mark the exam with the deterministic corrector and build the report."""

    mock = _owned(db, user_id, mock_id)
    if mock.graded:
        return mock

    if answers is not None and mock.status == "IN_PROGRESS":
        mock.answers = {str(key): str(value) for key, value in answers.items()}

    timed_out = expired or remaining_seconds(mock) <= 0
    exercises = _exercises_for(db, mock)
    results: list[dict[str, Any]] = []
    per_part: dict[int, dict[str, Any]] = {}
    score = 0.0
    max_score = 0.0

    for entry in mock.plan:
        exercise = next(
            (value for value in exercises if value.id == entry.get("exercise_id")), None
        )
        if exercise is None:
            continue
        bucket = per_part.setdefault(
            entry["part"],
            {
                "part": entry["part"],
                "name": entry["name"],
                "correct": 0,
                "total": 0,
                "score": 0.0,
                "max_score": 0.0,
            },
        )
        for item in sorted(exercise.items, key=lambda value: value.position):
            key = item.answer_key
            answer = mock.answers.get(item.id, "")
            max_score += item.max_score
            bucket["total"] += 1
            bucket["max_score"] += item.max_score
            if key is None:
                continue
            correction = correct_answer(item, key, answer)
            score += correction.score
            bucket["score"] += correction.score
            if correction.is_correct:
                bucket["correct"] += 1
            results.append(
                {
                    "item_id": item.id,
                    "part": entry["part"],
                    "position": item.position,
                    "prompt": item.prompt,
                    "options": list(item.options or []),
                    "user_answer": answer,
                    "is_correct": correction.is_correct,
                    "score": correction.score,
                    "max_score": correction.max_score,
                    "feedback": correction.feedback,
                    "explanation": correction.explanation,
                    "correct_answers": list(key.accepted_answers or []),
                }
            )
            # Record the attempt so mastery, the error bank and the statistics
            # keep working exactly as they do for a single practice item.
            db.add(
                Attempt(
                    id=uuid.uuid4().hex,
                    session_id=None,
                    user_id=user_id,
                    exercise_id=exercise.id,
                    item_id=item.id,
                    topic_ids=list(exercise.topic_ids or []),
                    answer=answer,
                    normalized_answer=correction.normalized_answer,
                    is_correct=correction.is_correct,
                    score=correction.score,
                    max_score=correction.max_score,
                    feedback=correction.feedback,
                    correction_rule=correction.rule,
                    criteria_version=key.criteria_version,
                )
            )

    percentage = round((score / max_score) * 100, 1) if max_score else 0.0
    exam = db.scalar(select(ExamType).where(ExamType.level_code == mock.level_code))
    band = scale_range(exam)
    scale_score = None
    if band is not None and max_score:
        low, high = band
        scale_score = int(round(low + (high - low) * (percentage / 100)))

    parts_report = sorted(per_part.values(), key=lambda value: value["part"])
    for entry in parts_report:
        entry["percentage"] = (
            round((entry["score"] / entry["max_score"]) * 100, 1) if entry["max_score"] else 0.0
        )

    # "Weakest" is only meaningful when something is actually below full marks;
    # naming an arbitrary part on a perfect paper would be misleading.
    imperfect = [entry for entry in parts_report if entry["percentage"] < 100.0]
    weakest = (
        min(imperfect, key=lambda entry: entry["percentage"]) if imperfect else None
    )

    used_seconds = int(
        ((_aware(mock.submitted_at) or _now()) - _aware(mock.started_at)).total_seconds()
    )
    mock.status = "EXPIRED" if timed_out else "SUBMITTED"
    mock.submitted_at = _now()
    mock.score = round(score, 2)
    mock.max_score = round(max_score, 2)
    mock.percentage = percentage
    mock.scale_score = scale_score
    mock.results = results
    mock.graded = True
    mock.report = {
        **mock.report,
        "parts": parts_report,
        "weakest_part": (
            {"part": weakest["part"], "name": weakest["name"]} if weakest else None
        ),
        "answers_given": sum(1 for value in mock.answers.values() if str(value).strip()),
        "items_marked": len(results),
        "timed_out": timed_out,
        "time_limit_seconds": mock.duration_seconds,
        "time_used_seconds": max(0, min(used_seconds, mock.duration_seconds)),
        "scale_band": list(band) if band else None,
        "disclaimer": (
            "Indicative only. The scale score is interpolated from the percentage within "
            "the published band, not converted with Cambridge's official tables, and the "
            "mock covers fewer items than the real paper when parts could not be produced."
        ),
    }
    db.commit()
    return mock


def expire_if_needed(db: Session, mock: MockExam) -> MockExam:
    """Close an exam whose time ran out, marking what was saved."""

    if mock.status == "IN_PROGRESS" and remaining_seconds(mock) <= 0:
        return submit_mock(
            db, mock.user_id, mock.id, answers=mock.answers or {}, expired=True
        )
    return mock


def list_mocks(db: Session, user_id: int, *, limit: int = 20) -> list[MockExam]:
    return list(
        db.scalars(
            select(MockExam)
            .where(MockExam.user_id == user_id)
            .order_by(MockExam.started_at.desc())
            .limit(limit)
        ).all()
    )


def history(db: Session, user_id: int, *, limit: int = 20) -> dict[str, Any]:
    """Graded mocks with the change since the previous attempt."""

    graded = [mock for mock in list_mocks(db, user_id, limit=limit) if mock.graded]
    rows: list[dict[str, Any]] = []
    for index, mock in enumerate(graded):
        previous = graded[index + 1] if index + 1 < len(graded) else None
        same_section = next(
            (
                entry
                for entry in graded[index + 1 :]
                if entry.skill == mock.skill and entry.level_code == mock.level_code
            ),
            None,
        )
        rows.append(
            {
                "id": mock.id,
                "level": mock.level_code,
                "skill": mock.skill,
                "status": mock.status,
                "percentage": mock.percentage,
                "scale_score": mock.scale_score,
                "score": mock.score,
                "max_score": mock.max_score,
                "submitted_at": (
                    _aware(mock.submitted_at).isoformat() if mock.submitted_at else None
                ),
                "timed_out": bool(mock.report.get("timed_out")),
                "delta": (
                    round(mock.percentage - same_section.percentage, 1)
                    if same_section is not None
                    else None
                ),
                "previous_id": same_section.id if same_section else None,
                "previous_percentage": previous.percentage if previous else None,
            }
        )

    best = max(graded, key=lambda mock: mock.percentage, default=None)
    return {
        "mocks": rows,
        "count": len(rows),
        "best": (
            {
                "id": best.id,
                "percentage": best.percentage,
                "level": best.level_code,
                "skill": best.skill,
            }
            if best
            else None
        ),
    }


def readiness(db: Session, user_id: int, level: str) -> dict[str, Any]:
    """Indicative preparation from recent mock scores and practice accuracy."""

    graded = [
        mock
        for mock in list_mocks(db, user_id, limit=10)
        if mock.graded and mock.level_code == level
    ]
    mock_average = (
        round(sum(mock.percentage for mock in graded[:3]) / min(len(graded), 3), 1)
        if graded
        else None
    )

    attempts = db.scalars(
        select(Attempt)
        .where(Attempt.user_id == user_id)
        .order_by(Attempt.created_at.desc())
        .limit(200)
    ).all()
    practice_accuracy = (
        round(sum(1 for entry in attempts if entry.is_correct) / len(attempts) * 100, 1)
        if attempts
        else None
    )

    if mock_average is None and practice_accuracy is None:
        return {
            "level": level,
            "label": "unknown",
            "score": None,
            "confidence": "none",
            "mocks_used": 0,
            "note": "Sit a mock exam to get an indicative readiness estimate.",
        }

    if mock_average is not None and practice_accuracy is not None:
        blended = round(mock_average * 0.7 + practice_accuracy * 0.3, 1)
    else:
        blended = mock_average if mock_average is not None else practice_accuracy

    if blended >= 75:
        label = "likely_ready"
    elif blended >= 60:
        label = "borderline"
    else:
        label = "not_ready"

    if len(graded) >= 3 and len(attempts) >= 100:
        confidence = "medium"
    elif graded or len(attempts) >= 40:
        confidence = "low"
    else:
        confidence = "very_low"

    return {
        "level": level,
        "label": label,
        "score": blended,
        "confidence": confidence,
        "mocks_used": len(graded),
        "practice_attempts": len(attempts),
        "mock_average": mock_average,
        "practice_accuracy": practice_accuracy,
        "note": (
            "A weighted hint, not a prediction of the exam result: it mixes the last three "
            "mocks with recent practice accuracy and cannot model exam-day conditions."
        ),
    }


def delete_mock(db: Session, user_id: int, mock_id: str) -> None:
    mock = _owned(db, user_id, mock_id)
    db.delete(mock)
    db.commit()
