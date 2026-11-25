from __future__ import annotations

from fastapi.testclient import TestClient

from app.constants import LEVEL_CODES
from app.db import SessionLocal
from app.models import Exercise


def _answers_from_key(exercise_id: str) -> list[dict[str, str]]:
    with SessionLocal() as db:
        exercise = db.get(Exercise, exercise_id)
        return [
            {"item_id": item.id, "answer": item.answer_key.accepted_answers[0]}
            for item in exercise.items
        ]


def test_health_and_catalogue(client: TestClient):
    health = client.get("/api/health")
    assert health.status_code == 200
    # 87 English topics + 25 Norwegian seed topics.
    assert health.json()["counts"]["topics"] == 112

    levels = client.get("/api/levels").json()
    # Both languages are seeded; English keeps its bare CEFR keys and Norwegian
    # is prefixed, so neither collides with the other.
    assert {level["code"] for level in levels} == set(LEVEL_CODES)
    # English keeps its bare CEFR keys, including A1: the A1 grammar guide ships
    # with the app even though Cambridge sells no A1 exam.
    assert {level["code"] for level in levels if level["language"] == "en"} == {
        "A1",
        "A2",
        "B1",
        "B2",
        "C1",
        "C2",
    }
    assert {level["code"] for level in levels if level["language"] == "no"} == {
        "NO:A1",
        "NO:A2",
        "NO:B1",
        "NO:B2",
        "NO:C1",
    }

    topics = client.get("/api/topics", params={"level": "B1"}).json()
    assert topics
    assert all("B1" in topic["levels"] for topic in topics)

    topic = client.get("/api/topics/PAST_PERFECT")
    assert topic.status_code == 200
    assert topic.json()["name"] == "Past Perfect"
    assert "B1" in topic.json()["level_requirements"]


def test_full_practice_cycle(client: TestClient):
    generated = client.post(
        "/api/exercises/generate",
        json={"level": "B1", "topic_id": "PAST_PERFECT", "exercise_type": "MULTIPLE_CHOICE"},
    )
    assert generated.status_code == 200, generated.text
    exercise = generated.json()
    assert exercise["status"] == "VALIDATED"
    assert exercise["topic_ids"] if "topic_ids" in exercise else exercise["topics"]
    assert len(exercise["items"]) == 5
    assert "answer_key" not in exercise["items"][0]

    wrong_answers = [{"item_id": item["id"], "answer": "not the answer"} for item in exercise["items"]]
    wrong = client.post(
        "/api/attempts", json={"exercise_id": exercise["id"], "answers": wrong_answers}
    )
    assert wrong.status_code == 200, wrong.text
    assert wrong.json()["percentage"] == 0.0

    history = client.get("/api/attempts", params={"level": "B1"}).json()
    assert any(row["exercise_id"] == exercise["id"] for row in history)

    errors = client.get("/api/errors", params={"level": "B1"}).json()
    assert any(row["exercise_id"] == exercise["id"] for row in errors)

    progress_after_wrong = {
        row["topic_id"]: row
        for row in client.get("/api/progress/topics", params={"level": "B1"}).json()
    }
    assert "PAST_PERFECT" in progress_after_wrong
    mastery_before = progress_after_wrong["PAST_PERFECT"]["mastery"]

    correct_answers = _answers_from_key(exercise["id"])
    correct = client.post(
        "/api/attempts", json={"exercise_id": exercise["id"], "answers": correct_answers}
    )
    assert correct.status_code == 200, correct.text
    assert correct.json()["percentage"] == 100.0
    assert all(result["explanation"] for result in correct.json()["results"])

    progress_after_correct = {
        row["topic_id"]: row
        for row in client.get("/api/progress/topics", params={"level": "B1"}).json()
    }
    assert progress_after_correct["PAST_PERFECT"]["mastery"] > mastery_before

    dashboard = client.get("/api/progress/summary", params={"level": "B1"}).json()
    assert dashboard["totals"]["attempts"] >= 10
    assert dashboard["recent_activities"], "the dashboard lists what was practised"
    # One row per exercise, with the share that was right: the list used to show
    # one row per answer, so a six-item exercise filled it on its own.
    first = dashboard["recent_activities"][0]
    assert first["total"] >= 1
    assert 0.0 <= first["accuracy"] <= 1.0
    assert len(dashboard["recent_activities"]) < dashboard["totals"]["attempts"]
    assert dashboard["recommendations"]


