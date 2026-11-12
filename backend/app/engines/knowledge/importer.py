"""Import the JSON catalogue into SQLite.

The import is idempotent: existing topics are updated in place, topics that
disappear from the files are deactivated (never deleted) so that historical
attempts keep a valid reference.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.constants import LEVEL_META, LOCAL_USERNAME
from app.engines.knowledge.catalog_loader import CatalogError, load_catalog
from app.models import (
    ExamType,
    LearningObjective,
    Level,
    Topic,
    TopicRelation,
    User,
    WritingTask,
)


@dataclass
class ImportReport:
    topics_created: int = 0
    topics_updated: int = 0
    topics_deactivated: int = 0
    relations: int = 0
    exam_types: int = 0
    objectives: int = 0
    writing_tasks: int = 0
    warnings: list[dict[str, str]] = field(default_factory=list)
    errors: list[dict[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict[str, object]:
        return {
            "topics_created": self.topics_created,
            "topics_updated": self.topics_updated,
            "topics_deactivated": self.topics_deactivated,
            "relations": self.relations,
            "exam_types": self.exam_types,
            "objectives": self.objectives,
            "writing_tasks": self.writing_tasks,
            "warnings": self.warnings,
            "errors": self.errors,
        }


def seed_levels(db: Session) -> None:
    for code, meta in LEVEL_META.items():
        level = db.get(Level, code)
        if level is None:
            level = Level(code=code, name=str(meta["name"]), exam_name=str(meta["exam_name"]), sort_order=int(meta["sort_order"]))
            db.add(level)
        else:
            level.name = str(meta["name"])
            level.exam_name = str(meta["exam_name"])
            level.sort_order = int(meta["sort_order"])


def seed_local_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.username == LOCAL_USERNAME))
    if user is None:
        user = User(
            username=LOCAL_USERNAME,
            display_name="Local learner",
            avatar_color="#0f5f5a",
            preferred_level="B1",
        )
        db.add(user)
        db.flush()
    return user


def import_catalog(db: Session, syllabus_dir: Path) -> ImportReport:
    catalog = load_catalog(syllabus_dir)
    report = ImportReport(warnings=[issue.as_dict() for issue in catalog.warnings])
    report.errors = [issue.as_dict() for issue in catalog.errors]
    if catalog.errors:
        details = "; ".join(f"{issue.code}: {issue.message}" for issue in catalog.errors[:5])
        raise CatalogError(f"Catalogue has {len(catalog.errors)} error(s): {details}")

    seed_levels(db)
    db.flush()

    existing = {topic.id: topic for topic in db.scalars(select(Topic)).all()}
    incoming: set[str] = set()

    for concept in catalog.concepts.values():
        topic = existing.get(concept["id"])
        if topic is None:
            topic = Topic(id=concept["id"])
            db.add(topic)
            report.topics_created += 1
        else:
            report.topics_updated += 1
        topic.name = concept["name"]
        topic.description = concept["description"]
        topic.category = concept["category"]
        topic.difficulty = concept["difficulty"]
        topic.level_requirements = concept["level_requirements"]
        topic.levels = concept["levels"]
        topic.subtopics = concept["subtopics"]
        topic.exercise_types = concept["exercise_types"]
        topic.prerequisites = concept["prerequisites"]
        topic.tags = concept["tags"]
        topic.examples = concept["examples"]
        topic.version = concept["version"]
        topic.source = concept["source"]
        topic.active = True
        incoming.add(concept["id"])

    for topic_id, topic in existing.items():
        if topic_id not in incoming and topic.active:
            topic.active = False
            report.topics_deactivated += 1

    db.flush()

    # Rebuild relations from the JSON source of truth.
    db.execute(delete(TopicRelation))
    for concept in catalog.concepts.values():
        for prerequisite in concept["prerequisites"]:
            db.add(
                TopicRelation(
                    topic_id=concept["id"],
                    related_topic_id=prerequisite,
                    relation_type="prerequisite",
                )
            )
            report.relations += 1

    for level, payload in catalog.exam_structures.items():
        exam_id = str(payload["exam_type_id"])
        exam = db.get(ExamType, exam_id)
        if exam is None:
            exam = ExamType(id=exam_id, level_code=level, name=str(payload.get("name", exam_id)), version=str(payload.get("version", "1.0")))
            db.add(exam)
        else:
            exam.level_code = level
            exam.name = str(payload.get("name", exam.name))
            exam.version = str(payload.get("version", exam.version))
        exam.structure = payload
        report.exam_types += 1

    report.objectives = _import_objectives(db, catalog)
    report.writing_tasks = _import_writing_tasks(db, catalog)

    seed_local_user(db)
    db.commit()
    return report


def _import_objectives(db: Session, catalog) -> int:
    """Upsert objectives and deactivate the ones removed from the files."""

    existing = {obj.id: obj for obj in db.scalars(select(LearningObjective)).all()}
    incoming: set[str] = set()

    for level, payload in catalog.objectives.items():
        version = str(payload.get("version", "1.0"))
        for raw in payload.get("objectives", []):
            objective_id = str(raw["id"])
            objective = existing.get(objective_id)
            if objective is None:
                objective = LearningObjective(id=objective_id)
                db.add(objective)
            objective.level_code = level
            objective.statement = str(raw.get("statement", ""))
            objective.skill = str(raw.get("skill", "USE_OF_ENGLISH"))
            objective.topic_ids = [str(topic_id) for topic_id in raw.get("topics", [])]
            objective.success_criteria = str(raw.get("success_criteria", ""))
            objective.version = version
            objective.active = True
            incoming.add(objective_id)

    for objective_id, objective in existing.items():
        if objective_id not in incoming and objective.active:
            objective.active = False

    return len(incoming)


def _import_writing_tasks(db: Session, catalog) -> int:
    """Upsert writing tasks and deactivate the ones removed from the files."""

    existing = {task.id: task for task in db.scalars(select(WritingTask)).all()}
    incoming: set[str] = set()

    for level, tasks in catalog.writing_tasks.items():
        for raw in tasks:
            task_id = raw["id"]
            task = existing.get(task_id)
            if task is None:
                task = WritingTask(id=task_id)
                db.add(task)
            task.level_code = level
            task.part = int(raw.get("part", 1))
            task.task_type = str(raw["task_type"])
            task.title = str(raw.get("title", task_id))
            task.instructions = str(raw.get("instructions", ""))
            task.min_words = int(raw.get("min_words", 0))
            task.max_words = int(raw.get("max_words", 0))
            task.recommended_minutes = int(raw.get("recommended_minutes", 20))
            task.criteria = list(raw.get("criteria", []))
            task.topic_ids = list(raw.get("topic_ids", []))
            task.content_checks = list(raw.get("content_checks", []))
            task.version = str(raw.get("version", "1.0"))
            task.active = True
            incoming.add(task_id)

    for task_id, task in existing.items():
        if task_id not in incoming and task.active:
            task.active = False

    return len(incoming)