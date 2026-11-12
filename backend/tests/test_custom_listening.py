"""Listening tasks built from audio the learner provides.

The provider is always a fake here: the suite must never call a paid model, and
these tests are about validation, storage and deletion rules.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable, GenerationRequest
from app.engines.knowledge.audio_files import resolve_audio_file
from app.models import Exercise, ListeningPlay

TRANSCRIPT = (
    "The first thing I noticed when I moved to the city was how loud it was. "
    "I had grown up in a village where the loudest thing was a tractor, and suddenly "
    "I was surrounded by buses, deliveries and people arguing about parking. It took "
    "me about three months to sleep through the night. What helped was meeting my "
    "neighbour, an elderly woman who had lived on the same street for forty years. "
    "She told me that the noise had changed but never disappeared, and that the trick "
    "was to stop listening for silence and start listening for patterns. I still think "
    "about that advice whenever a motorbike wakes me at four in the morning."
)

AUDIO = b"ID3\x04\x00\x00\x00\x00\x00\x00" + bytes(range(200)) * 10


def _mc_item(prompt: str = "What surprised the speaker about the city?") -> dict:
    return {
        "prompt": prompt,
        "options": ["Its noise", "Its size", "Its food", "Its weather"],
        "answer": "Its noise",
        "explanation": "She says the first thing she noticed was how loud it was.",
    }


class FakeProvider:
    """Minimal stand-in for DeepSeek's JSON completion."""

    name = "fake"
    model = "fake-model"

    def __init__(
        self, payload: dict | None = None, error: Exception | None = None, count: int | None = None
    ) -> None:
        self.payload = payload
        self.error = error
        self.count = count
        self.prompts: list[str] = []

    def generate_exercise(self, request: GenerationRequest):  # pragma: no cover - unused
        raise AssertionError("not used")

    def complete_json(self, prompt: str, *, system: str | None = None) -> dict:
        self.prompts.append(prompt)
        if self.error is not None:
            raise self.error
        if self.payload is not None:
            return self.payload
        # Behave like a compliant model: honour the item budget in the prompt.
        requested = next(
            (int(line.split(":")[1]) for line in prompt.splitlines() if line.startswith("- Number of items:")),
            3,
        )
        count = self.count or requested
        return {
            "title": "A new life in the city",
            "instructions": "Listen and choose the best answer.",
            "topics": [],
            "items": [_mc_item(f"Question {index} about the city?") for index in range(1, count + 1)],
        }


class NoJsonProvider:
    name = "stub"
    model = "curated-stub-v1"

    def generate_exercise(self, request: GenerationRequest):  # pragma: no cover - unused
        raise AssertionError("not used")


@pytest.fixture()
def audio_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "listening_audio_dir", tmp_path)
    return tmp_path


@pytest.fixture(autouse=True)
def clean_custom_tasks(audio_dir):
    """Remove every task created by this module.

    Tests share one database, so a leaked custom task would change the curated
    listing assertions in test_listening.py.
    """

    yield

    with SessionLocal() as db:
        for exercise in db.scalars(
            select(Exercise).where(Exercise.id.like("custom-%"))
        ).all():
            for play in db.scalars(
                select(ListeningPlay).where(ListeningPlay.exercise_id == exercise.id)
            ).all():
                db.delete(play)
            audio_ref = exercise.audio_ref
            db.delete(exercise)
            db.commit()
            if audio_ref:
                (audio_dir / audio_ref).unlink(missing_ok=True)


def _create(client, provider, audio_name: str = "talk.mp3", **overrides):
    from app.services import custom_listening

    options = {
        "level": "C1",
        "transcript": TRANSCRIPT,
        "part": 3,
        "play_limit": 2,
        "title": "A new life in the city",
        "audio": None,
    }
    options.update(overrides)

    files = None
    data = {key: str(value) for key, value in options.items() if key != "audio"}
    if options["audio"] is not None:
        files = {"audio": (audio_name, options["audio"], "audio/mpeg")}

    original = custom_listening.get_provider
    custom_listening.get_provider = lambda settings: provider
    try:
        return client.post("/api/listening/custom", data=data, files=files)
    finally:
        custom_listening.get_provider = original


