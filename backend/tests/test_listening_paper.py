"""Listening papers: all parts built together.

Providers are faked so the suite never calls a paid model. One provider answers
per prompt, which is enough to prove that scripts and items stay grounded in the
same reply and that a failing part does not destroy the others.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable
from app.models import Exercise
from app.services import listening_paper
from app.services.custom_listening import CustomListeningError

SCRIPT = (
    "So, the first thing I want to talk about is how the city changed after the new tram line "
    "opened. Before that, most people took the bus, and honestly the buses were unreliable. "
    "You would wait twenty minutes and then three would arrive together. Now the tram comes "
    "every six minutes, and it is quiet enough that you can actually hear yourself think. "
    "The downside is the cost: the tickets went up by about fifteen per cent, and small shops "
    "near the stops have complained that the building work scared customers away. The council "
    "says the work will finish in spring, and that the disruption is temporary. I am not so "
    "sure, because the same thing happened with the ring road and that took four years. "
    "What surprises me most is how quickly people adapted. Nobody talks about the buses now."
)

LONG_TRANSCRIPT = (SCRIPT + " ") * 6


def _reply(part: int, item_count: int) -> dict:
    return {
        "title": f"Paper part {part}",
        "transcript": SCRIPT,
        "topics": [],
        "items": [
            {
                "prompt": f"Part {part} question {index}?",
                "options": ["The tram", "The bus", "The ring road", "The council"],
                "answer": "The tram",
                "explanation": "The speaker says the tram comes every six minutes.",
            }
            for index in range(1, item_count + 1)
        ],
    }


class PartAwareProvider:
    """Reads the part number and item count out of the prompt."""

    name = "fake"
    model = "fake-model"

    def __init__(self, *, fail_on_part: int | None = None, short_script_on: int | None = None):
        self.fail_on_part = fail_on_part
        self.short_script_on = short_script_on
        self.prompts: list[str] = []

    def complete_json(self, prompt: str, *, system: str | None = None) -> dict:
        self.prompts.append(prompt)
        part = int(prompt.split("- Exam part: ")[1].split()[0].rstrip(" ("))
        items = int(prompt.split("- Number of items: ")[1].split()[0])
        if self.fail_on_part == part:
            raise ExerciseGenerationUnavailable("provider exploded on purpose")
        reply = _reply(part, items)
        if self.short_script_on == part:
            reply["transcript"] = "Too short."
        return reply


class StaticProvider:
    name = "fake"
    model = "fake-model"

    def __init__(self, reply: dict | None = None) -> None:
        self.reply = reply
        self.prompts: list[str] = []

    def complete_json(self, prompt: str, *, system: str | None = None) -> dict:
        self.prompts.append(prompt)
        if self.reply is not None:
            return self.reply
        items = int(prompt.split("- Number of items: ")[1].split()[0])
        return _reply(2, items)


@pytest.fixture(autouse=True)
def clean_papers():
    yield
    with SessionLocal() as db:
        for exercise in db.scalars(select(Exercise).where(Exercise.id.like("custom-%"))).all():
            db.delete(exercise)
        db.commit()


def test_available_parts_excludes_matching_and_says_why(client):
    with SessionLocal() as db:
        generatable, skipped = listening_paper.available_paper_parts(db, "C1")

    assert [spec.part for spec in generatable] == [1, 2, 3]
    assert [outcome.part for outcome in skipped] == [4]
    assert skipped[0].status == "SKIPPED"
    assert "MATCHING" in (skipped[0].reason or "")


def _session():
    """A session the caller is responsible for, used by the service-level tests."""

    return SessionLocal()


def test_parts_endpoint_reports_generatable_and_skipped(client):
    body = client.get("/api/listening/papers/parts", params={"level": "C1"}).json()

    assert [entry["part"] for entry in body["generatable"]] == [1, 2, 3]
    assert [entry["part"] for entry in body["skipped"]] == [4]
    assert body["total_items"] == 20, "6 + 8 + 6 for C1 parts 1-3"


def test_paper_from_transcript_builds_every_generatable_part(client):
    summary = listening_paper.generate_paper(
        _session(),
        get_settings(),
        level="C1",
        transcript=LONG_TRANSCRIPT,
        provider=StaticProvider(),
    )

    assert summary["created"] == 3
    assert summary["failed"] == 0
    assert summary["skipped"] == 1
    statuses = {entry["part"]: entry["status"] for entry in summary["parts"]}
    assert statuses == {1: "CREATED", 2: "CREATED", 3: "CREATED", 4: "SKIPPED"}

    item_counts = {exercise.part: len(exercise.items) for exercise in summary["exercises"]}
    assert item_counts == {1: 6, 2: 8, 3: 6}

    parts = {exercise.part: exercise.exercise_type for exercise in summary["exercises"]}
    assert parts == {1: "MULTIPLE_CHOICE", 2: "OPEN_CLOZE", 3: "MULTIPLE_CHOICE"}


def test_paper_marks_its_parts_with_one_paper_id(client):
    summary = listening_paper.generate_paper(
        _session(),
        get_settings(),
        level="B2",
        transcript=LONG_TRANSCRIPT,
        provider=StaticProvider(),
    )

    with SessionLocal() as db:
        stored = [db.get(Exercise, exercise.id) for exercise in summary["exercises"]]
    ids = {exercise.generation_meta["paper_id"] for exercise in stored}
    assert len(ids) == 1
    assert ids.pop() == summary["paper_id"]
    assert all(exercise.generation_meta["paper_parts"] == 3 for exercise in stored)


def test_paper_accepts_an_explicit_part_selection(client):
    summary = listening_paper.generate_paper(
        _session(),
        get_settings(),
        level="C1",
        transcript=LONG_TRANSCRIPT,
        parts=[2],
        provider=StaticProvider(),
    )

    assert summary["created"] == 1
    assert summary["exercises"][0].part == 2
    # Part 4 (matching) is still reported as skipped: it cannot be generated by
    # this build, whether or not the caller asked for it.
    assert summary["skipped"] == 1
    assert [entry["part"] for entry in summary["parts"] if entry["status"] == "CREATED"] == [2]


def test_paper_refuses_a_matching_part_explicitly(client):
    with pytest.raises(CustomListeningError) as error:
        listening_paper.generate_paper(
            _session(),
            get_settings(),
            level="C1",
            transcript=LONG_TRANSCRIPT,
            parts=[4],
            provider=StaticProvider(),
        )

    assert error.value.code == "invalid_part"
    assert "available: 1, 2, 3" in str(error.value)


def test_paper_needs_enough_transcript_for_its_parts(client):
    with pytest.raises(CustomListeningError) as error:
        listening_paper.generate_paper(
            _session(),
            get_settings(),
            level="C1",
            transcript=SCRIPT,  # ~120 words
            provider=StaticProvider(),
        )

    assert error.value.code == "transcript_too_short"


def test_one_failing_part_does_not_discard_the_others(client):
    summary = listening_paper.generate_paper(
        _session(),
        get_settings(),
        level="C1",
        transcript=LONG_TRANSCRIPT,
        provider=PartAwareProvider(fail_on_part=2),
    )

    assert summary["created"] == 2
    assert summary["failed"] == 1
    parts = {entry["part"]: entry["status"] for entry in summary["parts"]}
    assert parts[2] == "FAILED"
    assert parts[1] == "CREATED" and parts[3] == "CREATED"

    with SessionLocal() as db:
        surviving = [
            db.get(Exercise, entry["exercise_id"])
            for entry in summary["parts"]
            if entry["status"] == "CREATED"
        ]
    assert all(exercise is not None for exercise in surviving), "savepoints must keep them"


def test_paper_fails_cleanly_when_every_part_fails(client):
    with pytest.raises(CustomListeningError) as error:
        listening_paper.generate_paper(
            _session(),
            get_settings(),
            level="C1",
            transcript=LONG_TRANSCRIPT,
            parts=[1],
            provider=PartAwareProvider(fail_on_part=1),
        )

    assert error.value.code == "generation_failed"
    assert "part 1" in str(error.value).lower()


def test_auto_paper_writes_scripts_and_questions_without_input(client):
    summary = listening_paper.generate_auto_paper(
        _session(),
        get_settings(),
        level="B1",
        theme="public transport",
        provider=PartAwareProvider(),
    )

    assert summary["created"] == 4, "B1 has four generatable parts"
    assert summary["theme"] == "public transport"
    assert summary["title"] == "B1 listening paper — public transport"
    assert summary["transcript_words"] > 0

    with SessionLocal() as db:
        stored = [db.get(Exercise, exercise.id) for exercise in summary["exercises"]]
    assert all(exercise.transcript for exercise in stored), "each part keeps its own script"
    assert all(exercise.audio_mode == "SYNTHESISED" for exercise in stored)
    assert all(
        exercise.generation_meta["audio_source"] == "synthesised" for exercise in stored
    )


def test_auto_paper_sends_the_theme_and_the_part_format_to_the_model(client):
    provider = PartAwareProvider()
    listening_paper.generate_auto_paper(
        _session(), get_settings(), level="C1", parts=[1], theme="a job interview", provider=provider
    )

    prompt = provider.prompts[0]
    assert "a job interview" in prompt
    assert "- Exam part: 1 (Short extracts)" in prompt
    assert "- Item type: MULTIPLE_CHOICE" in prompt
    assert "- Number of items: 6" in prompt
    assert "Original content only" in prompt


def test_auto_paper_without_theme_lets_the_model_choose(client):
    provider = PartAwareProvider()
    listening_paper.generate_auto_paper(
        _session(), get_settings(), level="C1", parts=[1], provider=provider
    )

    assert "Theme: choose any plausible" in provider.prompts[0]


def test_auto_paper_rejects_a_long_theme(client):
    with pytest.raises(CustomListeningError) as error:
        listening_paper.generate_auto_paper(
            _session(),
            get_settings(),
            level="C1",
            theme="x" * (listening_paper.THEME_MAX_CHARS + 1),
            provider=PartAwareProvider(),
        )

    assert error.value.code == "theme_too_long"


def test_auto_paper_fails_when_the_model_returns_no_script(client):
    reply = {"title": "No script", "transcript": "Too short.", "items": []}

    with pytest.raises(CustomListeningError) as error:
        listening_paper.generate_auto_paper(
            _session(),
            get_settings(),
            level="C1",
            parts=[1],
            provider=StaticProvider(reply=reply),
        )

    assert error.value.code == "generation_failed"
    assert "no usable script" in str(error.value)


def test_auto_paper_endpoint_returns_tasks(client, monkeypatch):
    monkeypatch.setattr(
        listening_paper, "get_provider", lambda settings: PartAwareProvider()
    )

    response = client.post(
        "/api/listening/papers/auto",
        data={"level": "B1", "parts": "1,3", "theme": "remote work"},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["created"] == 2
    assert [task["part"] for task in body["tasks"]] == [1, 3]
    assert all(task["exercise_type"] for task in body["tasks"])
    assert all(task["custom"] for task in body["tasks"])


def test_auto_paper_endpoint_rejects_a_malformed_parts_list(client):
    response = client.post(
        "/api/listening/papers/auto", data={"level": "B1", "parts": "one,two"}
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_part"


def test_paper_endpoint_from_a_finished_transcription(client, tmp_path, monkeypatch):
    from app.services import transcription
    from app.services.whisper_engine import TranscriptResult

    monkeypatch.setattr(get_settings(), "listening_audio_dir", tmp_path)
    monkeypatch.setattr(
        listening_paper, "get_provider", lambda settings: StaticProvider()
    )

    with SessionLocal() as db:
        from app.models import User

        profile_id = client.get("/api/profiles/me").json()["profile"]["id"]
        user = db.get(User, profile_id)
        job = transcription.enqueue(
            db, user, data=b"RIFF" + bytes(100), filename="talk.wav"
        )
        job_id = job.id
        claimed = transcription.claim_next(db)

        class Engine:
            def transcribe(self, path, *, language=None, on_progress=None):
                if on_progress:
                    on_progress(0.9)
                return TranscriptResult(
                    text=LONG_TRANSCRIPT, language="en", duration_seconds=520.0
                )

        transcription.run_job(db, claimed, engine=Engine())

    response = client.post(
        f"/api/listening/transcriptions/{job_id}/generate-paper",
        data={"level": "C1"},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["created"] == 3
    assert body["skipped"] == 1
    assert len(body["tasks"]) == 3
    assert all(task["audio_mode"] == "RECORDED" for task in body["tasks"])
