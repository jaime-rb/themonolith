"""Recorded listening audio: file resolution, play metering and streaming.

No network and no real recordings: tests write a tiny fake `mp3` into a
temporary audio directory and point the settings at it.
"""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.engines.knowledge.audio_files import audio_media_type, resolve_audio_file
from app.models import Exercise, ListeningPlay

AUDIO_BYTES = b"ID3\x04\x00\x00\x00\x00\x00\x00" + bytes(range(256)) * 4


def _cleanup_plays(exercise_id: str) -> None:
    with SessionLocal() as db:
        for play in db.scalars(
            select(ListeningPlay).where(ListeningPlay.exercise_id == exercise_id)
        ).all():
            db.delete(play)
        db.commit()


@pytest.fixture()
def recorded_task(tmp_path, monkeypatch):
    """A C1 listening task whose audio file really exists on disk."""

    settings = get_settings()
    monkeypatch.setattr(settings, "listening_audio_dir", tmp_path)
    (tmp_path / "c1-test.mp3").write_bytes(AUDIO_BYTES)

    with SessionLocal() as db:
        exercise = db.scalar(
            select(Exercise).where(
                Exercise.skill == "LISTENING",
                Exercise.level_code == "C1",
            )
        )
        assert exercise is not None, "the C1 catalogue should expose listening tasks"

        original = (exercise.audio_ref, exercise.audio_mode, exercise.play_limit)
        exercise.audio_ref = "c1-test.mp3"
        exercise.audio_mode = "RECORDED"
        exercise.play_limit = 2
        db.commit()
        exercise_id = exercise.id

    yield exercise_id

    with SessionLocal() as db:
        exercise = db.get(Exercise, exercise_id)
        exercise.audio_ref, exercise.audio_mode, exercise.play_limit = original
        db.commit()
    _cleanup_plays(exercise_id)


def _play(client, exercise_id: str):
    return client.post(f"/api/listening/tasks/{exercise_id}/play")


def test_resolver_refuses_paths_outside_the_audio_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "listening_audio_dir", tmp_path)
    (tmp_path / "ok.mp3").write_bytes(b"x")
    (tmp_path.parent / "secret.mp3").write_bytes(b"x")

    assert resolve_audio_file("ok.mp3") is not None
    assert resolve_audio_file("../secret.mp3") is None
    assert resolve_audio_file("/etc/passwd") is None
    assert resolve_audio_file("sub/ok.mp3") is None
    assert resolve_audio_file("ok.txt") is None
    assert resolve_audio_file("") is None
    assert resolve_audio_file(None) is None
    assert resolve_audio_file(".hidden.mp3") is None


def test_media_type_is_guessed_from_the_extension(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "listening_audio_dir", tmp_path)
    (tmp_path / "a.mp3").write_bytes(b"x")
    (tmp_path / "b.ogg").write_bytes(b"x")

    assert audio_media_type(tmp_path / "a.mp3") == "audio/mpeg"
    assert audio_media_type(tmp_path / "b.ogg") == "audio/ogg"


def test_task_reports_recorded_audio_and_withholds_the_script(client, recorded_task):
    _cleanup_plays(recorded_task)
    detail = client.get(f"/api/listening/tasks/{recorded_task}").json()

    assert detail["audio_mode"] == "RECORDED"
    assert detail["audio_available"] is True
    assert detail["script"] is None
    assert detail["transcript"] is None
    assert detail["play_limit"] == 2
    assert detail["plays_left"] == 2


def test_play_returns_a_token_and_counts_down(client, recorded_task):
    _cleanup_plays(recorded_task)
    first = _play(client, recorded_task)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["token"]
    assert body["expires_in"] > 0
    assert body["plays_used"] == 1
    assert body["plays_left"] == 1
    assert body["enforced"] is True


def test_play_limit_is_enforced_by_the_server(client, recorded_task, isolated_client):
    _cleanup_plays(recorded_task)
    assert _play(client, recorded_task).status_code == 200
    assert _play(client, recorded_task).status_code == 200

    blocked = _play(client, recorded_task)
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "play_limit_reached"

    # Another profile has its own allowance: the limit is per learner.
    assert _play(isolated_client, recorded_task).status_code == 200


def test_audio_requires_a_token(client, recorded_task):
    missing = client.get(f"/api/listening/tasks/{recorded_task}/audio")
    assert missing.status_code == 403
    assert missing.json()["detail"]["code"] == "missing_token"

    forged = client.get(
        f"/api/listening/tasks/{recorded_task}/audio", params={"token": "9999999999.deadbeef"}
    )
    assert forged.status_code == 403
    assert forged.json()["detail"]["code"] == "invalid_token"