def test_creates_a_task_from_transcript_and_audio(client, audio_dir):
    provider = FakeProvider()
    response = _create(client, provider, audio=AUDIO)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["id"].startswith("custom-")
    assert body["audio_mode"] == "RECORDED"
    assert body["audio_available"] is True
    assert body["script"] is None, "a recorded task must not ship its transcript"
    assert body["transcript"] is None
    assert body["custom"] is True
    assert len(body["items"]) == 6, "C1 part 3 has 6 items"

    with SessionLocal() as db:
        stored = db.get(Exercise, body["id"])
        assert stored is not None
        assert stored.transcript.startswith("The first thing I noticed")
        assert stored.play_limit == 2
        assert stored.generation_meta["audio_source"] == "user_upload"
        assert stored.status == "VALIDATED"
        assert resolve_audio_file(stored.audio_ref) is not None


def test_creates_a_task_without_audio_using_synthesis(client, audio_dir):
    response = _create(client, FakeProvider())

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["audio_mode"] == "SYNTHESISED"
    assert body["script"], "synthesised playback needs the script"
    assert body["custom"] is True


def test_prompt_includes_the_transcript_and_item_budget(client, audio_dir):
    provider = FakeProvider()
    _create(client, provider)

    prompt = provider.prompts[0]
    assert "The first thing I noticed" in prompt
    assert "Number of items: 6" in prompt
    assert "Item type: MULTIPLE_CHOICE" in prompt
    assert "Exam part: 3" in prompt


def test_rejects_a_transcript_that_is_too_short(client, audio_dir):
    response = _create(client, FakeProvider(), transcript="Too short to test anything.")

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "transcript_too_short"


def test_rejects_invalid_parameters(client, audio_dir):
    assert _create(client, FakeProvider(), part=9).json()["detail"]["code"] == "invalid_part"
    assert (
        _create(client, FakeProvider(), item_count=99).json()["detail"]["code"]
        == "item_count_mismatch"
    )
    assert (
        _create(client, FakeProvider(), play_limit=0).json()["detail"]["code"]
        == "invalid_play_limit"
    )
    assert (
        _create(client, FakeProvider(), exercise_type="OPEN_CLOZE").json()["detail"]["code"]
        == "type_part_mismatch"
    )


def test_matching_part_is_refused_because_it_cannot_be_rendered(client, audio_dir):
    response = _create(client, FakeProvider(), part=4)

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "format_not_generatable"
    assert "multiple matching" in detail["message"].lower()


def test_exercise_type_and_item_count_are_derived_from_the_part(client, audio_dir):
    created = _create(client, FakeProvider(), part=2)

    assert created.status_code == 201, created.text
    body = created.json()
    assert body["exercise_type"] == "OPEN_CLOZE"
    assert len(body["items"]) == 8, "C1 part 2 has 8 items"


def test_rejects_unsupported_audio_format(client, audio_dir):
    response = _create(client, FakeProvider(), audio=AUDIO, audio_name="notes.txt")

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "unsupported_audio"


def test_save_audio_rejects_a_missing_extension(audio_dir):
    from app.services import custom_listening

    with pytest.raises(custom_listening.CustomListeningError) as error:
        custom_listening.save_audio(b"data", None)
    assert error.value.code == "unsupported_audio"


def test_rejects_audio_over_the_size_limit(audio_dir):
    from app.services import custom_listening

    with pytest.raises(custom_listening.CustomListeningError) as error:
        custom_listening.save_audio(b"x" * (custom_listening.MAX_AUDIO_BYTES + 1), "a.mp3")
    assert error.value.code == "audio_too_large"


def test_provider_without_json_support_is_reported(client, audio_dir):
    response = _create(client, NoJsonProvider())

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "provider_unsupported"
    assert "deepseek" in response.json()["detail"]["message"].lower()


def test_provider_failure_is_reported_without_creating_a_task(client, audio_dir):
    provider = FakeProvider(error=ExerciseGenerationUnavailable("rate limited"))
    response = _create(client, provider)

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "provider_error"


def test_invalid_items_are_stored_as_rejected_and_not_returned(client, audio_dir):
    broken = {
        "title": "Broken",
        "instructions": "Listen and answer.",
        "topics": [],
        "items": [
            {
                "prompt": f"Question {index} about the speaker?",
                "options": ["Noise", "Size"],
                "answer": "Weather",  # not one of the options
                "explanation": "Explains nothing useful at all here.",
            }
            for index in range(1, 7)
        ],
    }
    response = _create(client, FakeProvider(payload=broken))

    # A model that produces unusable items is a provider failure, not a bad
    # request, so the status is 503 while the row stays for traceability.
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "validation_failed"

    from app.db import SessionLocal

    with SessionLocal() as db:
        rejected = db.scalars(select(Exercise).where(Exercise.title == "Broken")).all()
        assert rejected, "a rejected generation must stay for traceability"
        assert rejected[0].status == "REJECTED"


