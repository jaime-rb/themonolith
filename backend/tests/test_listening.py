from __future__ import annotations

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Exercise


def test_listening_tasks_are_listed_per_level(client: TestClient):
    for level in ["A2", "B1", "B2", "C1", "C2"]:
        response = client.get("/api/listening/tasks", params={"level": level})
        assert response.status_code == 200, response.text
        tasks = response.json()
        assert len(tasks) == 2, level
        assert all(task["level"] == level for task in tasks)
        assert all(task["audio_mode"] == "SYNTHESISED" for task in tasks)
        assert all(task["item_count"] >= 4 for task in tasks)


def test_transcript_is_hidden_before_an_attempt(client: TestClient):
    listing = client.get("/api/listening/tasks", params={"level": "B1"}).json()
    task = next(item for item in listing if not item["attempted"])
    detail = client.get(f"/api/listening/tasks/{task['id']}").json()

    assert detail["transcript"] is None
    assert detail["attempted"] is False
    assert detail["items"]
    assert all("answer" not in item for item in detail["items"])

    # The script needed for synthesis is available, but the transcript reveal
    # endpoint refuses until an attempt exists.
    blocked = client.get(f"/api/listening/tasks/{task['id']}/transcript")
    assert blocked.status_code == 409
    assert "Submit your answers" in blocked.json()["detail"]


def test_transcript_is_revealed_after_submitting(client: TestClient):
    task = client.get("/api/listening/tasks", params={"level": "B2"}).json()[0]

    with SessionLocal() as db:
        stored = db.get(Exercise, task["id"])
        answers = []
        for item in stored.items:
            if item.options:
                answers.append({"item_id": item.id, "answer": item.options[0]})
            else:
                answers.append({"item_id": item.id, "answer": "wrong"})
    submitted = client.post(
        "/api/attempts", json={"exercise_id": task["id"], "answers": answers}
    )
    assert submitted.status_code == 200, submitted.text

    revealed = client.get(f"/api/listening/tasks/{task['id']}/transcript")
    assert revealed.status_code == 200
    assert len(revealed.json()["transcript"]) > 100

    again = client.get(f"/api/listening/tasks/{task['id']}").json()
    assert again["attempted"] is True


def test_listening_correction_uses_the_normal_corrector(client: TestClient):
    task = client.get("/api/listening/tasks", params={"level": "A2"}).json()[0]
    with SessionLocal() as db:
        stored = db.get(Exercise, task["id"])
        correct = []
        for item in stored.items:
            correct.append(
                {"item_id": item.id, "answer": item.answer_key.accepted_answers[0]}
            )
    result = client.post("/api/attempts", json={"exercise_id": task["id"], "answers": correct})
    assert result.status_code == 200
    assert result.json()["percentage"] == 100.0
    assert result.json()["exercise"]["skill"] == "LISTENING"


def test_listening_counts_in_skill_statistics(client: TestClient):
    task = client.get("/api/listening/tasks", params={"level": "A2"}).json()[0]
    with SessionLocal() as db:
        stored = db.get(Exercise, task["id"])
        answers = [
            {"item_id": item.id, "answer": item.answer_key.accepted_answers[0]}
            for item in stored.items
        ]
    client.post("/api/attempts", json={"exercise_id": task["id"], "answers": answers})

    skills = client.get("/api/stats/by-skill", params={"level": "A2"}).json()
    assert any(row["skill"] == "LISTENING" for row in skills)


def test_unknown_listening_task_is_404(client: TestClient):
    assert client.get("/api/listening/tasks/does-not-exist").status_code == 404
    assert client.get("/api/listening/tasks/does-not-exist/transcript").status_code == 404


def test_listening_is_isolated_between_profiles(
    client: TestClient, other_profile_client: TestClient
):
    listing = other_profile_client.get("/api/listening/tasks", params={"level": "A2"}).json()
    assert listing
    # A fresh profile has not attempted anything, so no transcript is visible.
    detail = other_profile_client.get(f"/api/listening/tasks/{listing[0]['id']}").json()
    assert detail["attempted"] is False
    assert detail["transcript"] is None
