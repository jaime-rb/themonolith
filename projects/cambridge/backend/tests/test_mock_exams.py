"""Timed mock exams: assembly, server clock, marking and the report.

The provider is faked and generation is stubbed where needed, so the suite never
calls a paid model. The tests focus on the parts a learner would catch: does the
content stay hidden until submission, does the clock come from the server, does a
partial paper say so, and do the attempts feed the learning loop.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.models import Attempt, Exercise, MockExam
from app.services import mock_exams
from app.services.mock_exams import MockExamError


def _me(client):
    return client.get("/api/profiles/me").json()["profile"]


def _shift(db, mock_id: str, seconds: int) -> None:
    """Move the exam's expiry into the past to simulate time passing."""

    mock = db.get(MockExam, mock_id)
    mock.expires_at = datetime.now(UTC) + timedelta(seconds=seconds)
    db.commit()


def _answers_from_content(content: list[dict]) -> dict[str, str]:
    answers: dict[str, str] = {}
    for block in content:
        for item in block["items"]:
            answers[item["id"]] = (item["options"] or ["x"])[0]
    return answers


@pytest.fixture(autouse=True)
def clean_mocks():
    yield
    with SessionLocal() as db:
        for mock in db.scalars(select(MockExam)).all():
            db.delete(mock)
        db.commit()


def test_sections_endpoint_reports_coverage(client):
    body = client.get("/api/mock-exams/sections", params={"level": "C1"}).json()

    by_skill = {entry["skill"]: entry for entry in body}
    # C1 labels its reading paper USE_OF_ENGLISH; the others are offered as
    # unsupported so the UI can explain why.
    assert {"USE_OF_ENGLISH", "LISTENING", "WRITING", "SPEAKING"} == set(by_skill)
    reading = by_skill["USE_OF_ENGLISH"]
    assert reading["supported"] is True
    assert reading["total_items"] == 56
    assert 0 < reading["available_items"] < reading["total_items"]
    assert reading["coverage"] == round(reading["available_items"] / 56, 3)
    unavailable = [part for part in reading["parts"] if not part["available"]]
    assert {part["task_type"] for part in unavailable} <= {"MATCHING", "GAPPED_TEXT"}

    for unsupported in ("WRITING", "SPEAKING"):
        entry = by_skill[unsupported]
        assert entry["supported"] is False
        assert entry["available"] is False
        assert entry["reason"]


def test_b1_uses_the_reading_label(client):
    """A2 and B1 label their paper READING, not USE_OF_ENGLISH."""

    body = client.get("/api/mock-exams/sections", params={"level": "B1"}).json()
    skills = {entry["skill"] for entry in body}

    assert "READING" in skills
    assert "USE_OF_ENGLISH" not in skills

    started = client.post("/api/mock-exams", json={"level": "B1", "skill": "READING"})
    assert started.status_code == 201, started.text
    assert started.json()["skill"] == "READING"


def test_matching_and_gapped_parts_explain_themselves(client):
    body = client.get("/api/mock-exams/sections", params={"level": "C1"}).json()
    reading = next(entry for entry in body if entry["skill"] == "USE_OF_ENGLISH")

    part_six = next(part for part in reading["parts"] if part["part"] == 6)
    assert part_six["available"] is False
    assert "MATCHING" in part_six["reason"]
    assert "no validated exercise" in part_six["reason"]


def test_starting_a_mock_returns_content_but_no_answer_keys(client):
    response = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"})

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "IN_PROGRESS"
    assert body["duration_seconds"] > 0
    assert body["remaining_seconds"] > 0
    assert body["content"], "the learner needs the items to answer"

    for block in body["content"]:
        for item in block["items"]:
            assert "correct_answers" not in item
            assert "explanation" not in item
    assert body["results"] == []

    # Only the parts that could be produced are in the content.
    assert len(body["content"]) == sum(1 for part in body["plan"] if part["exercise_id"])


def test_duration_is_scaled_to_the_coverage(client):
    body = client.post(
        "/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}
    ).json()

    assert body["official_duration_seconds"] == 90 * 60
    coverage = body["report"]["coverage"]
    assert 0 < coverage < 1
    assert body["duration_seconds"] < body["official_duration_seconds"]
    assert body["duration_seconds"] >= mock_exams.MIN_DURATION_SECONDS


def test_writing_mocks_are_refused_with_a_reason(client):
    response = client.post("/api/mock-exams", json={"level": "C1", "skill": "WRITING"})

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert detail["code"] == "unsupported_section"
    assert "Writing" in detail["message"]


