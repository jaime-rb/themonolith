from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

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


def _word(level: str = "B1") -> int:
    """A word of our own, so the plan has something to review."""

    from uuid import uuid4

    from app.models import VocabularyEntry

    word = f"session-{uuid4().hex[:8]}"
    with SessionLocal() as db:
        entry = VocabularyEntry(
            word_key=word,
            display=word,
            part_of_speech="noun",
            guideword="",
            cefr_level=level,
            definition="A made-up word for a test.",
            source="test",
            active=True,
        )
        db.add(entry)
        db.commit()
        return entry.id


def _drop_word(entry_id: int) -> None:
    from app.models import VocabularyCloze, VocabularyEntry, VocabularyState

    with SessionLocal() as db:
        db.query(VocabularyCloze).filter(VocabularyCloze.entry_id == entry_id).delete()
        db.query(VocabularyState).filter(VocabularyState.entry_id == entry_id).delete()
        db.query(VocabularyEntry).filter(VocabularyEntry.id == entry_id).delete()
        db.commit()


def _profile_id(client: TestClient) -> int:
    return client.get("/api/profiles/me").json()["profile"]["id"]


def test_adaptive_session_plan_includes_one_vocabulary_step(client: TestClient):
    """The plan mixes word review into the grammar work, not only topics."""

    from app.models import VocabularyCloze, VocabularyEntry

    entry_id = _word("B1")
    try:
        session = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 5}).json()
        vocabulary = [step for step in session["plan"] if step["kind"] == "vocabulary"]

        assert len(vocabulary) == 1, "one word review per session"
        step = vocabulary[0]
        assert step["entry_id"] is not None
        assert step["topic_id"] is None

        with SessionLocal() as db:
            entry = db.get(VocabularyEntry, step["entry_id"])
            assert entry is not None
            has_cloze = (
                db.scalar(
                    select(VocabularyCloze.id).where(
                        VocabularyCloze.entry_id == step["entry_id"]
                    )
                )
                is not None
            )

        # The plan is on screen before the step is opened, so it must not name
        # the word: that is the answer of a gap exercise.
        assert entry.display.lower() not in step["topic_name"].lower()
        # A sentence is only used when one has already been written; planning
        # never pays for a model call.
        assert step["exercise_type"] == ("CLOZE" if has_cloze else "FLASHCARD")
    finally:
        _drop_word(entry_id)


def test_a_vocabulary_step_becomes_a_cloze_once_a_sentence_exists(client: TestClient):
    """The step type follows what has already been written, not what could be."""

    from app.models import VocabularyCloze

    entry_id = _word("B1")
    try:
        with SessionLocal() as db:
            db.add(
                VocabularyCloze(
                    entry_id=entry_id,
                    sentence="They decided to ___ the old factory.",
                    answer="session",
                    distractors='["kettle", "whisper", "delay"]',
                    source="test",
                )
            )
            db.commit()

        with SessionLocal() as db:
            from app.services.adaptive import _vocabulary_step

            step = _vocabulary_step(db, _profile_id(client), "B1")

        assert step is not None
        assert step.exercise_type == "CLOZE"
        assert step.entry_id == entry_id
    finally:
        _drop_word(entry_id)


def test_a_short_session_keeps_two_topic_steps(client: TestClient):
    """Extras may not crowd out the grammar work a session is built around."""

    session = client.post("/api/sessions/adaptive", json={"level": "B1", "size": 3}).json()
    kinds = [step["kind"] for step in session["plan"]]

    assert kinds.count("topic") >= 2
    assert [step["position"] for step in session["plan"]] == list(
        range(1, len(session["plan"]) + 1)
    )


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
