from __future__ import annotations

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Exercise, LearningObjective


def _practice(client: TestClient, level: str, topic: str) -> dict:
    exercise = client.post(
        "/api/exercises/generate", json={"level": level, "topic_id": topic}
    ).json()
    assert "id" in exercise, exercise
    with SessionLocal() as db:
        stored = db.get(Exercise, exercise["id"])
        answers = [
            {"item_id": item.id, "answer": item.answer_key.accepted_answers[0]}
            for item in stored.items
        ]
    result = client.post(
        "/api/attempts", json={"exercise_id": exercise["id"], "answers": answers}
    )
    assert result.status_code == 200, result.text
    return exercise


ENGLISH_LEVELS = ["A2", "B1", "B2", "C1", "C2"]
NORWEGIAN_LEVELS = ["NO:A1", "NO:A2", "NO:B1", "NO:B2", "NO:C1"]


def test_all_levels_have_exam_structures(client: TestClient):
    options = client.get("/api/exams/options").json()
    assert {option["level"] for option in options} == set(ENGLISH_LEVELS + NORWEGIAN_LEVELS)
    assert {
        "A2_KEY",
        "B1_PRELIMINARY",
        "B2_FIRST",
        "C1_ADVANCED",
        "C2_PROFICIENCY",
        "NORSKPROVE_A1",
        "NORSKPROVE_A2",
        "NORSKPROVE_B1",
        "NORSKPROVE_B2",
        "NORSKPROVE_C1",
    } == {option["id"] for option in options}

    for level in ENGLISH_LEVELS + NORWEGIAN_LEVELS:
        exam = client.get(f"/api/exams/{level}")
        assert exam.status_code == 200, level
        sections = exam.json()["structure"]["sections"]
        assert sections
        assert all(section.get("parts") for section in sections)


def test_norskprove_has_no_use_of_english_section(client: TestClient):
    """Norskprøven examines reading, listening, writing and speaking only.

    Modelling a Use of English paper for it would be inventing an exam that
    does not exist, so the seed must never contain one.
    """

    for level in NORWEGIAN_LEVELS:
        sections = client.get(f"/api/exams/{level}").json()["structure"]["sections"]
        skills = {section["skill"] for section in sections}
        assert skills == {"READING", "LISTENING", "WRITING", "SPEAKING"}, level


def test_all_levels_have_topics_and_objectives(client: TestClient):
    for level in ENGLISH_LEVELS:
        topics = client.get("/api/topics", params={"level": level}).json()
        assert len(topics) >= 20, f"{level} has only {len(topics)} topics"

        objectives = client.get(f"/api/catalog/objectives/{level}")
        assert objectives.status_code == 200
        payload = objectives.json()
        assert payload["source"] == "database"
        assert len(payload["objectives"]) == 10

    # The Norwegian catalogue is a pilot seed, so the bar is lower, but every
    # level must still be practicable.
    for level in NORWEGIAN_LEVELS:
        topics = client.get("/api/topics", params={"level": level}).json()
        assert len(topics) >= 5, f"{level} has only {len(topics)} topics"

        objectives = client.get(f"/api/catalog/objectives/{level}")
        assert objectives.status_code == 200
        assert objectives.json()["objectives"]

    with SessionLocal() as db:
        total = db.query(LearningObjective).filter(LearningObjective.active.is_(True)).count()
    assert total == 60  # 50 English + 10 Norwegian


def test_objectives_are_linked_to_generated_exercises(client: TestClient):
    exercise = _practice(client, "B2", "WISH_AND_IF_ONLY")
    assert "B2-LO-01" in exercise["objectives"]
    assert exercise["objectives"]

    with SessionLocal() as db:
        stored = db.get(Exercise, exercise["id"])
        assert stored.objective_ids


def test_topic_detail_exposes_level_specific_focus(client: TestClient):
    detail = client.get("/api/topics/THERE_IS_THERE_ARE").json()
    assert "A2" in detail["levels"]
    assert detail["level_requirements"]["A2"]


def test_target_exam_can_be_set_and_read(client: TestClient):
    me = client.get("/api/profiles/me").json()["profile"]
    updated = client.patch(
        f"/api/profiles/{me['id']}",
        json={"target_exam": "C1_ADVANCED", "preferred_level": "B2"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["target_exam"] == "C1_ADVANCED"
    assert updated.json()["preferred_level"] == "B2"
    assert client.get("/api/profiles/me").json()["profile"]["target_exam"] == "C1_ADVANCED"

    # Restore so other tests keep their assumptions.
    client.patch(f"/api/profiles/{me['id']}", json={"target_exam": None, "preferred_level": "B1"})


def test_target_exam_accepts_unknown_value_as_none(client: TestClient):
    me = client.get("/api/profiles/me").json()["profile"]
    response = client.patch(f"/api/profiles/{me['id']}", json={"target_exam": ""})
    assert response.status_code == 200
    assert response.json()["target_exam"] is None