def test_unknown_skill_and_level_are_refused(client):
    bad_skill = client.post("/api/mock-exams", json={"level": "C1", "skill": "SPEAKING"})
    assert bad_skill.status_code == 400
    assert bad_skill.json()["detail"]["code"] == "unsupported_section"

    bad_level = client.post("/api/mock-exams", json={"level": "Z9", "skill": "LISTENING"})
    assert bad_level.status_code == 400


def test_partial_answers_can_be_saved_and_restored(client):
    mock = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}).json()
    answers = _answers_from_content(mock["content"])
    first_two = dict(list(answers.items())[:2])

    saved = client.patch(f"/api/mock-exams/{mock['id']}", json={"answers": first_two})
    assert saved.status_code == 200
    assert saved.json()["answers"] == first_two

    restored = client.get(f"/api/mock-exams/{mock['id']}").json()
    assert restored["answers"] == first_two
    assert restored["content"], "an unfinished mock still returns its items"


def test_answers_are_rejected_once_closed(client):
    mock = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}).json()
    client.post(f"/api/mock-exams/{mock['id']}/submit")

    late = client.patch(f"/api/mock-exams/{mock['id']}", json={"answers": {"x": "y"}})

    assert late.status_code == 409
    assert late.json()["detail"]["code"] == "not_in_progress"


def test_submit_marks_the_exam_and_builds_the_report(client):
    mock = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}).json()
    answers = _answers_from_content(mock["content"])

    submitted = client.post(f"/api/mock-exams/{mock['id']}/submit", json={"answers": answers})

    assert submitted.status_code == 200, submitted.text
    body = submitted.json()
    assert body["graded"] is True
    assert body["status"] == "SUBMITTED"
    assert body["max_score"] > 0
    assert 0 <= body["percentage"] <= 100
    assert body["scale_score"] is not None
    assert 180 <= body["scale_score"] <= 199, "C1 scale band"

    assert body["results"], "each marked item is reported"
    assert all("correct_answers" in entry for entry in body["results"])
    assert body["report"]["parts"], "a per-part breakdown is required"
    assert body["report"]["timed_out"] is False
    assert "disclaimer" in body["report"]


def test_marking_records_attempts_for_the_learning_loop(client, isolated_client):
    mock = isolated_client.post(
        "/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}
    ).json()
    answers = _answers_from_content(mock["content"])
    profile_id = _me(isolated_client)["id"]

    isolated_client.post(f"/api/mock-exams/{mock['id']}/submit", json={"answers": answers})

    with SessionLocal() as db:
        attempts = db.scalars(select(Attempt).where(Attempt.user_id == profile_id)).all()
    assert len(attempts) == len(answers), "every marked item becomes an attempt"


def test_expired_mock_is_closed_and_marked_as_timed_out(client):
    mock = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}).json()
    with SessionLocal() as db:
        _shift(db, mock["id"], -5)

    body = client.get(f"/api/mock-exams/{mock['id']}").json()

    assert body["status"] == "EXPIRED"
    assert body["graded"] is True
    assert body["report"]["timed_out"] is True
    assert body["remaining_seconds"] == 0


def test_answers_are_refused_after_the_deadline(client):
    mock = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}).json()
    with SessionLocal() as db:
        _shift(db, mock["id"], -5)

    response = client.patch(f"/api/mock-exams/{mock['id']}", json={"answers": {"a": "b"}})

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "time_expired"


def test_unanswered_items_score_zero_and_are_reported(client):
    mock = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}).json()

    body = client.post(f"/api/mock-exams/{mock['id']}/submit").json()

    assert body["percentage"] == 0.0
    assert len(body["results"]) > 0
    assert all(entry["is_correct"] is False for entry in body["results"])
    assert body["report"]["answers_given"] == 0


def test_history_compares_with_the_previous_attempt(client, isolated_client):
    first = isolated_client.post(
        "/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}
    ).json()
    isolated_client.post(
        f"/api/mock-exams/{first['id']}/submit",
        json={"answers": _answers_from_content(first["content"])},
    )

    second = isolated_client.post(
        "/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}
    ).json()
    isolated_client.post(f"/api/mock-exams/{second['id']}/submit")

    history = isolated_client.get("/api/mock-exams/history").json()

    assert history["count"] >= 2
    newest = history["mocks"][0]
    assert newest["id"] == second["id"]
    assert newest["previous_id"] == first["id"]
    assert newest["delta"] is not None
    assert history["best"] is not None


def test_readiness_without_data_says_so(client, other_profile_client):
    body = other_profile_client.get("/api/mock-exams/readiness", params={"level": "C1"}).json()

    assert body["label"] in {"unknown", "not_ready", "borderline", "likely_ready"}
    assert body["level"] == "C1"
    if body["label"] == "unknown":
        assert body["mocks_used"] == 0
        assert "Sit a mock" in body["note"]


