from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.models import Exercise


def create_profile(client: TestClient, name: str) -> dict:
    response = client.post("/api/profiles", json={"display_name": name})
    assert response.status_code == 201, response.text
    return response.json()


def _answers(exercise_id: str, *, correct: bool) -> list[dict[str, str]]:
    with SessionLocal() as db:
        exercise = db.get(Exercise, exercise_id)
        if correct:
            return [
                {"item_id": item.id, "answer": item.answer_key.accepted_answers[0]}
                for item in exercise.items
            ]
        return [{"item_id": item.id, "answer": "definitely wrong"} for item in exercise.items]


def _practise(
    client: TestClient, *, correct: bool, level: str = "B1", topic: str = "PAST_PERFECT"
) -> tuple[dict, int]:
    exercise = client.post(
        "/api/exercises/generate", json={"level": level, "topic_id": topic}
    ).json()
    response = client.post(
        "/api/attempts",
        json={"exercise_id": exercise["id"], "answers": _answers(exercise["id"], correct=correct)},
    )
    assert response.status_code == 200, response.text
    return exercise, len(exercise["items"])


def test_overview_reports_totals_and_confidence(isolated_client: TestClient):
    _, first = _practise(isolated_client, correct=True)
    _, second = _practise(isolated_client, correct=False)
    total = first + second

    overview = isolated_client.get("/api/stats/overview", params={"level": "B1"}).json()
    assert overview["attempts"] == total
    assert overview["correct"] == first
    assert 0 < overview["accuracy"] < 1
    assert overview["active_days"] == 1
    assert overview["streak"] == 1
    assert overview["confidence"] == "ok"
    assert overview["errors_open"] == second
    assert overview["period"]["granularity"] == "day"
    assert overview["topics_available"] > 0


def test_low_sample_is_flagged(isolated_client: TestClient):
    _practise(isolated_client, correct=True)
    overview = isolated_client.get("/api/stats/overview").json()
    # A single exercise is below MIN_SAMPLE, so comparisons must say so.
    assert overview["confidence"] == "low"
    rows = isolated_client.get("/api/stats/by-exercise-type").json()
    assert rows[0]["change"]["confidence"] == "low"


def test_by_exercise_type_and_evolution(isolated_client: TestClient):
    _, first = _practise(isolated_client, correct=True)
    _, second = _practise(isolated_client, correct=False, topic="CONDITIONALS")
    total = first + second

    rows = isolated_client.get("/api/stats/by-exercise-type", params={"level": "B1"}).json()
    assert rows
    multiple_choice = next(row for row in rows if row["exercise_type"] == "MULTIPLE_CHOICE")
    assert multiple_choice["attempts"] == total
    assert multiple_choice["exercises"] == 2
    assert multiple_choice["trend"]["direction"] in {
        "improving",
        "declining",
        "stable",
        "insufficient_data",
    }
    assert multiple_choice["change"]["absolute"] is None  # no previous-period data

    evolution = isolated_client.get(
        "/api/stats/evolution", params={"level": "B1", "granularity": "day"}
    ).json()
    assert evolution["granularity"] == "day"
    assert evolution["points"]
    assert sum(point["attempts"] for point in evolution["points"]) == total
    assert evolution["points"][-1]["moving_average"] is not None


def test_by_skill_topic_errors_and_retention(isolated_client: TestClient):
    _, wrong_count = _practise(isolated_client, correct=False)

    skills = isolated_client.get("/api/stats/by-skill", params={"level": "B1"}).json()
    assert skills and skills[0]["skill"] == "USE_OF_ENGLISH"
    assert skills[0]["accuracy"] == 0.0

    topics = isolated_client.get("/api/stats/by-topic", params={"level": "B1"}).json()
    ids = {row["topic_id"] for row in topics}
    assert "PAST_PERFECT" in ids

    errors = isolated_client.get("/api/stats/errors", params={"level": "B1"}).json()
    assert errors["total"] == wrong_count
    assert errors["open"] == wrong_count
    assert errors["by_category"]
    assert errors["top_topics"]

    retention = isolated_client.get("/api/stats/retention", params={"level": "B1"}).json()
    assert retention["first_attempts"] == wrong_count
    assert retention["review_attempts"] == 0


def test_compare_uses_previous_period(isolated_client: TestClient):
    _, total = _practise(isolated_client, correct=True)

    today = datetime.now(timezone.utc).date()
    compare = isolated_client.get(
        "/api/stats/compare",
        params={
            "level": "B1",
            "from": (today - timedelta(days=6)).isoformat(),
            "to": today.isoformat(),
        },
    ).json()
    assert compare["current"]["attempts"] == total
    assert compare["previous"]["attempts"] == 0
    assert compare["accuracy_change"]["absolute"] is None
    assert compare["previous_period"]["to"] < compare["period"]["to"]
    assert compare["by_exercise_type"]


def test_stats_reject_invalid_parameters(isolated_client: TestClient):
    assert isolated_client.get("/api/stats/overview", params={"level": "Z9"}).status_code == 400
    assert (
        isolated_client.get("/api/stats/overview", params={"granularity": "hour"}).status_code
        == 400
    )
    assert (
        isolated_client.get(
            "/api/stats/overview", params={"from": "2026-05-01", "to": "2026-01-01"}
        ).status_code
        == 400
    )
    assert (
        isolated_client.get(
            "/api/stats/by-exercise-type", params={"exercise_type": "NOPE"}
        ).status_code
        == 400
    )


def test_empty_period_returns_zeroes_without_interpolation(isolated_client: TestClient):
    overview = isolated_client.get(
        "/api/stats/overview", params={"from": "2020-01-01", "to": "2020-01-31"}
    ).json()
    assert overview["attempts"] == 0
    assert overview["accuracy"] == 0.0

    evolution = isolated_client.get(
        "/api/stats/evolution",
        params={"from": "2020-01-01", "to": "2020-01-31", "granularity": "day"},
    ).json()
    assert len(evolution["points"]) == 31
    assert all(point["attempts"] == 0 for point in evolution["points"])
    assert all(point["moving_average"] is None for point in evolution["points"])


def test_stats_are_isolated_between_profiles(
    isolated_client: TestClient, other_profile_client: TestClient
):
    _, total = _practise(isolated_client, correct=True)

    mine = isolated_client.get("/api/stats/overview", params={"level": "B1"}).json()
    theirs = other_profile_client.get("/api/stats/overview", params={"level": "B1"}).json()
    assert mine["attempts"] == total
    assert theirs["attempts"] == 0
    assert other_profile_client.get("/api/stats/by-exercise-type").json() == []
    assert other_profile_client.get("/api/stats/by-topic").json() == []


def test_switching_profile_switches_statistics(isolated_client: TestClient):
    _, total = _practise(isolated_client, correct=True)
    original = isolated_client.get("/api/profiles/me").json()["profile"]
    assert isolated_client.get("/api/stats/overview").json()["attempts"] == total

    create_profile(isolated_client, "Zero stats")
    assert isolated_client.get("/api/stats/overview").json()["attempts"] == 0

    restored = isolated_client.post(f"/api/profiles/{original['id']}/select")
    assert restored.status_code == 200
    assert isolated_client.get("/api/stats/overview").json()["attempts"] == total
