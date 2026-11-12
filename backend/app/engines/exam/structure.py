"""Access to the exam structures imported from the syllabus files."""

from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import ExamType


def list_exam_structures(db: Session) -> list[ExamType]:
    return list(db.scalars(select(ExamType).order_by(ExamType.level_code)).all())


_SCALE_RANGE = re.compile(r"(\d{3})\s*[-–]\s*(\d{3})")


def scale_range(exam: ExamType | None) -> tuple[int, int] | None:
    """Read the Cambridge scale band from the structure, e.g. 180-199."""

    if exam is None:
        return None
    match = _SCALE_RANGE.search(str((exam.structure or {}).get("scale", "")))
    if not match:
        return None
    low, high = int(match.group(1)), int(match.group(2))
    return (low, high) if low < high else None


def section_specs(db: Session, level: str) -> list[dict]:
    """Every paper section of a level, with its parts and official duration."""

    exam = db.scalar(select(ExamType).where(ExamType.level_code == level))
    if exam is None:
        return []
    sections: list[dict] = []
    for section in (exam.structure or {}).get("sections", []):
        parts = list(section.get("parts", []))
        if not parts:
            continue
        sections.append(
            {
                "skill": section.get("skill"),
                "name": section.get("name"),
                "duration_minutes": int(section.get("duration_minutes") or 0),
                "parts": parts,
                "item_count": sum(int(part.get("item_count") or 0) for part in parts),
            }
        )
    return sections


def find_section(db: Session, level: str, skill: str) -> dict | None:
    wanted = skill.upper()
    for section in section_specs(db, level):
        if str(section.get("skill", "")).upper() == wanted:
            return section
    return None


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