def test_readiness_uses_recent_mocks(client, isolated_client):
    for _ in range(2):
        mock = isolated_client.post(
            "/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}
        ).json()
        isolated_client.post(f"/api/mock-exams/{mock['id']}/submit")

    body = isolated_client.get("/api/mock-exams/readiness", params={"level": "C1"}).json()

    assert body["mocks_used"] == 2
    assert body["mock_average"] is not None
    assert body["confidence"] in {"very_low", "low", "medium"}
    assert "not a prediction" in body["note"]


def test_mocks_are_scoped_to_the_profile(client, isolated_client, other_profile_client):
    mock = isolated_client.post(
        "/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}
    ).json()

    assert other_profile_client.get(f"/api/mock-exams/{mock['id']}").status_code == 404
    listed = other_profile_client.get("/api/mock-exams").json()
    assert all(entry["id"] != mock["id"] for entry in listed)


def test_delete_removes_the_mock(client):
    mock = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}).json()

    assert client.delete(f"/api/mock-exams/{mock['id']}").status_code == 204
    assert client.get(f"/api/mock-exams/{mock['id']}").status_code == 404


def test_listening_mock_uses_listening_content(client):
    body = client.post("/api/mock-exams", json={"level": "B2", "skill": "LISTENING"}).json()

    assert body["skill"] == "LISTENING"
    assert body["content"]
    with SessionLocal() as db:
        exercises = [
            db.get(Exercise, part["exercise_id"])
            for part in body["plan"]
            if part["exercise_id"]
        ]
    assert all(exercise.skill == "LISTENING" for exercise in exercises)
    assert all(exercise.level_code == "B2" for exercise in exercises)


def test_plan_is_a_snapshot_and_does_not_change(client):
    body = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}).json()

    with SessionLocal() as db:
        stored = db.get(MockExam, body["id"])
        plan_before = [dict(entry) for entry in stored.plan]

    client.get(f"/api/mock-exams/{body['id']}")

    with SessionLocal() as db:
        stored = db.get(MockExam, body["id"])
        assert stored.plan == plan_before


def test_availability_can_be_asked_without_generation(client):
    with SessionLocal() as db:
        availability = mock_exams.section_availability(
            db, "C1", "USE_OF_ENGLISH", with_generation=False
        )

    assert all(
        part["source"] in {None, "existing"} for part in availability["parts"]
    )


def test_perfect_paper_has_no_weakest_part(client):
    """A 100% mock must not invent a weakest part just to fill the field."""

    mock = client.post("/api/mock-exams", json={"level": "C1", "skill": "USE_OF_ENGLISH"}).json()
    with SessionLocal() as db:
        from app.models import AnswerKey, Exercise

        answers: dict[str, str] = {}
        for part in mock["plan"]:
            if not part["exercise_id"]:
                continue
            exercise = db.get(Exercise, part["exercise_id"])
            for item in exercise.items:
                key = db.scalar(select(AnswerKey).where(AnswerKey.item_id == item.id))
                if key and key.accepted_answers:
                    answers[item.id] = key.accepted_answers[0]

    body = client.post(f"/api/mock-exams/{mock['id']}/submit", json={"answers": answers}).json()

    assert body["percentage"] == 100.0
    assert body["report"]["weakest_part"] is None
    assert all(part["percentage"] == 100.0 for part in body["report"]["parts"])


def test_unknown_section_raises_a_specific_code(client):
    with SessionLocal() as db:
        with pytest.raises(MockExamError) as error:
            mock_exams.section_availability(db, "C1", "SPEAKING")
    assert error.value.code == "unsupported_section"

    with SessionLocal() as db:
        with pytest.raises(MockExamError) as error:
            mock_exams.section_availability(db, "C1", "NOPE")
    assert error.value.code == "unknown_section"


def test_scale_range_is_read_from_the_structure(client):
    with SessionLocal() as db:
        from app.engines.exam.structure import find_section, scale_range
        from app.models import ExamType

        exam = db.scalar(select(ExamType).where(ExamType.level_code == "C1"))
        assert scale_range(exam) == (180, 199)
        assert find_section(db, "C1", "LISTENING")["duration_minutes"] == 40
        assert find_section(db, "C1", "NOPE") is None


def test_settings_are_not_needed_to_read_availability(client):
    """Availability must work on a fresh install with the stub provider."""

    settings = get_settings()
    assert settings.llm_provider == "stub"
    with SessionLocal() as db:
        skills = mock_exams.mockable_skills(db, "B1")
        assert "READING" in skills
        availability = mock_exams.section_availability(db, "B1", "READING")
    assert availability["available"] is True
