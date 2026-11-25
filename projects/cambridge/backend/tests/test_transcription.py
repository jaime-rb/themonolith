"""Transcription queue: enqueueing, claiming, retries and the worker.

The Whisper engine is replaced by a fake, so the suite never downloads model
weights and never depends on audio decoding. One test exercises the real engine
only when the model is already cached, and is skipped otherwise.
"""

from __future__ import annotations

import threading

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.models import TranscriptionJob
from app.services import transcription
from app.services.transcription import TranscriptionError
from app.services.whisper_engine import (
    TranscriptResult,
    TranscriptSegment,
    TranscriptionUnavailable,
    WhisperEngine,
)

AUDIO = b"RIFF" + bytes(2000)


class FakeEngine:
    name = "fake-whisper"
    model_size = "tiny"
    device = "cpu"

    def __init__(self, *, text: str | None = None, error: Exception | None = None) -> None:
        self.text = text or "This is a transcribed sentence about a city and its noise. " * 12
        self.error = error
        self.calls: list[str] = []
        self.progress: list[float] = []

    def transcribe(self, path, *, language=None, on_progress=None) -> TranscriptResult:
        self.calls.append(str(path))
        if self.error is not None:
            raise self.error
        if on_progress is not None:
            on_progress(0.5)
            on_progress(0.99)
        return TranscriptResult(
            text=self.text.strip(),
            language=language or "en",
            duration_seconds=42.0,
            segments=[
                TranscriptSegment(start=0.0, end=10.0, text="This is a transcribed sentence"),
                TranscriptSegment(start=10.0, end=20.0, text="about a city and its noise."),
            ],
        )

    def info(self) -> dict:
        return {"engine": self.name, "model_size": self.model_size, "loaded": True}


@pytest.fixture()
def audio_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "listening_audio_dir", tmp_path)
    return tmp_path


@pytest.fixture(autouse=True)
def clean_jobs():
    yield
    with SessionLocal() as db:
        for job in db.scalars(select(TranscriptionJob)).all():
            db.delete(job)
        db.commit()


def _profile_id(client) -> int:
    return client.get("/api/profiles/me").json()["profile"]["id"]


def _enqueue(client, **overrides):
    from app.services import transcription as service

    options = {"data": AUDIO, "filename": "talk.wav", "language": None}
    options.update(overrides)
    with SessionLocal() as db:
        return service.enqueue(db, _user(db, _profile_id(client)), **options)


def _user(db, profile_id: int):
    from app.models import User

    return db.get(User, profile_id)


def test_enqueue_creates_a_pending_job_and_stores_the_audio(client, audio_dir):
    job = _enqueue(client)

    assert job.status == "PENDING"
    assert job.progress == 0.0
    assert job.attempts == 0
    assert (audio_dir / job.audio_ref).is_file()
    assert job.original_name == "talk.wav"


