"""Exercise generation pipeline: select content, call provider, validate, persist."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import (
    EXERCISE_TYPES,
    LEVEL_CODES,
    PROMPT_VERSION,
    VALIDATOR_VERSION,
)
from app.engines.exercise.llm import get_provider
from app.engines.exercise.llm.base import (
    ExerciseGenerationUnavailable,
    GeneratedExercise,
    GenerationRequest,
)
from app.engines.exercise.llm.prompts import build_prompt
from app.engines.exercise.validator import ValidationResult, validate_exercise
from app.models import AnswerKey, ExamType, Exercise, ExerciseItem, Topic
from app.services.objectives import objectives_for_topics


class InvalidGenerationRequest(Exception):
    """The requested level/topic/type combination is not valid."""


@dataclass
class ExerciseValidationError(Exception):
    exercise_id: str
    issues: list[dict[str, Any]]

    def __str__(self) -> str:
        return f"Generated exercise {self.exercise_id} failed validation"


def _new_id() -> str:
    return uuid.uuid4().hex


def _answers_for_item(item: dict[str, Any]) -> list[str]:
    answers = item.get("answers")
    if isinstance(answers, list) and answers:
        return [str(answer).strip() for answer in answers]
    if item.get("answer"):
        return [str(item["answer"]).strip()]
    return []


class ExerciseGenerator:
    def __init__(self, db: Session, settings: Settings, provider=None) -> None:
        self.db = db
        self.settings = settings
        self.provider = provider or get_provider(settings)

    def generate(
        self,
        *,
        level: str,
        topic_id: str | None = None,
        exercise_type: str | None = None,
        difficulty: int | None = None,
        part: int | None = None,
        block_label: str | None = None,
        focus: list[str] | None = None,
        guide_block: str | None = None,
    ) -> Exercise:
        """Generate, validate and persist one exercise.

        ``block_label``/``focus``/``guide_block`` describe practice started from
        a lesson: the block's name, its subtopics, and a stable tag such as
        ``en:B1:present-continuous``. They are optional, and a block without a
        catalogue topic becomes a topic-less exercise tagged with the block.
        """
        level = level.upper()
        if level not in LEVEL_CODES:
            raise InvalidGenerationRequest(f"Unknown level '{level}'")

        topic = None
        if topic_id:
            topic = self.db.get(Topic, topic_id)
            if topic is None or not topic.active:
                raise InvalidGenerationRequest(f"Topic '{topic_id}' does not exist")
            if level not in topic.levels:
                raise InvalidGenerationRequest(f"Topic '{topic_id}' is not available at level {level}")

        if exercise_type:
            exercise_type = exercise_type.upper()
            if exercise_type not in EXERCISE_TYPES:
                raise InvalidGenerationRequest(f"Unknown exercise type '{exercise_type}'")
            types_to_try = [exercise_type]
        elif topic and topic.exercise_types:
            # Try each compatible format until one is available. With a real
            # LLM provider the first format normally succeeds.
            types_to_try = list(dict.fromkeys(topic.exercise_types))
        else:
            types_to_try = ["MULTIPLE_CHOICE"]

        # A guide block brings its own focus: the subtopics the learner just
        # read. It wins over the catalogue topic's level requirements because
        # the block is more specific — practising the "Present Continuous" block
        # through PRESENT_TENSES must not produce present perfect items, which is
        # exactly what happened while the topic's requirements took priority.
        block_focus = list(focus or [])
        level_focus = block_focus or (
            list(topic.level_requirements.get(level, [])) if topic else []
        )
        generated: GeneratedExercise | None = None
        request: GenerationRequest | None = None
        prompt = ""
        unavailable: ExerciseGenerationUnavailable | None = None

        for candidate_type in types_to_try:
            candidate_request = GenerationRequest(
                level=level,
                topic_id=topic.id if topic else None,
                topic_name=topic.name if topic else None,
                exercise_type=candidate_type,
                difficulty=difficulty,
                part=part,
                block_label=block_label,
                focus=level_focus,
            )
            candidate_prompt = build_prompt(candidate_request)
            try:
                generated = self.provider.generate_exercise(candidate_request)
            except ExerciseGenerationUnavailable as exc:
                unavailable = exc
                continue
            request = candidate_request
            prompt = candidate_prompt
            break

        if generated is None or request is None:
            if unavailable is not None:
                raise unavailable
            raise ExerciseGenerationUnavailable("No exercise could be generated for this request")

        payload = generated.payload
        if topic is None:
            # The block is the unit of study here, and the model was told there
            # is no catalogue topic. Dropping any ids it invented keeps the
            # exercise honest instead of crediting progress to a random topic.
            payload = {**payload, "topics": []}
        known_topics = set(self.db.scalars(select(Topic.id).where(Topic.active.is_(True))).all())
        validation = validate_exercise(
            payload,
            expected_level=level,
            expected_type=request.exercise_type,
            known_topic_ids=known_topics,
            require_topics=topic is not None,
            # Lesson practice should not be passable by matching every blank
            # to the tense in the title. The rule applies where the learner
            # picks from a set of options; a transformation has no distractors
            # to contrast with.
            require_contrast=bool(request.block_label)
            and request.exercise_type == "MULTIPLE_CHOICE",
        )

        exercise = self._persist(
            payload=payload,
            validation=validation,
            request=request,
            prompt=prompt,
            provider_name=generated.provider,
            provider_model=generated.model,
            provider_meta=generated.meta,
            guide_block=guide_block,
        )

        if not validation.valid:
            raise ExerciseValidationError(exercise.id, [issue.as_dict() for issue in validation.errors])

        return exercise

    def _persist(
        self,
        *,
        payload: dict[str, Any],
        validation: ValidationResult,
        request: GenerationRequest,
        prompt: str,
        provider_name: str,
        provider_model: str,
        provider_meta: dict[str, Any],
        guide_block: str | None = None,
    ) -> Exercise:
        exam = self.db.scalar(select(ExamType).where(ExamType.level_code == request.level))
        exercise_type = str(payload.get("exercise_type", request.exercise_type))
        topic_ids = [str(topic_id) for topic_id in payload.get("topics", [])]
        exercise = Exercise(
            id=_new_id(),
            level_code=request.level,
            skill=str(payload.get("skill", "USE_OF_ENGLISH")),
            exam_type_id=exam.id if exam else None,
            part=payload.get("part", request.part),
            exercise_type=exercise_type,
            title=str(payload.get("title", "Generated exercise")),
            instructions=str(payload.get("instructions", "")),
            context=payload.get("context"),
            difficulty=int(payload.get("difficulty", request.difficulty or 2)),
            topic_ids=topic_ids,
            guide_block=guide_block,
            objective_ids=objectives_for_topics(self.db, request.level, topic_ids),
            status="VALIDATED" if validation.valid else "REJECTED",
            source="CURATED" if provider_name == "stub" else "LLM",
            provider=provider_name,
            model=provider_model,
            prompt_version=PROMPT_VERSION,
            validator_version=VALIDATOR_VERSION,
            generation_meta={
                **provider_meta,
                "request": {
                    "level": request.level,
                    "topic_id": request.topic_id,
                    "exercise_type": request.exercise_type,
                    "difficulty": request.difficulty,
                    "part": request.part,
                    "block_label": request.block_label,
                    "guide_block": guide_block,
                },
                "prompt_version": PROMPT_VERSION,
                "prompt_excerpt": prompt[:800],
            },
            validation=validation.as_dict(),
        )

        for position, raw_item in enumerate(payload.get("items", []), start=1):
            options = [str(option) for option in (raw_item.get("options") or [])]
            metadata: dict[str, Any] = {}
            if raw_item.get("key_word"):
                metadata["key_word"] = str(raw_item["key_word"])
            if raw_item.get("tests_contrast"):
                # Shown after correction only: announcing it in the prompt would
                # hand the answer over before the learner reads the sentence.
                metadata["tests_contrast"] = True
                if raw_item.get("contrast_with"):
                    metadata["contrast_with"] = str(raw_item["contrast_with"])
            item = ExerciseItem(
                id=_new_id(),
                position=position,
                item_type=exercise_type,
                prompt=str(raw_item.get("prompt", "")),
                options=options,
                max_score=1.0,
                metadata_json=metadata,
            )
            item.answer_key = AnswerKey(
                accepted_answers=_answers_for_item(raw_item),
                explanation=str(raw_item.get("explanation", "")),
                rule=str(raw_item.get("rule", "NORMALIZED")),
                score=1.0,
                criteria_version="v1",
            )
            exercise.items.append(item)

        self.db.add(exercise)
        self.db.commit()
        return exercise
