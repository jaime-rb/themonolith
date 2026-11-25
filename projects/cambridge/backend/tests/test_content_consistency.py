"""Consistency between the curated bank and the catalogue.

The planner and the practice screen both rely on the catalogue listing every
format a topic can actually be practised in. When the bank and the catalogue
drift apart, a step is planned for a format that cannot be generated, which the
learner experiences as a broken session.
"""

from __future__ import annotations

from app.config import get_settings
from app.engines.exercise.llm.stub import load_bank
from app.engines.knowledge.catalog_loader import load_catalog


def test_every_bank_topic_declares_its_exercise_type():
    settings = get_settings()
    catalog = load_catalog(settings.syllabus_dir)
    problems: list[str] = []

    for exercise in load_bank(settings.examples_dir):
        exercise_type = str(exercise.get("exercise_type"))
        level = str(exercise.get("level"))
        for topic_id in exercise.get("topics", []):
            topic = catalog.concepts.get(topic_id)
            if topic is None:
                problems.append(f"{exercise['id']}: unknown topic {topic_id}")
                continue
            if level not in topic["levels"]:
                problems.append(
                    f"{exercise['id']}: topic {topic_id} is not available at {level}"
                )
            if exercise_type not in topic["exercise_types"]:
                problems.append(
                    f"{exercise['id']}: {topic_id} does not declare {exercise_type} "
                    f"(declared: {', '.join(topic['exercise_types'])})"
                )

    assert not problems, "\n".join(problems)


def test_every_bank_exercise_references_an_existing_level():
    settings = get_settings()
    catalog = load_catalog(settings.syllabus_dir)
    levels = {concept_level for concept in catalog.concepts.values() for concept_level in concept["levels"]}
    for exercise in load_bank(settings.examples_dir):
        assert exercise.get("level") in levels, exercise.get("id")
