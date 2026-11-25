"""Two languages in one app.

English and Norwegian share the CEFR scale, so a level has to carry its language
or the two collide. These tests pin the rules that make that safe: the key
format, the isolation between languages, and the parts of the product that must
stay English-only.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.constants import (
    LANGUAGE_LEVELS,
    LEVEL_CODES,
    level_cefr,
    level_dir_name,
    level_key,
    level_language,
    levels_for,
    normalise_level,
)
from app.db import SessionLocal
from app.engines.exercise.llm import prompts
from app.engines.exercise.validator import validate_exercise
from app.models import Attempt, Topic, User


# ---------------------------------------------------------------------------
# Level keys
# ---------------------------------------------------------------------------


def test_english_keeps_the_bare_cefr_code():
    """Every stored row already uses "B1", so English must not be rewritten."""

    assert level_key("en", "B1") == "B1"
    assert level_key("en", "b1") == "B1"


def test_other_languages_are_prefixed_in_upper_case():
    # Upper case is not cosmetic: ~30 call sites normalise with `.upper()`, so
    # "NO:B1".upper() must be itself or those guards reject Norwegian levels.
    assert level_key("no", "B1") == "NO:B1"
    assert level_key("no", "B1").upper() == level_key("no", "B1")


def test_a_level_key_round_trips():
    for language in LANGUAGE_LEVELS:
        for cefr in LANGUAGE_LEVELS[language]:
            key = level_key(language, cefr)
            assert level_language(key) == language
            assert level_cefr(key) == cefr


def test_normalise_accepts_any_spelling():
    assert normalise_level("no:b1") == "NO:B1"
    assert normalise_level("NO:B1") == "NO:B1"
    assert normalise_level("b1") == "B1"
    assert normalise_level("  ") == ""


def test_every_language_level_is_a_valid_code():
    assert set(LEVEL_CODES) == {level_key(lang, c) for lang in LANGUAGE_LEVELS for c in LANGUAGE_LEVELS[lang]}
    assert set(levels_for("no")) == {"NO:A1", "NO:A2", "NO:B1", "NO:B2", "NO:C1"}
    # English runs the full range: the A1 grammar guide ships with the app, even
    # though Cambridge sells no A1 exam.
    assert set(levels_for("en")) == {"A1", "A2", "B1", "B2", "C1", "C2"}


def test_level_directories_do_not_collide():
    assert level_dir_name("B1") == "levels/B1"
    assert level_dir_name("NO:B1") == "norwegian/levels/B1"


# ---------------------------------------------------------------------------
# Isolation between the two languages
# ---------------------------------------------------------------------------


def test_the_catalogue_lists_both_languages(client: TestClient):
    levels = client.get("/api/levels").json()
    by_language: dict[str, set[str]] = {}
    for level in levels:
        by_language.setdefault(level["language"], set()).add(level["code"])

    assert by_language["en"] == set(levels_for("en"))
    assert by_language["no"] == set(levels_for("no"))


def test_topics_belong_to_exactly_one_language(client: TestClient):
    norwegian = client.get("/api/topics", params={"level": "NO:B1"}).json()
    english = client.get("/api/topics", params={"level": "B1"}).json()

    assert norwegian, "the Norwegian pilot catalogue should have topics"
    assert english
    norwegian_ids = {topic["id"] for topic in norwegian}
    english_ids = {topic["id"] for topic in english}
    assert not norwegian_ids & english_ids, "a topic must not appear in both languages"
    assert all(topic_id.startswith("NO_") for topic_id in norwegian_ids)


def test_a_topic_is_refused_at_a_level_of_the_other_language(client: TestClient):
    """The generator must not accept "NO_PERFECT_TENSE" as an English topic."""

    response = client.post(
        "/api/exercises/generate",
        json={"level": "B1", "topic_id": "NO_PERFECT_TENSE", "exercise_type": "MULTIPLE_CHOICE"},
    )

    # A bad topic for the level is a client error, not a validation surprise.
    assert response.status_code == 400
    assert "NO_PERFECT_TENSE" in response.text


def test_norskprove_has_no_use_of_english_or_word_formation(client: TestClient):
    for level in levels_for("no"):
        sections = client.get(f"/api/exams/{level}").json()["structure"]["sections"]
        skills = {section["skill"] for section in sections}
        assert skills == {"READING", "LISTENING", "WRITING", "SPEAKING"}

        declared = set()
        for section in sections:
            for part in section.get("parts", []):
                declared.update(part.get("exercise_types") or [])
        assert "WORD_FORMATION" not in declared
        assert "KEY_WORD_TRANSFORMATION" not in declared


# ---------------------------------------------------------------------------
# Validation and prompts
# ---------------------------------------------------------------------------


def _item(**overrides: object) -> dict[str, object]:
    item = {
        "prompt": "Hvilken setning er korrekt?",
        "options": ["Jeg liker kaffe.", "Jeg kaffe liker.", "Liker jeg kaffe."],
        "answer": "Jeg liker kaffe.",
        "explanation": "Verbet står på andre plass.",
    }
    item.update(overrides)
    return item


def _exercise(**overrides: object) -> dict[str, object]:
    exercise = {
        "title": "Ordstilling",
        "level": "B1",
        "skill": "READING",
        "exercise_type": "MULTIPLE_CHOICE",
        "difficulty": 2,
        "instructions": "Velg riktig setning.",
        "topics": ["NO_V2_WORD_ORDER"],
        "items": [_item()],
    }
    exercise.update(overrides)
    return exercise


def test_the_validator_compares_cefr_bands_not_keys():
    """The model is asked for "B1"; the stored key is "NO:B1"."""

    result = validate_exercise(
        _exercise(level="B1"),
        expected_level="NO:B1",
        expected_type="MULTIPLE_CHOICE",
        known_topic_ids={"NO_V2_WORD_ORDER"},
    )

    assert result.valid, [issue.message for issue in result.errors]


def test_the_validator_refuses_use_of_english_in_norwegian():
    result = validate_exercise(
        _exercise(skill="USE_OF_ENGLISH"),
        expected_level="NO:B1",
        expected_type="MULTIPLE_CHOICE",
    )

    assert not result.valid
    assert any(issue.code == "skill_not_in_language" for issue in result.errors)


def test_the_norwegian_prompt_names_norskprove_and_offers_no_key_word_slot():
    english = prompts.system_instructions("en")
    norwegian = prompts.system_instructions("no")

    assert "Cambridge English" in english
    assert "KEY_WORD_TRANSFORMATION" in english
    assert "key_word" in english

    assert "Norskprøven" in norwegian
    assert "KEY_WORD_TRANSFORMATION" not in norwegian
    assert "key_word" not in norwegian
    assert "Norwegian" in norwegian
    # The level enum must be the Norwegian bands, which start at A1.
    assert '"A1"' in norwegian


def test_the_prompt_names_the_band_not_the_internal_key():
    request = prompts.GenerationRequest(
        level="NO:B1",
        topic_id="NO_PERFECT_TENSE",
        topic_name="Perfect tense",
        exercise_type="MULTIPLE_CHOICE",
    )
    built = prompts.build_prompt(request)

    assert "NO:B1" not in built
    assert "Level: B1" in built
    assert "Norskprøven" in built


# ---------------------------------------------------------------------------
# Profiles
# ---------------------------------------------------------------------------


def test_a_profile_can_study_norwegian(client: TestClient):
    created = client.post(
        "/api/profiles",
        json={"display_name": "Norsk elev", "preferred_language": "no", "preferred_level": "NO:B1"},
    )
    assert created.status_code == 201, created.text
    profile = created.json()
    assert profile["preferred_language"] == "no"
    assert profile["preferred_level"] == "NO:B1"


def test_changing_language_moves_the_level_with_it(client: TestClient):
    """ "B1" English and "NO:B1" Norwegian are different levels, not one."""

    created = client.post(
        "/api/profiles",
        json={"display_name": "Switcher", "preferred_language": "en", "preferred_level": "B1"},
    ).json()

    updated = client.patch(
        f"/api/profiles/{created['id']}", json={"preferred_language": "no"}
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["preferred_language"] == "no"
    assert body["preferred_level"] == "NO:B1"

    back = client.patch(f"/api/profiles/{created['id']}", json={"preferred_language": "en"})
    assert back.json()["preferred_level"] == "B1"


def test_each_language_remembers_its_own_level(client: TestClient):
    """Choosing a band in one language must not overwrite the other language.

    One ``preferred_level`` could only hold one band, so moving English to C1 and
    then Norwegian to B1 used to leave both languages on B1.
    """

    created = client.post(
        "/api/profiles",
        json={"display_name": "Two languages", "preferred_language": "en", "preferred_level": "C1"},
    ).json()
    assert created["preferred_level"] == "C1"
    assert created["level_by_language"] == {"en": "C1"}

    to_norwegian = client.patch(
        f"/api/profiles/{created['id']}", json={"preferred_language": "no"}
    ).json()
    # English had C1; Norwegian has no C1 in... it does, so it inherits C1.
    assert to_norwegian["preferred_language"] == "no"
    assert to_norwegian["preferred_level"] == "NO:C1"

    # Now pick a different band in Norwegian.
    lowered = client.patch(
        f"/api/profiles/{created['id']}", json={"preferred_level": "NO:A1"}
    ).json()
    assert lowered["level_by_language"] == {"en": "C1", "no": "NO:A1"}

    # Switching back must restore English C1, not carry Norwegian A1 across.
    back = client.patch(
        f"/api/profiles/{created['id']}", json={"preferred_language": "en"}
    ).json()
    assert back["preferred_level"] == "C1"
    assert back["level_by_language"] == {"en": "C1", "no": "NO:A1"}


def test_switching_to_norwegian_avoids_a_band_norwegian_does_not_offer(client: TestClient):
    """Norskprøven stops at C1; a C2 English learner must not land on C2."""

    created = client.post(
        "/api/profiles",
        json={"display_name": "C2 learner", "preferred_language": "en", "preferred_level": "C2"},
    ).json()

    switched = client.patch(
        f"/api/profiles/{created['id']}", json={"preferred_language": "no"}
    ).json()

    assert switched["preferred_level"] in {"NO:A1", "NO:A2", "NO:B1", "NO:B2", "NO:C1"}
    assert switched["preferred_level"] == "NO:A1", "the lowest band Norwegian offers"


def test_switching_language_clears_an_exam_goal_from_the_other_one(isolated_client: TestClient):
    """A profile cannot be "C1 English, preparing Norskprøven A1".

    The exam goal is language-scoped, so moving to another language must drop a
    goal that language does not offer instead of leaving a contradictory pair on
    the dashboard.
    """

    profile_id = isolated_client.get("/api/profiles/me").json()["profile"]["id"]
    with SessionLocal() as db:
        user = db.get(User, profile_id)
        user.preferred_language = "en"
        user.preferred_level = "C1"
        user.level_by_language = {"en": "C1"}
        user.target_exam = "NORSKPROVE_A1"
        db.commit()

    switched = isolated_client.patch(
        f"/api/profiles/{profile_id}", json={"preferred_level": "C1"}
    ).json()

    assert switched["preferred_language"] == "en"
    assert switched["target_exam"] is None


def test_an_exam_goal_must_belong_to_the_profiles_language(isolated_client: TestClient):
    profile_id = isolated_client.get("/api/profiles/me").json()["profile"]["id"]
    with SessionLocal() as db:
        user = db.get(User, profile_id)
        user.preferred_language = "en"
        user.preferred_level = "B1"
        user.level_by_language = {"en": "B1"}
        db.commit()

    response = isolated_client.patch(
        f"/api/profiles/{profile_id}", json={"target_exam": "NORSKPROVE_B1"}
    )

    assert response.status_code == 422


def test_a_matching_exam_goal_is_kept(isolated_client: TestClient):
    profile_id = isolated_client.get("/api/profiles/me").json()["profile"]["id"]
    with SessionLocal() as db:
        user = db.get(User, profile_id)
        user.preferred_language = "en"
        user.preferred_level = "C1"
        user.level_by_language = {"en": "C1"}
        db.commit()

    updated = isolated_client.patch(
        f"/api/profiles/{profile_id}", json={"target_exam": "C1_ADVANCED"}
    ).json()

    assert updated["target_exam"] == "C1_ADVANCED"


def test_the_theme_belongs_to_the_profile(isolated_client: TestClient):
    """Two learners on one device keep different themes."""

    first = isolated_client.get("/api/profiles/me").json()["profile"]
    assert first["theme"] == "system"

    updated = isolated_client.patch(
        f"/api/profiles/{first['id']}", json={"theme": "dark", "accent": "plum"}
    ).json()
    assert updated["theme"] == "dark"
    assert updated["accent"] == "plum"

    second = isolated_client.post("/api/profiles", json={"display_name": "Other theme"}).json()
    assert second["theme"] == "system", "a new profile must not inherit the first one's theme"
    assert second["accent"] == "teal"

    # Creating a profile switches the active cookie, so go back to the first one
    # and re-read it: that proves the value was stored, not merely echoed back.
    isolated_client.post(f"/api/profiles/{first['id']}/select")
    reread = isolated_client.get("/api/profiles/me").json()["profile"]
    assert reread["id"] == first["id"]
    assert (reread["theme"], reread["accent"]) == ("dark", "plum")


def test_an_unknown_theme_is_refused(isolated_client: TestClient):
    """An invalid value would leave the page unstyled, so it is rejected."""

    profile_id = isolated_client.get("/api/profiles/me").json()["profile"]["id"]

    bad_theme = isolated_client.patch(
        f"/api/profiles/{profile_id}", json={"theme": "sepia"}
    )
    bad_accent = isolated_client.patch(
        f"/api/profiles/{profile_id}", json={"accent": "neon"}
    )

    assert bad_theme.status_code == 422
    assert bad_accent.status_code == 422


def test_a_profile_cannot_claim_an_unknown_language(client: TestClient):
    created = client.post("/api/profiles", json={"display_name": "Bad lang"}).json()

    response = client.patch(
        f"/api/profiles/{created['id']}", json={"preferred_language": "kl"}
    )

    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Data integrity
# ---------------------------------------------------------------------------


def _seed_attempt(profile_id: int, *, level: str, title: str, topic_id: str) -> str:
    """Store one exercise and one answered attempt, without a model.

    Written straight to the database so the test can create attempts in two
    languages deterministically: the stub provider cannot write a Norwegian
    exercise, and the point here is the filter, not the generation.
    """

    from uuid import uuid4

    from app.models import AnswerKey, Exercise, ExerciseItem

    exercise_id = uuid4().hex
    with SessionLocal() as db:
        db.add(
            Exercise(
                id=exercise_id,
                level_code=level,
                skill="READING",
                exercise_type="MULTIPLE_CHOICE",
                title=title,
                instructions="Choose one.",
                difficulty=2,
                topic_ids=[topic_id],
            )
        )
        item = ExerciseItem(
            id=f"{exercise_id}-1",
            exercise_id=exercise_id,
            position=1,
            item_type="MULTIPLE_CHOICE",
            prompt="Pick one.",
            options=["a", "b"],
            metadata_json={},
        )
        item.answer_key = AnswerKey(accepted_answers=["a"], explanation="a")
        db.add(item)
        db.add(
            Attempt(
                id=uuid4().hex,
                user_id=profile_id,
                exercise_id=exercise_id,
                item_id=f"{exercise_id}-1",
                topic_ids=[topic_id],
                answer="a",
                is_correct=True,
                score=1.0,
                max_score=1.0,
                feedback="ok",
            )
        )
        db.commit()
    return exercise_id


def test_the_dashboard_reports_one_language_only(isolated_client: TestClient):
    """KPIs and activity are per language, proved with attempts in both.

    A profile that has practised both languages must see only the active one’s
    activity; without the filter its list mixed the two and its accuracy
    averaged two different exams.
    """

    profile_id = isolated_client.get("/api/profiles/me").json()["profile"]["id"]

    english_id = _seed_attempt(
        profile_id, level="B1", title="English activity", topic_id="PAST_PERFECT"
    )
    norwegian_id = _seed_attempt(
        profile_id, level="NO:A1", title="Norsk aktivitet", topic_id="NO_V2_WORD_ORDER"
    )

    english = isolated_client.get("/api/progress/summary", params={"level": "B1"}).json()
    norwegian = isolated_client.get("/api/progress/summary", params={"level": "NO:A1"}).json()

    assert english["totals"]["attempts"] == 1
    assert norwegian["totals"]["attempts"] == 1

    english_ids = {row["exercise_id"] for row in english["recent_activities"]}
    norwegian_ids = {row["exercise_id"] for row in norwegian["recent_activities"]}
    assert english_ids == {english_id}
    assert norwegian_ids == {norwegian_id}
    assert english_ids.isdisjoint(norwegian_ids)

    # The history endpoint leaks too if it is not scoped, so check it as well.
    english_history = isolated_client.get("/api/attempts", params={"level": "B1"}).json()
    assert {row["exercise_id"] for row in english_history} == {english_id}


def _all_attempts(profile_id: int) -> int:
    with SessionLocal() as db:
        return int(
            db.scalar(select(func.count(Attempt.id)).where(Attempt.user_id == profile_id)) or 0
        )


def _profile_id(client: TestClient) -> int:
    return client.get("/api/profiles/me").json()["profile"]["id"]


def test_history_without_a_level_stays_in_one_language(isolated_client: TestClient):
    """The Historial screen asks for a level, but the endpoint must not leak
    when a caller omits it."""

    profile_id = isolated_client.get("/api/profiles/me").json()["profile"]["id"]
    with SessionLocal() as db:
        user = db.get(User, profile_id)
        user.preferred_language = "no"
        user.preferred_level = "NO:A1"
        user.level_by_language = {"no": "NO:A1"}
        db.commit()

    _seed_attempt(profile_id, level="NO:A1", title="Norsk", topic_id="NO_V2_WORD_ORDER")
    _seed_attempt(profile_id, level="B1", title="English", topic_id="PAST_PERFECT")

    rows = isolated_client.get("/api/attempts").json()

    assert rows, "the Norwegian attempt should be listed"
    assert all(":" in row["level"] for row in rows), [row["level"] for row in rows]


def test_norwegian_topics_only_declare_their_own_levels():
    with SessionLocal() as db:
        topics = [
            topic
            for topic in db.scalars(select(Topic).where(Topic.active.is_(True))).all()
            if topic.id.startswith("NO_")
        ]

    assert topics
    for topic in topics:
        assert topic.levels, f"{topic.id} has no levels"
        assert all(level_language(level) == "no" for level in topic.levels), topic.levels


@pytest.mark.parametrize("level", levels_for("no"))
def test_every_norwegian_level_has_a_practicable_catalogue(level: str):
    with SessionLocal() as db:
        topics = [
            topic
            for topic in db.scalars(select(Topic).where(Topic.active.is_(True))).all()
            if level in (topic.levels or [])
        ]

    assert topics, f"{level} has no topics"
    for topic in topics:
        # Nothing may promise a Cambridge-only format in a Norwegian level.
        assert "KEY_WORD_TRANSFORMATION" not in (topic.exercise_types or [])
        assert "WORD_FORMATION" not in (topic.exercise_types or [])