def test_key_word_transformation_accepts_normalised_answer(client: TestClient):
    generated = client.post(
        "/api/exercises/generate",
        json={
            "level": "C1",
            "topic_id": "INVERSION",
            "exercise_type": "KEY_WORD_TRANSFORMATION",
        },
    )
    assert generated.status_code == 200, generated.text
    exercise = generated.json()

    answers = _answers_from_key(exercise["id"])
    answers = [
        {"item_id": answer["item_id"], "answer": f"  {answer['answer'].upper()}.  "}
        for answer in answers
    ]
    result = client.post("/api/attempts", json={"exercise_id": exercise["id"], "answers": answers})
    assert result.status_code == 200
    assert result.json()["percentage"] == 100.0


def test_generation_falls_back_to_available_format(client: TestClient):
    response = client.post(
        "/api/exercises/generate", json={"level": "C1", "topic_id": "PASSIVE_VOICE"}
    )
    assert response.status_code == 200, response.text
    exercise = response.json()
    assert "PASSIVE_VOICE" in exercise["topics"]
    assert exercise["exercise_type"] == "KEY_WORD_TRANSFORMATION"


def test_recommendations_only_include_practicable_topics(client: TestClient):
    recommendations = client.get(
        "/api/progress/recommendations", params={"level": "B1"}
    ).json()
    assert recommendations
    covered = set(client.get("/api/catalog/coverage/B1").json()["topics"])
    assert {item["topic_id"] for item in recommendations} <= covered


def test_generation_rejects_topic_outside_level(client: TestClient):
    response = client.post(
        "/api/exercises/generate", json={"level": "B1", "topic_id": "INVERSION"}
    )
    assert response.status_code == 400


def test_stub_reports_uncovered_topic(client: TestClient):
    response = client.post(
        "/api/exercises/generate", json={"level": "B1", "topic_id": "REPORTED_SPEECH"}
    )
    assert response.status_code == 503
    detail = response.json()["detail"]
    assert detail["available_topics"]


def test_catalog_import_is_idempotent(client: TestClient):
    response = client.post("/api/catalog/import")
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["topics_created"] == 0
    # 87 English topics + 25 Norwegian seed topics.
    assert report["topics_updated"] == 112
    assert report["objectives"] == 60
    assert report["errors"] == []


def test_attempt_validation_errors(client: TestClient):
    generated = client.post(
        "/api/exercises/generate", json={"level": "B1", "topic_id": "PAST_PERFECT"}
    ).json()
    missing = client.post(
        "/api/attempts", json={"exercise_id": generated["id"], "answers": []}
    )
    assert missing.status_code == 422

    unknown_item = client.post(
        "/api/attempts",
        json={
            "exercise_id": generated["id"],
            "answers": [{"item_id": "does-not-exist", "answer": "x"}],
        },
    )
    assert unknown_item.status_code == 422


def test_session_lifecycle(client: TestClient):
    created = client.post("/api/sessions", json={"mode": "TOPIC", "level": "B1"})
    assert created.status_code == 200, created.text
    session = created.json()
    assert session["finished_at"] is None
    finished = client.post(f"/api/sessions/{session['id']}/finish")
    assert finished.status_code == 200
    assert finished.json()["finished_at"] is not None


def test_errors_can_be_resolved(client: TestClient):
    errors = client.get("/api/errors", params={"level": "B1", "resolved": False}).json()
    assert errors
    error_id = errors[0]["id"]
    resolved = client.post(f"/api/errors/{error_id}/resolve")
    assert resolved.status_code == 200
    still_open = client.get("/api/errors", params={"level": "B1", "resolved": False}).json()
    assert error_id not in {row["id"] for row in still_open}
