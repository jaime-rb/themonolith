"""Load and validate the JSON syllabus catalogue.

The catalogue is the source of truth for academic content. SQLite holds a
normalised copy that can be rebuilt at any time with ``import_catalog``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.constants import (
    CATEGORIES,
    EXERCISE_TYPES,
    LEVEL_CODES,
    language_has_exercise_type,
    level_cefr,
    level_dir_name,
    level_language,
)
from app.engines.exam.listening_parts import FALLBACK_PARTS

TOPIC_ID_PATTERN = re.compile(r"^[A-Z][A-Z0-9_]{2,79}$")
LEVEL_RANK = {code: index for index, code in enumerate(LEVEL_CODES)}

REQUIRED_CONCEPT_FIELDS = ("id", "name", "description", "category")


class CatalogError(Exception):
    """Raised when the catalogue cannot be loaded or contains blocking errors."""


@dataclass
class CatalogIssue:
    severity: str  # "error" | "warning"
    code: str
    message: str
    source: str = ""

    def as_dict(self) -> dict[str, str]:
        return {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
            "source": self.source,
        }


@dataclass
class Catalog:
    concepts: dict[str, dict[str, Any]] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    exam_structures: dict[str, dict[str, Any]] = field(default_factory=dict)
    objectives: dict[str, dict[str, Any]] = field(default_factory=dict)
    writing_tasks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    listening_tasks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    speaking_tasks: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    issues: list[CatalogIssue] = field(default_factory=list)

    @property
    def errors(self) -> list[CatalogIssue]:
        return [issue for issue in self.issues if issue.severity == "error"]

    @property
    def warnings(self) -> list[CatalogIssue]:
        return [issue for issue in self.issues if issue.severity == "warning"]

    def topics_for_level(self, level: str) -> list[dict[str, Any]]:
        return [concept for concept in self.concepts.values() if level in concept.get("levels", [])]


def _issue(catalog: Catalog, severity: str, code: str, message: str, source: Path | str = "") -> None:
    catalog.issues.append(CatalogIssue(severity, code, message, str(source)))


def _read_json(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise CatalogError(f"Invalid JSON in {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise CatalogError(f"Expected a JSON object in {path}")
    return raw


def _as_string_list(value: Any, default: list[str] | None = None) -> list[str]:
    if value is None:
        return list(default or [])
    if not isinstance(value, list):
        return list(default or [])
    return [str(item) for item in value if str(item).strip()]


def _normalise_levels(requirements: dict[str, Any]) -> dict[str, list[str]]:
    clean: dict[str, list[str]] = {}
    for level, focus in requirements.items():
        if level not in LEVEL_RANK:
            continue
        clean[level] = _as_string_list(focus)
    return dict(sorted(clean.items(), key=lambda item: LEVEL_RANK[item[0]]))


def _validate_topic(catalog: Catalog, raw: dict[str, Any], source: Path, level: str | None) -> bool:
    for field_name in REQUIRED_CONCEPT_FIELDS:
        if not str(raw.get(field_name, "")).strip():
            _issue(catalog, "error", "missing_field", f"Topic is missing '{field_name}'", source)
            return False

    topic_id = str(raw["id"])
    if not TOPIC_ID_PATTERN.match(topic_id):
        _issue(
            catalog,
            "error",
            "invalid_id",
            f"Topic id '{topic_id}' must be UPPER_SNAKE_CASE and stable",
            source,
        )
        return False

    category = str(raw["category"])
    if category not in CATEGORIES:
        _issue(catalog, "error", "invalid_category", f"Unknown category '{category}' for {topic_id}", source)
        return False

    difficulty = raw.get("difficulty", 2)
    if not isinstance(difficulty, int) or not 1 <= difficulty <= 5:
        _issue(catalog, "error", "invalid_difficulty", f"{topic_id}: difficulty must be 1-5", source)
        return False

    exercise_types = _as_string_list(raw.get("exercise_types"))
    if not exercise_types:
        exercise_types = ["MULTIPLE_CHOICE"]
        _issue(catalog, "warning", "default_exercise_types", f"{topic_id}: no exercise_types, defaulted", source)
    for exercise_type in exercise_types:
        if exercise_type not in EXERCISE_TYPES:
            _issue(
                catalog,
                "error",
                "invalid_exercise_type",
                f"{topic_id}: unknown exercise type '{exercise_type}'",
                source,
            )
            return False
        # A format Cambridge uses is not automatically valid for anotherexam.
        # Catching it here stops a Norwegian topic from promising a key word
        # transformation the Norskprøven never asks for.
        if level is not None and not language_has_exercise_type(
            level_language(level), exercise_type
        ):
            _issue(
                catalog,
                "error",
                "exercise_type_not_in_language",
                f"{topic_id}: '{exercise_type}' is not used by {level_language(level)}",
                source,
            )
            return False

    if level is not None and "level_requirements" in raw:
        for key in raw["level_requirements"]:
            if key != level:
                _issue(
                    catalog,
                    "warning",
                    "level_mismatch",
                    f"{topic_id}: level_requirements key '{key}' ignored in {level} file",
                    source,
                )
    return True


def _build_concept(raw: dict[str, Any], source: Path, level: str | None) -> dict[str, Any]:
    requirements = raw.get("level_requirements")
    if not requirements:
        focus = _as_string_list(raw.get("focus")) or _as_string_list(raw.get("subtopics"))
        requirements = {level: focus} if level else {}
    requirements = _normalise_levels(dict(requirements))
    concept = {
        "id": str(raw["id"]),
        "name": str(raw["name"]),
        "description": str(raw["description"]),
        "category": str(raw["category"]),
        "difficulty": int(raw.get("difficulty", 2)),
        "level_requirements": requirements,
        "levels": list(requirements.keys()),
        "subtopics": _as_string_list(raw.get("subtopics")),
        "exercise_types": _as_string_list(raw.get("exercise_types")) or ["MULTIPLE_CHOICE"],
        "prerequisites": _as_string_list(raw.get("prerequisites")),
        "tags": _as_string_list(raw.get("tags")),
        "examples": list(raw.get("examples") or []),
        "version": str(raw.get("version", "1.0")),
        "source": str(source),
    }
    return concept


def _merge_concept(catalog: Catalog, concept: dict[str, Any], source: Path) -> None:
    topic_id = concept["id"]
    if topic_id in catalog.concepts:
        _issue(
            catalog,
            "error",
            "duplicate_id",
            f"Duplicate topic id '{topic_id}' (also defined in {catalog.sources.get(topic_id)})",
            source,
        )
        return
    catalog.concepts[topic_id] = concept
    catalog.sources[topic_id] = str(source)


def _load_shared(catalog: Catalog, shared_dir: Path) -> None:
    if not shared_dir.exists():
        return
    for path in sorted(shared_dir.glob("*.json")):
        payload = _read_json(path)
        concepts = payload.get("concepts")
        if not isinstance(concepts, list):
            _issue(catalog, "error", "invalid_shared_file", f"{path} must contain a 'concepts' list", path)
            continue
        for raw in concepts:
            if not isinstance(raw, dict) or not _validate_topic(catalog, raw, path, None):
                continue
            concept = _build_concept(raw, path, None)
            if not concept["level_requirements"]:
                _issue(
                    catalog,
                    "error",
                    "missing_levels",
                    f"{concept['id']}: shared concepts need level_requirements",
                    path,
                )
                continue
            _merge_concept(catalog, concept, path)


def _load_level_topics(catalog: Catalog, level_dir: Path, level: str) -> None:
    for path in sorted(level_dir.glob("*.json")):
        # Every other *.json in the level folder is a topic file; the named ones
        # are loaded by their own reader. lessons.json belongs to the lesson
        # importer, so it must be skipped here rather than reported as a level
        # file with no topics.
        if path.name in {
            "exam_structure.json",
            "learning_objectives.json",
            "writing_tasks.json",
            "listening_tasks.json",
            "speaking_tasks.json",
            "lessons.json",
        }:
            continue
        payload = _read_json(path)
        topics = payload.get("topics")
        if not isinstance(topics, list):
            _issue(catalog, "error", "invalid_level_file", f"{path} must contain a 'topics' list", path)
            continue
        declared_level = payload.get("level")
        if not _level_matches(declared_level, level):
            _issue(
                catalog,
                "error",
                "level_mismatch",
                f"{path}: declared level '{declared_level}' does not match folder '{level}'",
                path,
            )
            continue
        for raw in topics:
            if not isinstance(raw, dict) or not _validate_topic(catalog, raw, path, level):
                continue
            topic_id = str(raw["id"])
            if topic_id in catalog.concepts:
                # Level file overlays the focus for that level on a shared concept.
                focus = _as_string_list(raw.get("focus")) or _as_string_list(raw.get("subtopics"))
                if focus:
                    concept = catalog.concepts[topic_id]
                    concept["level_requirements"][level] = focus
                    concept["level_requirements"] = _normalise_levels(concept["level_requirements"])
                    concept["levels"] = list(concept["level_requirements"].keys())
                    _issue(
                        catalog,
                        "warning",
                        "shared_overlay",
                        f"{topic_id}: level {level} focus applied to shared concept",
                        path,
                    )
                else:
                    _issue(
                        catalog,
                        "error",
                        "duplicate_id",
                        f"{topic_id}: already defined in {catalog.sources.get(topic_id)}",
                        path,
                    )
                continue
            concept = _build_concept(raw, path, level)
            _merge_concept(catalog, concept, path)


def _resolve_relations(catalog: Catalog) -> None:
    for concept in catalog.concepts.values():
        resolved: list[str] = []
        for prerequisite in concept["prerequisites"]:
            if prerequisite in catalog.concepts:
                resolved.append(prerequisite)
            else:
                _issue(
                    catalog,
                    "warning",
                    "missing_prerequisite",
                    f"{concept['id']}: prerequisite '{prerequisite}' not found; relation skipped",
                    concept["source"],
                )
        concept["prerequisites"] = resolved


def _level_matches(declared: Any, key: str) -> bool:
    """Whether a level file's ``level`` field names the level being loaded.

    English files say ``"B1"`` and their level key is ``"B1"``. A Norwegian file
    in ``norwegian/levels/A1`` naturally says ``"A1"`` while its key is
    ``"NO:A1"``, so both spellings are accepted.
    """

    value = str(declared or "").strip().upper()
    if not value:
        return False
    return value in {key.upper(), level_cefr(key)}


def _load_exam_structure(catalog: Catalog, path: Path, level: str) -> None:
    payload = _read_json(path)
    if not _level_matches(payload.get("level"), level):
        _issue(catalog, "error", "level_mismatch", f"{path}: level does not match folder", path)
        return
    if not payload.get("exam_type_id"):
        _issue(catalog, "error", "missing_exam_id", f"{path}: exam_type_id is required", path)
        return
    sections = payload.get("sections")
    if not isinstance(sections, list) or not sections:
        _issue(catalog, "warning", "empty_exam", f"{path}: no sections; exam not imported", path)
        return
    part_count = sum(len(section.get("parts", [])) for section in sections)
    if part_count == 0:
        _issue(catalog, "warning", "empty_exam", f"{path}: no parts; exam not imported", path)
        return
    catalog.exam_structures[level] = payload


def _load_objectives(catalog: Catalog, path: Path, level: str) -> None:
    payload = _read_json(path)
    if not _level_matches(payload.get("level"), level):
        _issue(catalog, "error", "level_mismatch", f"{path}: level does not match folder", path)
        return
    objectives = payload.get("objectives")
    if not isinstance(objectives, list):
        _issue(catalog, "error", "invalid_objectives", f"{path}: objectives must be a list", path)
        return
    seen: set[str] = set()
    for objective in objectives:
        if not isinstance(objective, dict) or not objective.get("id") or not objective.get("statement"):
            _issue(catalog, "warning", "invalid_objective", f"{path}: objective skipped", path)
            continue
        objective_id = str(objective["id"])
        if objective_id in seen:
            _issue(catalog, "warning", "duplicate_objective", f"{path}: duplicate {objective_id}", path)
            continue
        seen.add(objective_id)
        for topic_id in _as_string_list(objective.get("topics")):
            if topic_id not in catalog.concepts:
                _issue(
                    catalog,
                    "warning",
                    "missing_objective_topic",
                    f"{objective_id}: topic '{topic_id}' not in catalogue",
                    path,
                )
    catalog.objectives[level] = payload


WRITING_TASK_TYPES = (    "EMAIL",
    "STORY",
    "ARTICLE",
    "ESSAY",
    "LETTER",
    "PROPOSAL",
    "REPORT",
    "REVIEW",
)


def _load_writing_tasks(catalog: Catalog, path: Path, level: str) -> None:
    payload = _read_json(path)
    if not _level_matches(payload.get("level"), level):
        _issue(catalog, "error", "level_mismatch", f"{path}: level does not match folder", path)
        return
    tasks = payload.get("tasks")
    if not isinstance(tasks, list):
        _issue(catalog, "error", "invalid_writing_tasks", f"{path}: tasks must be a list", path)
        return

    accepted: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in tasks:
        if not isinstance(raw, dict):
            _issue(catalog, "error", "invalid_writing_task", f"{path}: task skipped", path)
            continue
        task_id = str(raw.get("id", ""))
        if not task_id or task_id in seen:
            _issue(
                catalog,
                "error",
                "invalid_writing_task_id",
                f"{path}: missing or duplicate task id '{task_id}'",
                path,
            )
            continue
        if not str(raw.get("instructions", "")).strip():
            _issue(catalog, "error", "missing_instructions", f"{task_id}: instructions required", path)
            continue
        task_type = str(raw.get("task_type", "")).upper()
        if task_type not in WRITING_TASK_TYPES:
            _issue(
                catalog,
                "error",
                "invalid_task_type",
                f"{task_id}: unknown task type '{task_type}'",
                path,
            )
            continue
        min_words = raw.get("min_words", 0)
        max_words = raw.get("max_words", 0)
        if not isinstance(min_words, int) or not isinstance(max_words, int) or min_words <= 0:
            _issue(catalog, "error", "invalid_word_limit", f"{task_id}: invalid word limit", path)
            continue
        if max_words < min_words:
            _issue(catalog, "error", "invalid_word_limit", f"{task_id}: max < min", path)
            continue
        for topic_id in _as_string_list(raw.get("topics")):
            if topic_id not in catalog.concepts:
                _issue(
                    catalog,
                    "warning",
                    "missing_writing_topic",
                    f"{task_id}: topic '{topic_id}' not in catalogue",
                    path,
                )
        checks = raw.get("content_checks") or []
        if not isinstance(checks, list):
            checks = []
        clean_checks = []
        for check in checks:
            if not isinstance(check, dict) or not check.get("id"):
                continue
            clean_checks.append(
                {
                    "id": str(check["id"]),
                    "description": str(check.get("description", "")),
                    "any_of": _as_string_list(check.get("any_of")),
                }
            )
        seen.add(task_id)
        accepted.append(
            {
                "id": task_id,
                "level_code": level,
                "part": int(raw.get("part", 1)),
                "task_type": task_type,
                "title": str(raw.get("title", task_id)),
                "instructions": str(raw.get("instructions", "")),
                "min_words": int(min_words),
                "max_words": int(max_words),
                "recommended_minutes": int(raw.get("recommended_minutes", 20)),
                "criteria": _as_string_list(raw.get("criteria")),
                "topic_ids": _as_string_list(raw.get("topics")),
                "content_checks": clean_checks,
                "version": str(payload.get("version", "1.0")),
            }
        )
    catalog.writing_tasks[level] = accepted


def _load_listening_tasks(catalog: Catalog, path: Path, level: str) -> None:
    """Validate listening tasks and normalise them into exercise payloads.

    A listening task *is* an exercise: it reuses items, answer keys and the
    deterministic corrector. The transcript is stored with the exercise and is
    never returned before the attempt is submitted.
    """

    from app.engines.exercise.validator import validate_exercise

    payload = _read_json(path)
    if not _level_matches(payload.get("level"), level):
        _issue(catalog, "error", "level_mismatch", f"{path}: level does not match folder", path)
        return
    tasks = payload.get("tasks")
    if not isinstance(tasks, list):
        _issue(catalog, "error", "invalid_listening_tasks", f"{path}: tasks must be a list", path)
        return

    accepted: list[dict[str, Any]] = []
    seen: set[str] = set()
    known_topics = set(catalog.concepts)

    for raw in tasks:
        if not isinstance(raw, dict):
            _issue(catalog, "warning", "invalid_listening_task", f"{path}: task skipped", path)
            continue
        task_id = str(raw.get("id", ""))
        if not task_id or task_id in seen:
            _issue(
                catalog,
                "error",
                "invalid_listening_task_id",
                f"{path}: missing or duplicate task id '{task_id}'",
                path,
            )
            continue
        transcript = str(raw.get("transcript", "")).strip()
        if not transcript:
            _issue(
                catalog,
                "error",
                "missing_transcript",
                f"{task_id}: a listening task needs a transcript",
                path,
            )
            continue

        exercise_payload = {
            "title": raw.get("title", task_id),
            "level": level,
            "skill": "LISTENING",
            "exercise_type": raw.get("exercise_type", "MULTIPLE_CHOICE"),
            "part": raw.get("part"),
            "difficulty": raw.get("difficulty", 2),
            "instructions": raw.get("instructions", ""),
            "context": raw.get("context"),
            "topics": raw.get("topics", []),
            "items": raw.get("items", []),
        }
        result = validate_exercise(
            exercise_payload,
            expected_level=level,
            known_topic_ids=known_topics,
        )
        for problem in result.errors:
            _issue(
                catalog,
                "error",
                problem.code,
                f"{task_id}: {problem.message}",
                path,
            )
        if not result.valid:
            continue

        audio = raw.get("audio") or {}
        expected = FALLBACK_PARTS.get(level, ())
        spec = next(
            (candidate for candidate in expected if candidate.part == int(raw.get("part", 0))),
            None,
        )
        exercise_type = str(raw.get("exercise_type", "MULTIPLE_CHOICE")).upper()
        if spec is None:
            _issue(
                catalog,
                "error",
                "unknown_listening_part",
                (
                    f"{task_id}: part {raw.get('part')} does not exist in the {level} "
                    f"listening paper (available: {', '.join(str(item.part) for item in expected)})"
                ),
                path,
            )
            continue
        if exercise_type not in spec.exercise_types:
            _issue(
                catalog,
                "error",
                "type_part_mismatch",
                (
                    f"{task_id}: part {spec.part} of {level} ({spec.name}) uses "
                    f"{', '.join(spec.exercise_types)}, not {exercise_type}"
                ),
                path,
            )
            continue
        if len(raw.get("items") or []) != spec.item_count:
            _issue(
                catalog,
                "warning",
                "item_count_mismatch",
                (
                    f"{task_id}: part {spec.part} of {level} has {spec.item_count} items in "
                    f"the exam; this task has {len(raw.get('items') or [])}. Accepted as a "
                    "shortened sample."
                ),
                path,
            )
        accepted.append(
            {
                "id": task_id,
                "level_code": level,
                "part": int(raw.get("part", 1)),
                "title": str(raw.get("title", task_id)),
                "instructions": str(raw.get("instructions", "")),
                "exercise_type": exercise_type,
                "difficulty": int(raw.get("difficulty", 2)),
                "topics": _as_string_list(raw.get("topics")),
                "transcript": transcript,
                "audio_ref": audio.get("ref"),
                "audio_mode": str(audio.get("mode", "SYNTHESISED")).upper(),
                "voice_hint": audio.get("voice_hint"),
                "play_limit": int(raw.get("play_limit", 2)),
                "items": list(raw.get("items", [])),
                "version": str(payload.get("version", "1.0")),
            }
        )
        seen.add(task_id)

    catalog.listening_tasks[level] = accepted


SPEAKING_TASK_TYPES = (
    "INTERVIEW",
    "LONG_TURN",
    "COLLABORATIVE",
    "DISCUSSION",
)


def _load_speaking_tasks(catalog: Catalog, path: Path, level: str) -> None:
    payload = _read_json(path)
    if not _level_matches(payload.get("level"), level):
        _issue(catalog, "error", "level_mismatch", f"{path}: level does not match folder", path)
        return
    tasks = payload.get("tasks")
    if not isinstance(tasks, list):
        _issue(catalog, "error", "invalid_speaking_tasks", f"{path}: tasks must be a list", path)
        return

    accepted: list[dict[str, Any]] = []
    seen: set[str] = set()
    for raw in tasks:
        if not isinstance(raw, dict):
            _issue(catalog, "warning", "invalid_speaking_task", f"{path}: task skipped", path)
            continue
        task_id = str(raw.get("id", ""))
        if not task_id or task_id in seen:
            _issue(
                catalog,
                "error",
                "invalid_speaking_task_id",
                f"{path}: missing or duplicate task id '{task_id}'",
                path,
            )
            continue
        task_type = str(raw.get("task_type", "")).upper()
        if task_type not in SPEAKING_TASK_TYPES:
            _issue(
                catalog,
                "error",
                "invalid_speaking_type",
                f"{task_id}: unknown task type '{task_type}'",
                path,
            )
            continue
        prompts = _as_string_list(raw.get("prompts"))
        if not prompts:
            _issue(catalog, "error", "missing_prompts", f"{task_id}: prompts required", path)
            continue
        preparation = int(raw.get("preparation_seconds", 0))
        speaking = int(raw.get("speaking_seconds", 0))
        if preparation < 0 or speaking <= 0:
            _issue(catalog, "error", "invalid_timing", f"{task_id}: invalid timings", path)
            continue
        if not str(raw.get("instructions", "")).strip():
            _issue(catalog, "error", "missing_instructions", f"{task_id}: instructions required", path)
            continue
        for topic_id in _as_string_list(raw.get("topics")):
            if topic_id not in catalog.concepts:
                _issue(
                    catalog,
                    "warning",
                    "missing_speaking_topic",
                    f"{task_id}: topic '{topic_id}' not in catalogue",
                    path,
                )
        seen.add(task_id)
        accepted.append(
            {
                "id": task_id,
                "level_code": level,
                "part": int(raw.get("part", 1)),
                "task_type": task_type,
                "title": str(raw.get("title", task_id)),
                "instructions": str(raw.get("instructions", "")),
                "prompts": prompts,
                "preparation_seconds": preparation,
                "speaking_seconds": speaking,
                "min_words": int(raw.get("min_words", 0)),
                "criteria": _as_string_list(raw.get("criteria")),
                "topics": _as_string_list(raw.get("topics")),
                "version": str(payload.get("version", "1.0")),
            }
        )

    catalog.speaking_tasks[level] = accepted


def load_catalog(syllabus_dir: Path) -> Catalog:
    """Parse every shared and level JSON file into a validated catalogue."""

    if not syllabus_dir.exists():
        raise CatalogError(f"Syllabus directory not found: {syllabus_dir}")

    catalog = Catalog()
    _load_shared(catalog, syllabus_dir / "shared")

    for level in LEVEL_CODES:
        level_dir = syllabus_dir / level_dir_name(level)
        if not level_dir.exists():
            continue
        _load_level_topics(catalog, level_dir, level)
        exam_path = level_dir / "exam_structure.json"
        if exam_path.exists():
            _load_exam_structure(catalog, exam_path, level)
        objectives_path = level_dir / "learning_objectives.json"
        if objectives_path.exists():
            _load_objectives(catalog, objectives_path, level)

    # Writing tasks are loaded after all level topics, because a task may
    # reference a topic defined at another level (for example a B2 task citing
    # a C1 register topic).
    for level in LEVEL_CODES:
        writing_path = syllabus_dir / level_dir_name(level) / "writing_tasks.json"
        if writing_path.exists():
            _load_writing_tasks(catalog, writing_path, level)

    for level in LEVEL_CODES:
        level_dir = syllabus_dir / level_dir_name(level)
        if not level_dir.exists():
            continue
        listening_path = level_dir / "listening_tasks.json"
        if listening_path.exists():
            _load_listening_tasks(catalog, listening_path, level)
        speaking_path = level_dir / "speaking_tasks.json"
        if speaking_path.exists():
            _load_speaking_tasks(catalog, speaking_path, level)

    _resolve_relations(catalog)
    return catalog