def test_open_cloze_items_use_accepted_answers(client, audio_dir):
    payload = {
        "title": "City nights",
        "instructions": "Complete the notes.",
        "topics": [],
        "items": [
            {
                "prompt": f"Note {index}: the loudest thing in her village was a ____.",
                "answers": ["tractor"],
                "explanation": "She compares the city with a village where a tractor was loudest.",
            }
            for index in range(1, 9)
        ],
    }
    response = _create(client, FakeProvider(payload=payload), part=2)

    assert response.status_code == 201, response.text
    detail = client.get(f"/api/listening/tasks/{response.json()['id']}").json()
    assert detail["exercise_type"] == "OPEN_CLOZE"
    assert detail["items"][0]["options"] == []


def test_short_model_output_is_refused_rather_than_published(client, audio_dir):
    response = _create(client, FakeProvider(count=3), part=3)

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "item_count_mismatch"
    assert "6" in detail["message"]


def test_topics_fall_back_when_the_model_invents_them(client, audio_dir):
    payload = {
        "title": "Fallback topics",
        "instructions": "Listen and answer.",
        "topics": ["NOT_A_REAL_TOPIC"],
        "items": [_mc_item(f"Question {index}?") for index in range(1, 7)],
    }
    response = _create(client, FakeProvider(payload=payload))

    assert response.status_code == 201, response.text

    from app.db import SessionLocal

    with SessionLocal() as db:
        stored = db.get(Exercise, response.json()["id"])
        assert stored.topic_ids, "the validator needs at least one topic"
        assert all(topic != "NOT_A_REAL_TOPIC" for topic in stored.topic_ids)
        assert stored.generation_meta["topic_fallback"] is True


def test_custom_task_appears_in_the_level_list(client, audio_dir):
    created = _create(client, FakeProvider()).json()

    listed = client.get("/api/listening/tasks", params={"level": "C1"}).json()
    ids = [entry["id"] for entry in listed]
    assert created["id"] in ids


def test_deleting_a_custom_task_removes_the_audio_file(client, audio_dir):
    created = _create(client, FakeProvider(), audio=AUDIO).json()

    with SessionLocal() as db:
        stored = db.get(Exercise, created["id"])
        audio_name = stored.audio_ref
        assert audio_name and (audio_dir / audio_name).exists()

    response = client.delete(f"/api/listening/tasks/{created['id']}")
    assert response.status_code == 204

    assert not (audio_dir / audio_name).exists()
    with SessionLocal() as db:
        assert db.get(Exercise, created["id"]) is None


def test_curated_tasks_cannot_be_deleted(client):
    listed = client.get("/api/listening/tasks", params={"level": "C1"}).json()
    curated = next(entry for entry in listed if entry["id"].startswith("curated-"))

    response = client.delete(f"/api/listening/tasks/{curated['id']}")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "not_custom"


def test_task_with_attempts_is_kept(client, audio_dir):
    created = _create(client, FakeProvider()).json()
    detail = client.get(f"/api/listening/tasks/{created['id']}").json()
    answers = [{"item_id": item["id"], "answer": "Its noise"} for item in detail["items"]]
    assert (
        client.post(
            "/api/attempts", json={"exercise_id": created["id"], "answers": answers}
        ).status_code
        == 200
    )

    response = client.delete(f"/api/listening/tasks/{created['id']}")
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "has_attempts"

    with SessionLocal() as db:
        assert db.get(Exercise, created["id"]) is not None


def test_deleting_a_missing_task_returns_404(client):
    response = client.delete("/api/listening/tasks/does-not-exist")
    assert response.status_code == 404


def test_play_metering_works_for_custom_tasks(client, audio_dir):
    created = _create(client, FakeProvider(), audio=AUDIO).json()

    first = client.post(f"/api/listening/tasks/{created['id']}/play")
    assert first.status_code == 200
    token = first.json()["token"]
    assert token

    stream = client.get(
        f"/api/listening/tasks/{created['id']}/audio", params={"token": token}
    )
    assert stream.status_code == 200
    assert stream.content == AUDIO

    with SessionLocal() as db:
        plays = db.scalars(
            select(ListeningPlay).where(ListeningPlay.exercise_id == created["id"])
        ).all()
        assert len(plays) == 1
