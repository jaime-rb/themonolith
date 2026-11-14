"""Lesson lookup and import.

A lesson is the theory behind a task, so the two questions this service answers
are "what can I read about this topic?" and "what can I read at this level?".
Both are level-scoped: the same topic is a different lesson at A1 and C1.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.constants import level_dir_name, level_language, normalise_level
from app.models import Lesson

# Section kinds the renderer understands. Rejecting anything else at import keeps
# the client from having to guard against unknown blocks at render time.
SECTION_KINDS = (
    "paragraph",
    "rule",
    "examples",
    "table",
    "warning",
    "tip",
    "steps",
)


class LessonError(Exception):
    """The request cannot be satisfied."""

    def __init__(self, message: str, *, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


def _serialise(lesson: Lesson, *, full: bool) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": lesson.id,
        "level": lesson.level_code,
        "language": lesson.language,
        "slug": lesson.slug,
        "title": lesson.title,
        "summary": lesson.summary,
        "topic_id": lesson.topic_id,
        "task_type": lesson.task_type,
        "difficulty": lesson.difficulty,
        "estimated_minutes": lesson.estimated_minutes,
    }
    if full:
        payload["sections"] = list(lesson.sections or [])
        payload["version"] = lesson.version
    else:
        # The list screen wants a hint of the content, not the whole lesson.
        payload["section_count"] = len(lesson.sections or [])
    return payload


def list_lessons(
    db: Session,
    *,
    level: str | None = None,
    topic_id: str | None = None,
    task_type: str | None = None,
    query: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    stmt = select(Lesson).where(Lesson.active.is_(True))
    if level:
        stmt = stmt.where(Lesson.level_code == normalise_level(level))
    if topic_id:
        stmt = stmt.where(Lesson.topic_id == topic_id)
    if task_type:
        stmt = stmt.where(Lesson.task_type == task_type.upper())
    if query:
        needle = f"%{query.strip().lower()}%"
        stmt = stmt.where(Lesson.title.ilike(needle) | Lesson.summary.ilike(needle))

    rows = db.scalars(stmt.order_by(Lesson.level_code, Lesson.difficulty, Lesson.title).limit(limit)).all()
    return [_serialise(row, full=False) for row in rows]


def get_lesson(db: Session, lesson_id: int) -> dict[str, Any]:
    lesson = db.get(Lesson, lesson_id)
    if lesson is None or not lesson.active:
        raise LessonError("Lesson not found.", code="not_found")
    return _serialise(lesson, full=True)


def lesson_for_topic(db: Session, *, level: str, topic_id: str) -> dict[str, Any] | None:
    """The lesson that explains a topic at a level, if one exists.

    This is what the practice screen asks for: "is there something to read
    before I attempt this?". None is a normal answer, not an error — a topic can
    be practised without a lesson.
    """

    lesson = db.scalar(
        select(Lesson)
        .where(
            Lesson.active.is_(True),
            Lesson.level_code == normalise_level(level),
            Lesson.topic_id == topic_id,
        )
        .order_by(Lesson.difficulty)
    )
    return _serialise(lesson, full=True) if lesson else None


def coverage(db: Session, *, level: str) -> dict[str, Any]:
    """How much of a level's catalogue has a lesson behind it."""

    from app.models import Topic

    key = normalise_level(level)
    lesson_topic_ids = {
        row
        for row in db.scalars(
            select(Lesson.topic_id).where(
                Lesson.active.is_(True),
                Lesson.level_code == key,
                Lesson.topic_id.is_not(None),
            )
        ).all()
    }
    topics = [
        topic
        for topic in db.scalars(select(Topic).where(Topic.active.is_(True))).all()
        if key in (topic.levels or [])
    ]
    covered = [topic for topic in topics if topic.id in lesson_topic_ids]
    return {
        "level": key,
        "topics": len(topics),
        "with_lesson": len(covered),
        "coverage": round(len(covered) / len(topics), 3) if topics else 0.0,
        "missing": [topic.id for topic in topics if topic.id not in lesson_topic_ids][:50],
    }


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------