def test_audio_token_streams_the_file_with_range_support(client, recorded_task):
    _cleanup_plays(recorded_task)
    token = _play(client, recorded_task).json()["token"]

    full = client.get(f"/api/listening/tasks/{recorded_task}/audio", params={"token": token})
    assert full.status_code == 200
    assert full.headers["content-type"].startswith("audio/")
    assert full.headers["cache-control"] == "no-store"
    assert full.content == AUDIO_BYTES

    partial = client.get(
        f"/api/listening/tasks/{recorded_task}/audio",
        params={"token": token},
        headers={"Range": "bytes=0-99"},
    )
    assert partial.status_code == 206
    assert partial.headers["content-range"] == f"bytes 0-99/{len(AUDIO_BYTES)}"
    assert partial.content == AUDIO_BYTES[:100]


def test_token_is_bound_to_the_profile(client, recorded_task, other_profile_client):
    _cleanup_plays(recorded_task)
    token = _play(client, recorded_task).json()["token"]

    stolen = other_profile_client.get(
        f"/api/listening/tasks/{recorded_task}/audio", params={"token": token}
    )
    assert stolen.status_code == 403
    assert stolen.json()["detail"]["code"] == "invalid_token"


def test_expired_token_is_rejected(client, recorded_task, monkeypatch):
    """A correctly signed token is still refused once its window has passed."""

    from app.api.deps import get_signer
    from app.services import listening_audio
    from app.services.listening_audio import ListeningPlaybackError, issue_token, verify_token

    profile_id = client.get("/api/profiles/me").json()["profile"]["id"]
    monkeypatch.setattr(listening_audio, "PLAY_TOKEN_TTL_SECONDS", -10)
    stale, _ = issue_token(get_signer(), profile_id, recorded_task)

    with pytest.raises(ListeningPlaybackError) as error:
        verify_token(get_signer(), stale, profile_id, recorded_task)
    assert error.value.code == "expired_token"

    # Same signature, current window: accepted.
    monkeypatch.setattr(listening_audio, "PLAY_TOKEN_TTL_SECONDS", 300)
    fresh, _ = issue_token(get_signer(), profile_id, recorded_task)
    verify_token(get_signer(), fresh, profile_id, recorded_task)

    # The token is bound to one exercise and one profile.
    with pytest.raises(ListeningPlaybackError):
        verify_token(get_signer(), fresh, profile_id, "some-other-task")
    with pytest.raises(ListeningPlaybackError):
        verify_token(get_signer(), fresh, profile_id + 1, recorded_task)


def test_practice_mode_grants_replays_without_consuming_the_limit(client, recorded_task):
    _cleanup_plays(recorded_task)
    assert _play(client, recorded_task).status_code == 200
    assert _play(client, recorded_task).status_code == 200
    assert _play(client, recorded_task).status_code == 409

    relaxed = client.post(f"/api/listening/tasks/{recorded_task}/play", params={"practice": "true"})
    assert relaxed.status_code == 200
    body = relaxed.json()
    assert body["token"]
    assert body["enforced"] is False
    assert body["practice"] is True
    assert body["plays_used"] == 2, "practice mode must not count a play"

    stream = client.get(
        f"/api/listening/tasks/{recorded_task}/audio", params={"token": body["token"]}
    )
    assert stream.status_code == 200


def test_after_submitting_the_limit_is_lifted(client, recorded_task, isolated_client):
    _cleanup_plays(recorded_task)
    token = _play(isolated_client, recorded_task).json()["token"]
    detail = isolated_client.get(f"/api/listening/tasks/{recorded_task}").json()

    answers = [
        {"item_id": item["id"], "answer": (item["options"] or ["x"])[0]}
        for item in detail["items"]
    ]
    submitted = isolated_client.post(
        "/api/attempts", json={"exercise_id": recorded_task, "answers": answers}
    )
    assert submitted.status_code == 200, submitted.text

    after = isolated_client.get(f"/api/listening/tasks/{recorded_task}").json()
    assert after["playback_unlimited"] is True
    assert after["plays_left"] is None
    assert after["transcript"]

    # Tokens remain valid for replaying once the attempt exists.
    replay = isolated_client.get(
        f"/api/listening/tasks/{recorded_task}/audio", params={"token": token}
    )
    assert replay.status_code == 200


def test_declared_but_missing_audio_falls_back_to_synthesis(client, tmp_path, monkeypatch):
    """A catalogue reference with no file must not advertise a dead player."""

    monkeypatch.setattr(get_settings(), "listening_audio_dir", tmp_path)

    with SessionLocal() as db:
        exercise = db.scalar(
            select(Exercise).where(
                Exercise.skill == "LISTENING", Exercise.level_code == "B1"
            )
        )
        assert exercise is not None
        original = (exercise.audio_ref, exercise.audio_mode)
        exercise.audio_ref = "never-shipped.mp3"
        exercise.audio_mode = "RECORDED"
        db.commit()
        exercise_id = exercise.id

    try:
        detail = client.get(f"/api/listening/tasks/{exercise_id}").json()
        assert detail["audio_mode"] == "SYNTHESISED"
        assert detail["audio_available"] is False
        assert detail["script"], "synthesised playback still needs the script"
    finally:
        with SessionLocal() as db:
            exercise = db.get(Exercise, exercise_id)
            exercise.audio_ref, exercise.audio_mode = original
            db.commit()
