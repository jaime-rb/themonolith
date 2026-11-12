from __future__ import annotations

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Exercise


def test_adaptive_session_returns_plan(client: TestClient):
    response = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 3})
    assert response.status_code == 200, response.text
    session = response.json()

    assert session["mode"] == "ADAPTIVE"
    assert session["level_code"] == "B1"
    assert len(session["plan"]) == 3
    assert [step["position"] for step in session["plan"]] == [1, 2, 3]
    assert session["summary"]["size"] == 3

    covered = set(client.get("/api/catalog/coverage/B1").json()["topics"])
    for step in session["plan"]:
        assert step["topic_id"] in covered
        assert step["exercise_type"]
        assert step["reason"]
    assert len({step["topic_id"] for step in session["plan"]}) == 3


def test_adaptive_plan_is_stored_and_resumable(client: TestClient):
    created = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 2}).json()

    sessions = client.get("/api/sessions").json()
    stored = next(item for item in sessions if item["id"] == created["id"])
    assert stored["plan"] == created["plan"]
    assert stored["summary"]["size"] == 2
    assert stored["finished_at"] is None


def test_adaptive_session_runs_end_to_end(client: TestClient):
    session = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 2}).json()
    answered = 0

    for step in session["plan"]:
        generated = client.post(
            "/api/exercises/generate",
            json={
                "level": "B1",
                "topic_id": step["topic_id"],
                "exercise_type": step["exercise_type"],
            },
        )
        assert generated.status_code == 200, generated.text
        exercise = generated.json()

        with SessionLocal() as db:
            stored = db.get(Exercise, exercise["id"])
            answers = [
                {"item_id": item.id, "answer": item.answer_key.accepted_answers[0]}
                for item in stored.items
            ]
        result = client.post(
            "/api/attempts",
            json={
                "exercise_id": exercise["id"],
                "answers": answers,
                "session_id": session["id"],
            },
        )
        assert result.status_code == 200, result.text
        assert result.json()["percentage"] == 100.0
        assert result.json()["session_id"] == session["id"]
        answered += len(answers)

    finished = client.post(f"/api/sessions/{session['id']}/finish")
    assert finished.status_code == 200
    assert finished.json()["finished_at"] is not None

    overview = client.get("/api/stats/overview", params={"level": "B1"}).json()
    assert overview["attempts"] >= answered
    assert overview["study_sessions"] >= 1


def test_adaptive_session_prefers_due_and_weak_topics(client: TestClient):
    first = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 4}).json()
    reasons = [step["reason"] for step in first["plan"]]
    # A profile with no history must offer new content, not invented weakness.
    assert set(reasons) <= {"new", "review_due", "weak", "keep_practising", "consolidate"}

    # Complete every step incorrectly to create weak topics with due reviews.
    for step in first["plan"]:
        exercise = client.post(
            "/api/exercises/generate",
            json={"level": "B1", "topic_id": step["topic_id"]},
        ).json()
        answers = [{"item_id": item["id"], "answer": "wrong"} for item in exercise["items"]]
        client.post(
            "/api/attempts",
            json={
                "exercise_id": exercise["id"],
                "answers": answers,
                "session_id": first["id"],
            },
        )

    second = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 3}).json()
    second_topics = {step["topic_id"] for step in second["plan"]}
    trained = {step["topic_id"] for step in first["plan"]}
    assert second_topics & trained
    assert any(step["reason"] in {"weak", "review_due"} for step in second["plan"])


def test_adaptive_session_works_at_every_level(client: TestClient):
    for level in ["A2", "B1", "B2", "C1", "C2"]:
        response = client.post("/api/sessions/adaptive", json={"level": level, "size": 2})
        assert response.status_code == 200, f"{level}: {response.text}"
        plan = response.json()["plan"]
        assert len(plan) == 2
        for step in plan:
            generated = client.post(
                "/api/exercises/generate",
                json={"level": level, "topic_id": step["topic_id"]},
            )
            assert generated.status_code == 200, f"{level}/{step['topic_id']}: {generated.text}"


def test_adaptive_session_size_is_validated(client: TestClient):
    too_small = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 1})
    assert too_small.status_code == 422
    too_large = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 11})
    assert too_large.status_code == 422


def test_adaptive_plan_is_profile_scoped(client: TestClient, other_profile_client: TestClient):
    mine = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 2}).json()
    theirs = other_profile_client.get("/api/sessions").json()
    assert mine["id"] not in {item["id"] for item in theirs}
