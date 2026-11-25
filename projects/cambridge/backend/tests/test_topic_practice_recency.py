"""The practice list reports when each topic was last practised.

The screen says "hace 3 días" and orders never-practised topics first, so the
timestamp has to come with the list. These tests cover the API half; the ordering
and the wording live in the browser.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Exercise


def _answers_from_key(exercise_id: str) -> list[dict[str, str]]:
    with SessionLocal() as db:
        exercise = db.get(Exercise, exercise_id)
        return [
            {"item_id": item.id, "answer": item.answer_key.accepted_answers[0]}
            for item in exercise.items
        ]


def test_every_topic_reports_the_field(client: TestClient):
    """The field is always present, even for a topic nobody has touched.

    A missing key would make the browser render ``undefined``, so the schema
    defaults it to null rather than omitting it.
    """

    topics = client.get("/api/topics", params={"level": "B1"}).json()

    assert topics
    assert all("last_practised_at" in topic for topic in topics)
    assert any(topic["last_practised_at"] is None for topic in topics), (
        "a fresh profile cannot have practised every single topic"
    )


def test_practising_a_topic_sets_its_timestamp(client: TestClient):
    generated = client.post(
        "/api/exercises/generate",
        json={"level": "B1", "topic_id": "PAST_PERFECT", "exercise_type": "MULTIPLE_CHOICE"},
    )
    assert generated.status_code == 200, generated.text
    exercise = generated.json()

    submitted = client.post(
        "/api/attempts",
        json={"exercise_id": exercise["id"], "answers": _answers_from_key(exercise["id"])},
    )
    assert submitted.status_code == 200, submitted.text

    topics = client.get("/api/topics", params={"level": "B1"}).json()
    practised = next(topic for topic in topics if topic["id"] == "PAST_PERFECT")

    assert practised["last_practised_at"] is not None
    # The learner who just answered is the one the timestamp belongs to, so it
    # has to be near now, not the seeded import date.
    assert practised["last_practised_at"][:4] >= "2024"


def test_the_timestamp_carries_its_timezone(client: TestClient):
    """A naive timestamp is silently misread by the browser.

    SQLite stores datetimes without a zone, and ``new Date("…T22:39:04")`` in the
    browser means 22:39 *local*. In a UTC+1 zone that turned "hace un momento"
    into "hace una hora", so the API has to say which zone it means.
    """

    generated = client.post(
        "/api/exercises/generate",
        json={"level": "B1", "topic_id": "PAST_PERFECT", "exercise_type": "MULTIPLE_CHOICE"},
    )
    assert generated.status_code == 200, generated.text
    exercise = generated.json()
    client.post(
        "/api/attempts",
        json={"exercise_id": exercise["id"], "answers": _answers_from_key(exercise["id"])},
    )

    topics = client.get("/api/topics", params={"level": "B1"}).json()
    stamp = next(row for row in topics if row["id"] == "PAST_PERFECT")["last_practised_at"]

    assert stamp is not None
    assert stamp.endswith(("Z", "+00:00")), f"timestamp has no zone: {stamp}"


def test_the_timestamp_is_per_profile(client: TestClient, other_profile_client: TestClient):
    """Another learner's practice must not show up in this profile's list.

    The two clients keep separate cookies, so one answering a topic cannot make
    it look practised on the other's screen.
    """

    generated = client.post(
        "/api/exercises/generate",
        json={"level": "B1", "topic_id": "PAST_PERFECT", "exercise_type": "MULTIPLE_CHOICE"},
    )
    assert generated.status_code == 200, generated.text
    exercise = generated.json()
    client.post(
        "/api/attempts",
        json={"exercise_id": exercise["id"], "answers": _answers_from_key(exercise["id"])},
    )

    theirs = other_profile_client.get("/api/topics", params={"level": "B1"}).json()
    topic = next(row for row in theirs if row["id"] == "PAST_PERFECT")

    assert topic["last_practised_at"] is None, "progress must not leak between profiles"