def _clean_blocks(raw: Any, *, slug: str) -> list[dict[str, Any]]:
    """Validate and normalise the section list.

    A block with an unknown kind is dropped rather than stored: the renderer
    would have nothing to draw with it, and silently keeping it means the lesson
    someday changes shape in a way nobody notices.
    """

    if not isinstance(raw, list):
        raise LessonError(f"{slug}: sections must be a list", code="invalid_lesson")

    blocks: list[dict[str, Any]] = []
    for index, block in enumerate(raw):
        if not isinstance(block, dict):
            raise LessonError(
                f"{slug}: section {index} is not an object", code="invalid_lesson"
            )
        kind = str(block.get("kind") or "").strip().lower()
        if kind not in SECTION_KINDS:
            raise LessonError(
                f"{slug}: section {index} has unknown kind '{kind}' "
                f"(expected one of {', '.join(SECTION_KINDS)})",
                code="invalid_lesson",
            )

        clean: dict[str, Any] = {"kind": kind}
        if block.get("title"):
            clean["title"] = str(block["title"])
        if block.get("text"):
            clean["text"] = str(block["text"])

        if kind in {"rule", "examples"}:
            items = block.get("items") or []
            if not isinstance(items, list) or not items:
                raise LessonError(
                    f"{slug}: section {index} ('{kind}') needs a non-empty items list",
                    code="invalid_lesson",
                )
            clean["items"] = [str(item) for item in items]

        if kind == "table":
            rows = block.get("rows") or []
            if not isinstance(rows, list) or not rows:
                raise LessonError(
                    f"{slug}: section {index} ('table') needs rows", code="invalid_lesson"
                )
            clean["headers"] = [str(value) for value in (block.get("headers") or [])]
            clean["rows"] = [
                [str(cell) for cell in row] for row in rows if isinstance(row, list)
            ]

        if kind == "steps":
            steps = block.get("steps") or []
            if not isinstance(steps, list) or not steps:
                raise LessonError(
                    f"{slug}: section {index} ('steps') needs a non-empty steps list",
                    code="invalid_lesson",
                )
            clean["steps"] = [str(step) for step in steps]

        blocks.append(clean)

    if not blocks:
        raise LessonError(f"{slug}: a lesson needs at least one section", code="invalid_lesson")
    return blocks


def import_lessons(db: Session, syllabus_dir: Path, *, report=None) -> dict[str, int]:
    """Read every ``lessons.json`` and upsert the rows.

    Layout mirrors the rest of the syllabus: ``levels/<CEFR>/lessons.json`` for
    English and ``norwegian/levels/<CEFR>/lessons.json`` for Norwegian.
    """

    from app.constants import LANGUAGE_LEVELS, LANGUAGES, level_key

    created = updated = 0
    for language in LANGUAGES:
        for cefr in LANGUAGE_LEVELS.get(language, ()):
            key = level_key(language, cefr)
            path = syllabus_dir / level_dir_name(key) / "lessons.json"
            if not path.exists():
                continue
            payload = json.loads(path.read_text(encoding="utf-8"))
            lessons = payload.get("lessons")
            if not isinstance(lessons, list):
                raise LessonError(f"{path}: 'lessons' must be a list", code="invalid_lesson")

            for raw in lessons:
                if not isinstance(raw, dict):
                    raise LessonError(f"{path}: lesson entry is not an object", code="invalid_lesson")
                slug = str(raw.get("slug") or "").strip().lower()
                title = str(raw.get("title") or "").strip()
                if not slug or not title:
                    raise LessonError(
                        f"{path}: every lesson needs a slug and a title",
                        code="invalid_lesson",
                    )

                existing = db.scalar(
                    select(Lesson).where(
                        Lesson.level_code == key, Lesson.slug == slug
                    )
                )
                if existing is None:
                    existing = Lesson(level_code=key, slug=slug)
                    db.add(existing)
                    created += 1
                else:
                    updated += 1

                existing.language = level_language(key)
                existing.title = title
                existing.summary = str(raw.get("summary") or "")
                existing.topic_id = (str(raw["topic_id"]) if raw.get("topic_id") else None)
                existing.task_type = str(raw.get("task_type") or "GENERAL").upper()
                existing.difficulty = int(raw.get("difficulty") or 2)
                existing.estimated_minutes = int(raw.get("estimated_minutes") or 5)
                existing.sections = _clean_blocks(raw.get("sections"), slug=slug)
                existing.source = str(raw.get("source") or "seed")
                existing.version = str(raw.get("version") or "1.0")
                existing.active = True

    db.commit()
    return {"created": created, "updated": updated}
