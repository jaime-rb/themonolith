"""Build listening tasks from audio the learner provides.

The trainer cannot transcribe audio: no speech-to-text model is configured, and
DeepSeek only accepts text and images. So the learner supplies the recording
*and* its transcript, and the model writes comprehension items from that
transcript. That constraint is stated in the API and in the UI rather than
silently faked.

Generated items are never trusted: they pass through the same deterministic
validator as every other exercise and are stored with `status = REJECTED` when
they fail, so a bad generation is visible in the database but never served.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.constants import LEVEL_CODES, PROMPT_VERSION, VALIDATOR_VERSION
from app.engines.exercise.llm import get_provider
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable
from app.engines.exercise.llm.prompts import build_listening_prompt
from app.engines.exercise.validator import validate_exercise
from app.engines.exam.listening_parts import (
    ListeningPartError,
    find_part,
    resolve_exercise_type,
    resolve_item_count,
)
from app.engines.knowledge.audio_files import (
    AUDIO_EXTENSIONS,
    audio_directory,
    resolve_audio_file,
)
from app.models import (
    AnswerKey,
    Attempt,
    ExamType,
    Exercise,
    ExerciseItem,
    ListeningPlay,
    Topic,
)
from app.services.objectives import objectives_for_topics

MAX_AUDIO_BYTES = 40 * 1024 * 1024
MIN_TRANSCRIPT_WORDS = 80
# A whole listening paper is much longer than a single task: 40 minutes of
# speech is roughly 6000 words, so the ceiling has to accommodate it.
PAPER_MIN_TRANSCRIPT_WORDS = 400
MAX_TRANSCRIPT_CHARS = 60000
# Item types this build can present and correct exactly as the exam does.
GENERATABLE_TYPES: tuple[str, ...] = ("MULTIPLE_CHOICE", "OPEN_CLOZE")
MAX_TOPIC_CHOICES = 40


class CustomListeningError(Exception):
    """The request cannot be turned into a listening task."""

    def __init__(self, message: str, *, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


def count_words(text: str) -> int:
    return len([word for word in text.split() if word.strip()])


def _level_topic_ids(db: Session, level: str) -> list[str]:
    rows = db.scalars(select(Topic).where(Topic.active.is_(True)).order_by(Topic.id)).all()
    return [topic.id for topic in rows if level in (topic.levels or [])][:MAX_TOPIC_CHOICES]


def _pick_topics(raw: Any, allowed: list[str]) -> tuple[list[str], bool]:
    """Keep only known topic ids; report whether a fallback was needed."""

    if not allowed:
        return [], False
    chosen: list[str] = []
    for value in raw if isinstance(raw, list) else []:
        candidate = str(value).strip()
        if candidate in allowed and candidate not in chosen:
            chosen.append(candidate)
    if chosen:
        return chosen[:3], False
    return allowed[:2], True


def save_audio(data: bytes, filename: str | None) -> str:
    """Persist an uploaded recording and return the reference to store."""

    if len(data) > MAX_AUDIO_BYTES:
        raise CustomListeningError(
            f"The audio file is larger than {MAX_AUDIO_BYTES // (1024 * 1024)} MB.",
            code="audio_too_large",
        )
    suffix = Path(filename or "").suffix.lower()
    if suffix not in AUDIO_EXTENSIONS:
        raise CustomListeningError(
            "Unsupported audio format. Allowed: " + ", ".join(AUDIO_EXTENSIONS),
            code="unsupported_audio",
        )
    directory = audio_directory()
    directory.mkdir(parents=True, exist_ok=True)
    name = f"custom-{uuid.uuid4().hex}{suffix}"
    (directory / name).write_bytes(data)
    return name


def _normalise_payload(
    raw: dict[str, Any],
    *,
    level: str,
    exercise_type: str,
    title_fallback: str,
    topics: list[str],
) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for entry in raw.get("items") or []:
        if not isinstance(entry, dict):
            continue
        item: dict[str, Any] = {
            "prompt": str(entry.get("prompt", "")).strip(),
            "explanation": str(entry.get("explanation", "")).strip(),
        }
        if exercise_type == "MULTIPLE_CHOICE":
            options = [str(option).strip() for option in entry.get("options") or [] if str(option).strip()]
            item["options"] = options
            answer = str(entry.get("answer", "")).strip()
            if not answer and entry.get("answers"):
                answer = str((entry.get("answers") or [""])[0]).strip()
            item["answer"] = answer
        else:
            answers = [str(value).strip() for value in entry.get("answers") or [] if str(value).strip()]
            if not answers and entry.get("answer"):
                answers = [str(entry["answer"]).strip()]
            item["answers"] = answers
        if item["prompt"]:
            items.append(item)

    return {
        "title": str(raw.get("title") or title_fallback).strip()[:180],
        "level": level,
        "skill": "LISTENING",
        "exercise_type": exercise_type,
        "part": None,
        "difficulty": 3,
        "instructions": str(
            raw.get("instructions")
            or (
                "Listen to the recording and choose the best answer."
                if exercise_type == "MULTIPLE_CHOICE"
                else "Listen to the recording and complete the notes with one or two words."
            )
        ).strip(),
        "context": None,
        "topics": topics,
        "items": items,
    }


def build_part(
    db: Session,
    settings: Settings,
    *,
    level: str,
    transcript: str | None,
    part: int,
    exercise_type: str | None = None,
    item_count: int | None = None,
    play_limit: int = 2,
    title: str | None = None,
    instruction: str | None = None,
    audio: tuple[bytes, str | None] | None = None,
    existing_audio_ref: str | None = None,
    provider=None,
    commit: bool = True,
    paper_id: str | None = None,
    paper_parts: int = 1,
    min_words: int = MIN_TRANSCRIPT_WORDS,
) -> tuple[Exercise, Any]:
    """Stage one part of a listening paper. Commits only when asked.

    Keeping the commit out of this function is what lets a whole paper be built
    as one unit: either every part is written, or none is.
    """

    level = level.upper()
    if level not in LEVEL_CODES:
        raise CustomListeningError(f"Unknown level '{level}'", code="unknown_level")


    try:
        spec = find_part(db, level, part)
        resolved_type = resolve_exercise_type(spec, exercise_type)
        resolved_items = resolve_item_count(spec, item_count)
    except ListeningPartError as exc:
        raise CustomListeningError(str(exc), code=exc.code) from exc

    if resolved_type not in GENERATABLE_TYPES:
        raise CustomListeningError(
            f"Part {spec.part} of {level} ({spec.name}) uses {resolved_type}, and this "
            "build cannot generate that format faithfully yet. Choose a part that uses "
            f"{', '.join(GENERATABLE_TYPES)}.",
            code="format_not_generatable",
        )

    if not 1 <= play_limit <= 5:
        raise CustomListeningError("Play limit must be between 1 and 5.", code="invalid_play_limit")

    transcript = (transcript or "").strip()
    words = count_words(transcript)
    if words < min_words:
        raise CustomListeningError(
            f"The transcript needs at least {min_words} words so the items "
            f"have something to test (got {words}).",
            code="transcript_too_short",
        )
    if len(transcript) > MAX_TRANSCRIPT_CHARS:
        raise CustomListeningError(
            f"The transcript is longer than {MAX_TRANSCRIPT_CHARS} characters.",
            code="transcript_too_long",
        )

    allowed_topics = _level_topic_ids(db, level)
    llm = provider or get_provider(settings)
    system_prompt = build_listening_prompt(
        level=level,
        part=part,
        exercise_type=resolved_type,
        item_count=resolved_items,
        transcript=transcript,
        topic_ids=allowed_topics,
        instruction=instruction or spec.instructions,
    )

    complete = getattr(llm, "complete_json", None)
    if complete is None:
        raise CustomListeningError(
            "The configured provider cannot write items from a transcript. "
            "Set CAMBRIDGE_LLM_PROVIDER to deepseek.",
            code="provider_unsupported",
        )

    try:
        raw = complete(system_prompt)
    except ExerciseGenerationUnavailable as exc:
        raise CustomListeningError(str(exc), code="provider_error") from exc
    if not isinstance(raw, dict):
        raise CustomListeningError(
            "The provider did not return a JSON object.", code="provider_error"
        )

    topics, used_fallback = _pick_topics(raw.get("topics"), allowed_topics)
    payload = _normalise_payload(
        raw,
        level=level,
        exercise_type=resolved_type,
        title_fallback=title or f"{level} listening part {part}: {spec.name}",
        topics=topics,
    )
    payload["part"] = part
    payload["instructions"] = payload["instructions"] or spec.instructions

    if len(payload["items"]) != resolved_items:
        raise CustomListeningError(
            f"The provider returned {len(payload['items'])} items, but part {part} of "
            f"{level} ({spec.name}) has {resolved_items}. Nothing was stored; try again.",
            code="item_count_mismatch",
        )

    known_topics = set(
        db.scalars(select(Topic.id).where(Topic.active.is_(True))).all()
    )
    validation = validate_exercise(
        payload,
        expected_level=level,
        expected_type=resolved_type,
        known_topic_ids=known_topics,
    )

    audio_ref: str | None = None
    if audio is not None and audio[0]:
        audio_ref = save_audio(audio[0], audio[1])
    elif existing_audio_ref:
        # Reuse the file already stored by the transcription job instead of
        # asking the learner to upload it twice.
        if resolve_audio_file(existing_audio_ref) is not None:
            audio_ref = existing_audio_ref
        else:
            raise CustomListeningError(
                "The audio file for this transcription is no longer on disk.",
                code="missing_audio",
            )

    exercise_id = f"custom-{uuid.uuid4().hex}"
    exercise = Exercise(
        id=exercise_id,
        level_code=level,
        skill="LISTENING",
        exercise_type=resolved_type,
        title=payload["title"],
        instructions=payload["instructions"],
        part=part,
        difficulty=3,
        topic_ids=payload["topics"],
        objective_ids=objectives_for_topics(db, level, payload["topics"]),
        transcript=transcript,
        audio_ref=audio_ref,
        audio_mode="RECORDED" if audio_ref else "SYNTHESISED",
        play_limit=play_limit,
        voice_hint="en-GB" if not audio_ref else None,
        status="VALIDATED" if validation.valid else "REJECTED",
        source="LLM",
        provider=getattr(llm, "name", "unknown"),
        model=getattr(llm, "model", "unknown")[:80],
        prompt_version=PROMPT_VERSION,
        validator_version=VALIDATOR_VERSION,
        generation_meta={
            "audio_source": "user_upload" if audio_ref else "synthesised",
            "topic_fallback": used_fallback,
            "requested_items": resolved_items,
            "expected_items": spec.item_count,
            "part_name": spec.name,
            "transcript_words": words,
            **({"paper_id": paper_id, "paper_parts": paper_parts} if paper_id else {}),
        },
        validation=validation.as_dict(),
    )
    exam = db.scalar(select(ExamType).where(ExamType.level_code == level))
    exercise.exam_type_id = exam.id if exam else None

    for position, entry in enumerate(payload["items"], start=1):
        answers = (
            [entry["answer"]]
            if resolved_type == "MULTIPLE_CHOICE"
            else list(entry.get("answers") or [])
        )
        item = ExerciseItem(
            id=f"{exercise_id}-{position}",
            exercise_id=exercise_id,
            position=position,
            item_type=resolved_type,
            prompt=entry["prompt"],
            options=list(entry.get("options") or []),
            max_score=1.0,
            metadata_json={},
        )
        item.answer_key = AnswerKey(
            accepted_answers=[value for value in answers if value],
            explanation=entry["explanation"],
            rule="NORMALIZED",
            score=1.0,
            criteria_version="v1",
        )
        exercise.items.append(item)

    db.add(exercise)
    if commit:
        db.commit()
    return exercise, validation


def generate_task(
    db: Session,
    settings: Settings,
    *,
    level: str,
    transcript: str,
    part: int,
    exercise_type: str | None = None,
    item_count: int | None = None,
    play_limit: int = 2,
    title: str | None = None,
    instruction: str | None = None,
    audio: tuple[bytes, str | None] | None = None,
    existing_audio_ref: str | None = None,
    provider=None,
) -> Exercise:
    """Create one listening exercise from an owned recording or transcript.

    The part decides the item type and the number of items, exactly as in the
    real paper. Callers may omit both, or pass them and be refused when they
    contradict the exam format: a "part 3 gap fill" is not a Cambridge task.
    """

    exercise, validation = build_part(
        db,
        settings,
        level=level,
        transcript=transcript,
        part=part,
        exercise_type=exercise_type,
        item_count=item_count,
        play_limit=play_limit,
        title=title,
        instruction=instruction,
        audio=audio,
        existing_audio_ref=existing_audio_ref,
        provider=provider,
        commit=True,
    )
    if not validation.valid:
        issues = "; ".join(issue.message for issue in validation.errors[:3])
        raise CustomListeningError(
            f"The generated task failed validation and was not published: {issues}",
            code="validation_failed",
        )
    return exercise


def is_custom(exercise: Exercise) -> bool:
    """Tasks created by a learner always carry the `custom-` id prefix.

    The prefix is set by `generate_task` and never by the curated importer, so
    it identifies user-created content even when the audio was synthesised
    because no file was uploaded.
    """

    return exercise.id.startswith("custom-")


def delete_custom_task(db: Session, exercise_id: str) -> None:
    """Delete a learner-created listening task and its audio file.

    Refused when attempts exist: the history feeds the error bank, mastery and
    statistics, and silently rewriting past results would be worse than asking
    the learner to keep the task.
    """

    exercise = db.get(Exercise, exercise_id)
    if exercise is None or exercise.skill != "LISTENING":
        raise CustomListeningError(f"Listening task '{exercise_id}' not found", code="not_found")
    if not is_custom(exercise):
        raise CustomListeningError(
            "Only tasks created from your own audio can be deleted.", code="not_custom"
        )

    attempts = (
        db.scalar(select(func.count(Attempt.id)).where(Attempt.exercise_id == exercise_id)) or 0
    )
    if attempts:
        raise CustomListeningError(
            f"This task has {attempts} recorded answer(s). Deleting it would remove them from "
            "your statistics, so it is kept. Delete the audio file instead if you only want it "
            "off disk.",
            code="has_attempts",
        )

    audio_ref = exercise.audio_ref
    db.execute(delete(ListeningPlay).where(ListeningPlay.exercise_id == exercise_id))
    db.delete(exercise)
    db.commit()

    if audio_ref:
        path = audio_directory() / audio_ref
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
