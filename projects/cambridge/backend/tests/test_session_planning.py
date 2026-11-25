from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import get_settings
from app.engines.exercise.llm.stub import bank_index


def _bank_exercise_for(topic_id: str, level: str) -> str | None:
    index = bank_index(get_settings().examples_dir, level)
    entries = index.get(topic_id, [])
    return entries[0]["id"] if entries else None


def test_plan_does_not_repeat_the_same_bank_exercise(client: TestClient):
    level = "B1"
    response = client.post("/api/sessions/adaptive", json={"level": level, "size": 5})
    assert response.status_code == 200, response.text
    session = response.json()

    ids = [_bank_exercise_for(step["topic_id"], level) for step in session["plan"]]
    assert all(ids), ids
    assert len(ids) == len(set(ids)), f"repeated exercise in plan: {ids}"


def test_plan_may_be_shorter_when_content_would_repeat(client: TestClient):
    # A2 has four covered topics but three curated exercises, so a four-step
    # request cannot avoid repeating content and returns a shorter plan.
    response = client.post("/api/sessions/adaptive", json={"level": "A2", "size": 4})
    assert response.status_code == 200, response.text
    session = response.json()
    assert 2 <= len(session["plan"]) <= 4

    ids = [_bank_exercise_for(step["topic_id"], "A2") for step in session["plan"]]
    assert all(ids)
    assert len(ids) == len(set(ids))


def test_every_planned_step_can_be_generated(client: TestClient):
    for level in ["A2", "B1", "B2", "C1", "C2"]:
        response = client.post("/api/sessions/adaptive", json={"level": level, "size": 3})
        assert response.status_code == 200, f"{level}: {response.text}"
        session = response.json()
        for step in session["plan"]:
            response = client.post(
                "/api/exercises/generate",
                json={
                    "level": level,
                    "topic_id": step["topic_id"],
                    "exercise_type": step["exercise_type"],
                },
            )
            assert response.status_code == 200, f"{level}/{step['topic_id']}: {response.text}"
