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
    AnswerKey,
    ExamType,
    Exercise,
    ExerciseItem,
    LearningObjective,
    Lesson,
    Level,
    SpeakingTask,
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
    listening_tasks: int = 0
    speaking_tasks: int = 0
    lessons: int = 0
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
            "listening_tasks": self.listening_tasks,
            "speaking_tasks": self.speaking_tasks,
            "lessons": self.lessons,
            "warnings": self.warnings,
            "errors": self.errors,
        }


def seed_levels(db: Session) -> None:
    for code, meta in LEVEL_META.items():
        level = db.get(Level, code)
        if level is None:
            level = Level(code=code)
            db.add(level)
        level.language = str(meta["language"])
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
    report.listening_tasks = _import_listening_tasks(db, catalog, report)
    report.speaking_tasks = _import_speaking_tasks(db, catalog)
    # Lessons are imported last: each one may reference a topic, and the topics
    # must already be in the database for that reference to be checkable.
    report.lessons = _import_lessons(db, syllabus_dir, report)

    seed_local_user(db)
    db.commit()
    return report


def _import_lessons(db: Session, syllabus_dir: Path, report: ImportReport) -> int:
    """Import lessons and report any that point at a topic that does not exist.

    A dangling topic reference is a warning, not an error: the lesson is still
    readable, but it will never be offered from a topic screen, so the author
    needs to know.
    """

    from app.services.lessons import LessonError, import_lessons

    try:
        result = import_lessons(db, syllabus_dir)
    except LessonError as exc:
        report.warnings.append({"code": "invalid_lesson", "message": str(exc)})
        return 0

    known_topics = {
        topic_id for (topic_id,) in db.execute(select(Topic.id)).all()
    }
    for lesson in db.scalars(select(Lesson)).all():
        if lesson.topic_id and lesson.topic_id not in known_topics:
            report.warnings.append(
                {
                    "code": "missing_lesson_topic",
                    "message": f"{lesson.level_code}/{lesson.slug}: topic "
                    f"'{lesson.topic_id}' is not in the catalogue",
                }
            )
    return int(result["created"] + result["updated"])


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


def _import_speaking_tasks(db: Session, catalog) -> int:
    """Upsert speaking tasks and deactivate the ones removed from the files."""

    existing = {task.id: task for task in db.scalars(select(SpeakingTask)).all()}
    incoming: set[str] = set()

    for level, tasks in catalog.speaking_tasks.items():
        for raw in tasks:
            task_id = raw["id"]
            task = existing.get(task_id)
            if task is None:
                task = SpeakingTask(id=task_id)
                db.add(task)
            task.level_code = level
            task.part = int(raw.get("part", 1))
            task.task_type = str(raw["task_type"])
            task.title = str(raw.get("title", task_id))
            task.instructions = str(raw.get("instructions", ""))
            task.prompts = list(raw.get("prompts", []))
            task.preparation_seconds = int(raw.get("preparation_seconds", 30))
            task.speaking_seconds = int(raw.get("speaking_seconds", 60))
            task.min_words = int(raw.get("min_words", 0))
            task.criteria = list(raw.get("criteria", []))
            task.topic_ids = list(raw.get("topics", []))
            task.version = str(raw.get("version", "1.0"))
            task.active = True
            incoming.add(task_id)

    for task_id, task in existing.items():
        if task_id not in incoming and task.active:
            task.active = False

    return len(incoming)


def _import_listening_tasks(db: Session, catalog, report: ImportReport) -> int:
    """Import listening tasks as curated exercises with skill=LISTENING.

    The id is stable and prefixed so a curated listening exercise can never
    collide with a generated one. Items and answer keys are rebuilt on each
    import, which keeps the deterministic corrector as the only source of truth.

    Recorded audio is optional: a task that declares a file which is not on disk
    is imported as synthesised audio and reported as a warning, so the UI never
    offers a player with nothing behind it.
    """

    from app.engines.knowledge.audio_files import resolve_audio_file

    incoming: set[str] = set()
    for level, tasks in catalog.listening_tasks.items():
        exam = db.scalar(select(ExamType).where(ExamType.level_code == level))
        for raw in tasks:
            exercise_id = f"curated-{raw['id']}".lower()
            declared_ref = raw.get("audio_ref")
            audio_path = resolve_audio_file(declared_ref) if declared_ref else None
            if declared_ref and audio_path is None:
                report.warnings.append(
                    {
                        "severity": "warning",
                        "code": "audio_missing",
                        "message": (
                            f"{exercise_id}: audio file '{declared_ref}' was not found; "
                            "the task uses synthesised audio instead."
                        ),
                    }
                )
            exercise = db.get(Exercise, exercise_id)
            if exercise is None:
                # level_code is NOT NULL, so build the row completely before
                # the first flush.
                exercise = Exercise(id=exercise_id, level_code=level, title=str(raw.get("title", raw["id"])))
                db.add(exercise)
            exercise.level_code = level
            exercise.skill = "LISTENING"
            exercise.exam_type_id = exam.id if exam else None
            exercise.part = int(raw.get("part", 1))
            exercise.exercise_type = str(raw["exercise_type"])
            exercise.title = str(raw.get("title", raw["id"]))
            exercise.instructions = str(raw.get("instructions", ""))
            exercise.context = None
            exercise.difficulty = int(raw.get("difficulty", 2))
            exercise.topic_ids = list(raw.get("topics", []))
            exercise.objective_ids = []
            exercise.transcript = str(raw["transcript"])
            exercise.audio_ref = str(declared_ref) if audio_path is not None else None
            exercise.audio_mode = "RECORDED" if audio_path is not None else "SYNTHESISED"
            exercise.voice_hint = raw.get("voice_hint")
            exercise.play_limit = int(raw.get("play_limit", 2))
            exercise.status = "VALIDATED"
            exercise.source = "CURATED"
            exercise.provider = "curated-listening"
            exercise.model = "authored-v1"
            exercise.generation_meta = {"authored": True}
            exercise.validation = {"valid": True, "validator_version": "v1"}

            for item in list(exercise.items):
                db.delete(item)
            db.flush()

            for position, raw_item in enumerate(raw.get("items", []), start=1):
                options = [str(option) for option in raw_item.get("options", [])]
                answers = raw_item.get("answers") or [raw_item.get("answer", "")]
                item = ExerciseItem(
                    id=f"{exercise_id}-{position}",
                    exercise_id=exercise.id,
                    position=position,
                    item_type=str(raw["exercise_type"]),
                    prompt=str(raw_item.get("prompt", "")),
                    options=options,
                    max_score=1.0,
                    metadata_json={},
                )
                item.answer_key = AnswerKey(
                    accepted_answers=[str(answer) for answer in answers if str(answer).strip()],
                    explanation=str(raw_item.get("explanation", "")),
                    rule="NORMALIZED",
                    score=1.0,
                    criteria_version="v1",
                )
                db.add(item)

            incoming.add(exercise_id)

    return len(incoming)