def test_upload_endpoint_returns_the_queue_position(client, audio_dir):
    response = client.post(
        "/api/listening/transcriptions",
        files={"audio": ("lecture.mp3", b"ID3" + bytes(500), "audio/mpeg")},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "PENDING"
    assert body["ready_for_generation"] is False
    assert body["transcript"] is None


def test_upload_rejects_unsupported_formats_and_empty_files(client, audio_dir):
    bad = client.post(
        "/api/listening/transcriptions",
        files={"audio": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad.status_code == 400
    assert bad.json()["detail"]["code"] == "unsupported_audio"

    empty = client.post(
        "/api/listening/transcriptions",
        files={"audio": ("silence.mp3", b"", "audio/mpeg")},
    )
    assert empty.status_code == 400
    assert empty.json()["detail"]["code"] == "empty_upload"


def test_unsupported_language_is_refused(client, audio_dir):
    response = client.post(
        "/api/listening/transcriptions",
        files={"audio": ("talk.mp3", b"ID3", "audio/mpeg")},
        data={"language": "zz"},
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "unsupported_language"


def test_claiming_is_atomic_and_fifo(client, audio_dir):
    first = _enqueue(client, filename="one.mp3")
    second = _enqueue(client, filename="two.mp3")

    with SessionLocal() as db:
        claimed = transcription.claim_next(db)
        assert claimed is not None
        assert claimed.id == first.id
        assert claimed.status == "RUNNING"
        assert claimed.attempts == 1

        # A second claim must skip the running job, not take it again.
        next_claim = transcription.claim_next(db)
        assert next_claim is not None and next_claim.id == second.id

        assert transcription.claim_next(db) is None


def test_run_job_stores_the_transcript_and_segments(client, audio_dir):
    _enqueue(client)
    engine = FakeEngine()

    with SessionLocal() as db:
        claimed = transcription.claim_next(db)
        finished = transcription.run_job(db, claimed, engine=engine)

    assert finished.status == "READY"
    assert finished.progress == 1.0
    assert finished.language == "en"
    assert finished.duration_seconds == 42.0
    assert len(finished.segments) == 2
    assert len(finished.transcript.split()) > 80
    assert finished.finished_at is not None


def test_failure_is_stored_not_raised(client, audio_dir):
    _enqueue(client)
    engine = FakeEngine(error=TranscriptionUnavailable("disk on fire", code="transcription_failed"))

    with SessionLocal() as db:
        claimed = transcription.claim_next(db)
        failed = transcription.run_job(db, claimed, engine=engine)

    assert failed.status == "FAILED"
    assert "disk on fire" in (failed.error or "")
    assert failed.progress == 0.0


def test_retry_puts_a_failed_job_back_in_the_queue(client, audio_dir):
    job = _enqueue(client)
    with SessionLocal() as db:
        claimed = transcription.claim_next(db)
        transcription.run_job(db, claimed, engine=FakeEngine(error=TranscriptionUnavailable("boom")))
        retried = transcription.retry(db, job.user_id, job.id)
        assert retried.status == "PENDING"
        assert retried.error is None
        assert retried.progress == 0.0


def test_retry_refuses_a_job_that_is_not_failed(client, audio_dir):
    job = _enqueue(client)
    with SessionLocal() as db:
        with pytest.raises(TranscriptionError) as error:
            transcription.retry(db, job.user_id, job.id)
    assert error.value.code == "not_retryable"


def test_stale_running_jobs_return_to_the_queue(client, audio_dir):
    _enqueue(client)
    with SessionLocal() as db:
        transcription.claim_next(db)
        requeued = transcription.requeue_stale(db)
        assert requeued == 1
        job = db.scalar(select(TranscriptionJob))
        assert job.status == "PENDING"


def test_generation_is_a_separate_action_that_needs_a_ready_job(client, audio_dir):
    job = _enqueue(client)

    blocked = client.post(
        f"/api/listening/transcriptions/{job.id}/generate",
        data={"level": "C1", "part": 3},
    )
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "not_ready"


def test_generate_from_transcription_uses_the_stored_audio(client, audio_dir, monkeypatch):
    from app.services import custom_listening

    job = _enqueue(client)
    with SessionLocal() as db:
        claimed = transcription.claim_next(db)
        transcription.run_job(db, claimed, engine=FakeEngine())

    class FakeProvider:
        name = "fake"
        model = "fake-model"

        def complete_json(self, prompt, *, system=None):
            return {
                "title": "City noise",
                "instructions": "Listen and choose.",
                "topics": [],
                "items": [
                    {
                        "prompt": f"Question {index}?",
                        "options": ["A", "B", "C", "D"],
                        "answer": "A",
                        "explanation": "Because the transcript says so.",
                    }
                    for index in range(1, 7)
                ],
            }

    monkeypatch.setattr(custom_listening, "get_provider", lambda settings: FakeProvider())

    response = client.post(
        f"/api/listening/transcriptions/{job.id}/generate",
        data={"level": "C1", "part": 3},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["exercise_type"] == "MULTIPLE_CHOICE"
    assert len(body["items"]) == 6
    assert body["audio_mode"] == "RECORDED", "the uploaded file is reused"

    with SessionLocal() as db:
        stored = db.get(TranscriptionJob, job.id)
        assert stored.status == "READY"


def test_editing_the_transcript_marks_it_as_edited(client, audio_dir):
    job = _enqueue(client)
    with SessionLocal() as db:
        claimed = transcription.claim_next(db)
        transcription.run_job(db, claimed, engine=FakeEngine())

    response = client.patch(
        f"/api/listening/transcriptions/{job.id}",
        data={"transcript": "A corrected transcript with enough words to be usable. " * 10},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["edited"] is True
    assert body["transcript"].startswith("A corrected transcript")


def test_transcript_cannot_be_edited_before_it_exists(client, audio_dir):
    job = _enqueue(client)
    response = client.patch(
        f"/api/listening/transcriptions/{job.id}", data={"transcript": "too early"}
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "not_ready"


def test_jobs_are_scoped_to_the_profile(client, audio_dir, other_profile_client):
    job = _enqueue(client)

    assert other_profile_client.get(f"/api/listening/transcriptions/{job.id}").status_code == 404
    listed = other_profile_client.get("/api/listening/transcriptions").json()
    assert all(entry["id"] != job.id for entry in listed)


def test_delete_removes_the_job_and_the_audio(client, audio_dir):
    job = _enqueue(client)
    reference = job.audio_ref
    assert (audio_dir / reference).is_file()

    response = client.delete(f"/api/listening/transcriptions/{job.id}")
    assert response.status_code == 204
    assert not (audio_dir / reference).exists()


def test_info_endpoint_reports_the_engine_without_loading_it(client):
    body = client.get("/api/listening/transcription/info").json()

    assert body["engine"] == "faster-whisper"
    assert body["enabled"] is True
    assert body["worker"] == "off", "tests run with the inline worker disabled"
    assert "min_transcript_words" in body
    assert body["pending_jobs"] >= 0


def test_health_reports_transcription_settings(client):
    body = client.get("/api/health").json()
    assert body["transcription"]["engine"] == "faster-whisper"
    assert body["transcription"]["worker"] == "off"


def test_worker_processes_the_queue_until_empty(client, audio_dir):
    from app import worker

    _enqueue(client)
    _enqueue(client, filename="second.mp3")
    engine = FakeEngine()

    first = worker.run_once(engine=engine)
    second = worker.run_once(engine=engine)
    third = worker.run_once(engine=engine)

    assert (first, second, third) == (True, True, False)
    with SessionLocal() as db:
        statuses = [job.status for job in db.scalars(select(TranscriptionJob)).all()]
    assert statuses == ["READY", "READY"]


def test_worker_stops_when_asked(client, audio_dir):
    from app import worker

    stop = threading.Event()
    stop.set()
    threads_before = threading.active_count()
    worker.run_forever(interval=0.01, engine=FakeEngine(), stop_event=stop)
    assert threading.active_count() <= threads_before + 1


def test_real_engine_is_used_when_weights_are_already_cached(tmp_path):
    """Optional smoke test: runs only if the tiny model is already downloaded."""

    engine = WhisperEngine(model_size="tiny", device="cpu", compute_type="int8")
    try:
        engine.warm_up()
    except TranscriptionUnavailable:
        pytest.skip("the tiny Whisper model is not cached on this machine")
    assert engine.info()["loaded"] is True
