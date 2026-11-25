"""Offline provider that serves a curated, human-written exercise bank.

This keeps the full generation -> validation -> practice -> correction loop
working without API keys. It also acts as a quality baseline: every exercise
returned here has been reviewed manually.
"""

from __future__ import annotations

import copy
import json
import random
from pathlib import Path
from typing import Any

from app.engines.exercise.llm.base import (
    ExerciseGenerationUnavailable,
    GeneratedExercise,
    GenerationRequest,
)


def load_bank(examples_dir: Path) -> list[dict[str, Any]]:
    bank_dir = examples_dir / "exercises"
    if not bank_dir.exists():
        return []
    exercises: list[dict[str, Any]] = []
    for path in sorted(bank_dir.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict) and isinstance(payload.get("items"), list):
            payload["_bank_file"] = path.name
            exercises.append(payload)
    return exercises


def bank_coverage(examples_dir: Path, level: str | None = None) -> dict[str, dict[str, int]]:
    """Return {topic_id: {exercise_type: count}} for the curated bank."""

    coverage: dict[str, dict[str, int]] = {}
    for exercise in load_bank(examples_dir):
        if level and exercise.get("level") != level:
            continue
        exercise_type = str(exercise.get("exercise_type", "UNKNOWN"))
        for topic_id in exercise.get("topics", []):
            topic_counts = coverage.setdefault(str(topic_id), {})
            topic_counts[exercise_type] = topic_counts.get(exercise_type, 0) + 1
    return coverage


def bank_index(examples_dir: Path, level: str) -> dict[str, list[dict[str, str]]]:
    """Return {topic_id: [{id, exercise_type}]} so sessions can avoid repeats."""

    index: dict[str, list[dict[str, str]]] = {}
    for exercise in load_bank(examples_dir):
        if exercise.get("level") != level:
            continue
        entry = {
            "id": str(exercise.get("id", "")),
            "exercise_type": str(exercise.get("exercise_type", "MULTIPLE_CHOICE")),
        }
        for topic_id in exercise.get("topics", []):
            index.setdefault(str(topic_id), []).append(entry)
    return index


def _shuffle_options(exercise: dict[str, Any], rng: random.Random) -> None:
    for item in exercise.get("items", []):
        options = item.get("options")
        if isinstance(options, list) and len(options) > 1:
            shuffled = list(options)
            rng.shuffle(shuffled)
            item["options"] = shuffled


class StubLLMProvider:
    name = "stub"

    def __init__(self, examples_dir: Path, model: str = "curated-stub-v1") -> None:
        self.examples_dir = examples_dir
        self.model = model

    def _candidates(self, request: GenerationRequest) -> list[dict[str, Any]]:
        bank = load_bank(self.examples_dir)
        return [
            exercise
            for exercise in bank
            if exercise.get("level") == request.level
            and exercise.get("exercise_type") == request.exercise_type
        ]

    def generate_exercise(self, request: GenerationRequest) -> GeneratedExercise:
        candidates = self._candidates(request)
        if not candidates:
            raise ExerciseGenerationUnavailable(
                f"The curated bank has no {request.exercise_type} exercise for {request.level}.",
                details={"available_topics": list(bank_coverage(self.examples_dir, request.level))},
            )

        matching = candidates
        if request.topic_id:
            matching = [item for item in candidates if request.topic_id in item.get("topics", [])]
            if not matching:
                raise ExerciseGenerationUnavailable(
                    f"The curated bank has no exercise for topic {request.topic_id} at {request.level}.",
                    details={
                        "available_topics": list(bank_coverage(self.examples_dir, request.level)),
                        "exercise_type": request.exercise_type,
                    },
                )

        if request.difficulty:
            matching = sorted(
                matching,
                key=lambda item: abs(int(item.get("difficulty", 2)) - int(request.difficulty)),
            )

        # Pick among the closest matches to add variety without changing quality.
        closest = matching[:3]
        chosen = copy.deepcopy(random.choice(closest))
        bank_id = chosen.pop("_bank_file", None)
        _shuffle_options(chosen, random.Random())

        meta = {
            "bank_id": chosen.get("id"),
            "bank_file": bank_id,
            "generator": "curated-bank",
            "available_topics": sorted(bank_coverage(self.examples_dir, request.level).keys()),
        }
        return GeneratedExercise(payload=chosen, provider=self.name, model=self.model, meta=meta)
