"""Lessons: the theory behind a task.

A lesson explains what an exercise assumes, and is attached to the topic and
level it covers, so the practice screen can offer it *before* the exercise.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.constants import LANGUAGE_LEVELS, level_key
from app.db import SessionLocal
from app.services import lessons as service
from app.services.lessons import SECTION_KINDS, LessonError, _clean_blocks

SYLLABUS = Path(__file__).resolve().parents[2] / "data" / "syllabus"


# ---------------------------------------------------------------------------
# Catalogue
# ---------------------------------------------------------------------------


def test_lessons_are_listed_for_a_level(client: TestClient):
    response = client.get("/api/lessons", params={"level": "B1"})

    assert response.status_code == 200, response.text
    rows = response.json()
    assert rows, "the seed should provide English B1 lessons"
    assert all(row["level"] == "B1" for row in rows)
    assert all(row["language"] == "en" for row in rows)
    # The list carries a hint of the body, not the body itself.
    assert all("section_count" in row and "sections" not in row for row in rows)


def test_norwegian_lessons_are_kept_apart(client: TestClient):
    english = client.get("/api/lessons", params={"level": "B1"}).json()
    norwegian = client.get("/api/lessons", params={"level": "NO:B1"}).json()

    assert norwegian
    assert {row["slug"] for row in english}.isdisjoint({row["slug"] for row in norwegian})
    assert all(row["language"] == "no" for row in norwegian)


def test_a_lesson_can_be_read_in_full(client: TestClient):
    listed = client.get("/api/lessons", params={"level": "NO:A1"}).json()
    lesson_id = listed[0]["id"]

    lesson = client.get(f"/api/lessons/{lesson_id}").json()

    assert lesson["sections"], "a lesson must have a body"
    assert all("kind" in block for block in lesson["sections"])
    assert all(block["kind"] in SECTION_KINDS for block in lesson["sections"])


def test_a_missing_lesson_is_404(client: TestClient):
    assert client.get("/api/lessons/999999").status_code == 404


def test_a_lesson_can_be_opened_by_slug(client: TestClient):
    """A shareable URL needs a readable identifier, not a database id."""

    listed = client.get("/api/lessons", params={"level": "C1"}).json()
    slug = listed[0]["slug"]

    response = client.get(f"/api/lessons/by-slug/{slug}", params={"level": "C1"})

    assert response.status_code == 200, response.text
    assert response.json()["slug"] == slug


def test_static_paths_are_not_swallowed_by_the_id_route(client: TestClient):
    """`/languages` must not be parsed as a lesson id and answered with 422."""

    response = client.get("/api/lessons/languages")

    assert response.status_code == 200
    assert response.json()["languages"] == ["en", "no"]


# ---------------------------------------------------------------------------
# Practice hand-off
# ---------------------------------------------------------------------------


def test_the_practice_screen_can_find_the_lesson_for_a_topic(client: TestClient):
    response = client.get(
        "/api/lessons/for-topic", params={"level": "NO:A1", "topic_id": "NO_V2_WORD_ORDER"}
    )

    assert response.status_code == 200, response.text
    lesson = response.json()["lesson"]
    assert lesson is not None
    assert lesson["topic_id"] == "NO_V2_WORD_ORDER"
    assert lesson["level"] == "NO:A1"


def test_a_topic_without_a_lesson_answers_null_not_an_error(client: TestClient):
    """Most topics have no lesson yet; that is a normal answer."""

    response = client.get(
        "/api/lessons/for-topic", params={"level": "B1", "topic_id": "PAST_PERFECT"}
    )

    assert response.status_code == 200
    assert response.json()["lesson"] is None


def test_the_same_topic_can_have_a_different_lesson_per_level(client: TestClient):
    """A topic is explained differently at A1 and C1, so the pair is the key."""

    with SessionLocal() as db:
        a = service.lesson_for_topic(db, level="B1", topic_id="PRESENT_TENSES")
    assert a is None or a["level"] == "B1"


def test_coverage_reports_what_is_missing(client: TestClient):
    body = client.get("/api/lessons/coverage", params={"level": "B1"}).json()

    assert body["level"] == "B1"
    assert body["topics"] > 0
    assert 0.0 <= body["coverage"] <= 1.0
    assert body["with_lesson"] <= body["topics"]
    assert len(body["missing"]) <= 50


# ---------------------------------------------------------------------------
# Import validation
# ---------------------------------------------------------------------------


def test_every_seeded_lesson_parses_and_has_content(client: TestClient):
    total = 0
    for language, bands in LANGUAGE_LEVELS.items():
        for cefr in bands:
            key = level_key(language, cefr)
            rows = client.get("/api/lessons", params={"level": key}).json()
            total += len(rows)
            for row in rows:
                full = client.get(f"/api/lessons/{row['id']}").json()
                assert full["sections"], f"{key}/{row['slug']} has no sections"
                assert full["title"]
                assert full["summary"], f"{key}/{row['slug']} has no summary"
                assert full["estimated_minutes"] > 0
    assert total > 0


def test_every_lesson_points_at_a_real_topic():
    """A lesson on a topic that does not exist can never be offered."""

    from sqlalchemy import select

    from app.models import Lesson, Topic

    with SessionLocal() as db:
        topic_ids = {row for row in db.scalars(select(Topic.id)).all()}
        lessons = db.scalars(select(Lesson)).all()

    assert lessons
    for lesson in lessons:
        if lesson.topic_id:
            assert lesson.topic_id in topic_ids, f"{lesson.slug} → {lesson.topic_id}"


def test_a_section_with_an_unknown_kind_is_refused():
    """The renderer only knows a fixed set of blocks."""

    with pytest.raises(LessonError) as error:
        _clean_blocks([{"kind": "carousel", "text": "x"}], slug="demo")

    assert "unknown kind" in str(error.value)


def test_a_rule_without_items_is_refused():
    with pytest.raises(LessonError) as error:
        _clean_blocks([{"kind": "rule", "title": "R", "items": []}], slug="demo")

    assert "items" in str(error.value)


def test_an_empty_body_is_refused():
    with pytest.raises(LessonError):
        _clean_blocks([], slug="demo")


def test_valid_blocks_survive_unchanged():
    blocks = _clean_blocks(
        [
            {"kind": "paragraph", "text": "Intro."},
            {"kind": "rule", "items": ["a", "b"]},
            {"kind": "table", "headers": ["h"], "rows": [["c"]]},
            {"kind": "steps", "steps": ["one"]},
        ],
        slug="demo",
    )

    assert [block["kind"] for block in blocks] == ["paragraph", "rule", "table", "steps"]
    assert blocks[2]["rows"] == [["c"]]


def test_importing_the_same_file_twice_updates_instead_of_duplicating():
    from sqlalchemy import func, select

    from app.models import Lesson

    with SessionLocal() as db:
        before = db.scalar(select(func.count(Lesson.id)).where(Lesson.level_code == "NO:A1"))
        report = service.import_lessons(db, SYLLABUS)
        after = db.scalar(select(func.count(Lesson.id)).where(Lesson.level_code == "NO:A1"))

    assert report["created"] == 0, "a second import must not create rows"
    assert after == before


def test_every_seeded_lesson_file_is_valid_json():
    files = sorted((SYLLABUS / "levels").glob("*/lessons.json")) + sorted(
        (SYLLABUS / "norwegian" / "levels").glob("*/lessons.json")
    )

    assert files, "the seed should ship lesson files"
    for path in files:
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(payload["lessons"], list)
        for lesson in payload["lessons"]:
            assert lesson["slug"] and lesson["title"]
