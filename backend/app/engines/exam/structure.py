"""Access to the exam structures imported from the syllabus files."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ExamType


def list_exam_structures(db: Session) -> list[ExamType]:
    return list(db.scalars(select(ExamType).order_by(ExamType.level_code)).all())


def find_part(db: Session, level: str, skill: str, part: int) -> dict | None:
    exam = db.scalar(select(ExamType).where(ExamType.level_code == level))
    if exam is None:
        return None
    for section in exam.structure.get("sections", []):
        if section.get("skill") != skill:
            continue
        for candidate in section.get("parts", []):
            if int(candidate.get("part", 0)) == part:
                return {
                    **candidate,
                    "skill": skill,
                    "section": section.get("name"),
                    "duration_minutes": section.get("duration_minutes"),
                }
    return None
