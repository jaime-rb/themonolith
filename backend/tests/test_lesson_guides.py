"""Guide-driven lessons: listing, cached explanations and topic-less practice.

These tests exercise the contract the screen depends on:

* the syllabus is returned in file order, per language, and a language with no
  guide is a 404 rather than an empty list;
* an explanation is generated once and then read from the database;
* every block is practicable — including the 40% the exercise catalogue has no
  topic for, which generates a topic-less exercise tagged with the block;
* "last practised" comes from attempts on that block and never leaks between
  profiles.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import get_settings
from app.engines.exercise import generator as generator_module
from app.engines.exercise.llm.base import GeneratedExercise, GenerationRequest
from app.engines.exercise.validator import validate_exercise
from sqlalchemy import select

from app.models import Attempt, Exercise
from app.db import SessionLocal
from app.services import topic_explanations
from conftest import create_profile

GUIDES = Path(__file__).resolve().parents[2] / "data" / "lessons" / "en"


class FakeTextProvider:
    """Stands in for the model when an explanation is requested."""

    name = "fake"
    model = "fake-text-1"

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def complete_text(self, prompt: str, *, system: str | None = None) -> str:
        self.prompts.append(prompt)
        return (
            "### 1. What is it?\nA short answer.\n\n"
            "### 2. Form\nsubject + verb\n\n"
            "### 3. Uses\nEveryday use.\n\n"
            "### 4. Examples\n- She **is reading**.\n\n"
            "### 5. Common mistakes\nI am agree -> I agree.\n\n"
            "### 6. Remember\nKeep it simple.\n"
        )


class FakeExerciseProvider:
    """Returns one valid multiple-choice item and records the request."""

    name = "fake"
    model = "fake-exercise-1"

    def __init__(self) -> None:
        self.requests: list[GenerationRequest] = []

    def generate_exercise(self, request: GenerationRequest) -> GeneratedExercise:
        self.requests.append(request)
        return GeneratedExercise(
            payload={
                "title": "Practice",
                # Echo the request: a hardcoded B1 failed validation for every
                # Norwegian block, and USE_OF_ENGLISH is not examined there.
                "level": request.level,
                "skill": "READING",
                "exercise_type": request.exercise_type,
                "part": None,
                "difficulty": 2,
                "instructions": "Choose the correct option.",
                "context": None,
                # Mirrors a real model: it names the topic it was given, and
                # leaves the array empty when there is none.
                "topics": [request.topic_id] if request.topic_id else [],
                "items": [
                    {
                        "prompt": "Look at those clouds. It ___ rain.",
                        "options": ["will", "wont", "shall", "is"],
                        "answer": "will",
                        # Lesson practice asks for one contrast item; marking it
                        # also exercises the metadata round-trip below.
                        "tests_contrast": True,
                        "contrast_with": "present continuous",
                        "explanation": (
                            "A prediction based on evidence uses will. The present "
                            "continuous is for arrangements already decided, which "
                            "this is not."
                        ),
                    }
                ],
            },
            provider="fake",
            model="fake-exercise-1",
        )


def _guide(level: str) -> dict[str, Any]:
    return json.loads((GUIDES / f"{level}.json").read_text(encoding="utf-8"))


def _first_unmapped_slug(level: str) -> str:
    for category in _guide(level)["categories"]:
        for block in category["blocks"]:
            if block["topic_id"] is None:
                return str(block["slug"])
    raise AssertionError(f"{level} has no block without a catalogue topic")


# --- Listing ---------------------------------------------------------------


def test_the_syllabus_lists_every_level_in_cefr_order(client: TestClient):
    payload = client.get("/api/lessons/guides", params={"language": "en"}).json()

    assert payload["language"] == "en"
    assert payload["levels"] == ["A1", "A2", "B1", "B2", "C1"]
    assert [section["level"] for section in payload["sections"]] == payload["levels"]


def test_blocks_keep_the_order_the_guide_wrote_them_in(client: TestClient):
    """The guide's order is the teaching order; sorting it would change the course."""

    payload = client.get(
        "/api/lessons/guides", params={"language": "en", "level": "B1"}
    ).json()
    section = payload["sections"][0]
    guide = _guide("B1")

    assert [category["name"] for category in section["categories"]] == [
        category["name"] for category in guide["categories"]
    ]
    first_category, first_guide_category = (
        section["categories"][0],
        guide["categories"][0],
    )
    assert [block["topic"] for block in first_category["blocks"]] == [
        block["topic"] for block in first_guide_category["blocks"]
    ]
    assert [block["slug"] for block in first_category["blocks"]] == [
        block["slug"] for block in first_guide_category["blocks"]
    ]


def test_a_language_without_any_guide_is_not_found(fresh_client: TestClient):
    """A language with no guide files is a 404, not an empty syllabus.

    English and Norwegian both ship guides now, so this is checked at the service
    level: the route only accepts languages the app knows, and any of those has
    at least one guide.
    """

    from app.config import get_settings

    with SessionLocal() as db:
        try:
            topic_explanations.list_guides(
                db, get_settings(), language="de", user_id=None
            )
        except topic_explanations.GuideError as exc:
            assert exc.code == "not_found"
        else:
            raise AssertionError("a language with no guide must not list anything")


def test_the_listing_works_before_a_profile_exists(fresh_client: TestClient):
    """The syllabus is content, so the screen can open before signing in."""

    response = fresh_client.get("/api/lessons/guides", params={"language": "en"})

    assert response.status_code == 200
    blocks = response.json()["sections"][0]["categories"][0]["blocks"]
    assert all(block["last_practised_at"] is None for block in blocks)


# --- Explanations ----------------------------------------------------------


def test_an_explanation_is_generated_once_and_then_read_from_the_database(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    provider = FakeTextProvider()
    monkeypatch.setattr(topic_explanations, "get_provider", lambda settings: provider)

    generated = client.post(
        "/api/lessons/guides/B1/present-continuous/explain",
        params={"language": "en"},
    )
    assert generated.status_code == 200, generated.text
    assert generated.json()["generated"] is True
    assert len(provider.prompts) == 1

    # Reading it back must not call the model a second time.
    cached = client.get(
        "/api/lessons/guides/B1/present-continuous", params={"language": "en"}
    )
    assert cached.status_code == 200
    assert cached.json()["markdown"] == generated.json()["markdown"]
    assert len(provider.prompts) == 1, "a cached explanation must not be regenerated"


def test_an_unknown_block_is_not_found_instead_of_inventing_one(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    provider = FakeTextProvider()
    monkeypatch.setattr(topic_explanations, "get_provider", lambda settings: provider)

    response = client.post(
        "/api/lessons/guides/B2/not-a-real-block/explain", params={"language": "en"}
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "not_found"
    assert provider.prompts == [], "an unknown block must not reach the model"


def test_the_prompt_carries_the_level_the_block_and_all_six_sections(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    provider = FakeTextProvider()
    monkeypatch.setattr(topic_explanations, "get_provider", lambda settings: provider)

    client.post(
        "/api/lessons/guides/B1/present-continuous/explain",
        params={"language": "en", "force": "true"},
    )

    prompt = provider.prompts[-1]
    assert "**Level:** B1" in prompt
    assert "**Grammar topic:** Present Continuous" in prompt
    for heading in (
        "### 1. What is it?",
        "### 2. Form",
        "### 3. Uses",
        "### 4. Examples",
        "### 5. Common mistakes",
        "### 6. Remember",
    ):
        assert heading in prompt


def test_a_provider_that_cannot_write_text_is_reported_clearly(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    class ExerciseOnly:
        name = "stub"
        model = "curated-stub-v1"

    monkeypatch.setattr(topic_explanations, "get_provider", lambda settings: ExerciseOnly())

    response = client.post(
        "/api/lessons/guides/B1/present-continuous/explain",
        params={"language": "en", "force": "true"},
    )

    assert response.status_code == 503
    assert "cannot write free text" in response.json()["detail"]["message"]


# --- Formats ---------------------------------------------------------------


def test_a_block_reports_the_formats_it_can_be_practised_in(client: TestClient):
    """The selector is built from this list, so it must never be empty."""

    payload = client.get(
        "/api/lessons/guides/B1/present-simple", params={"language": "en"}
    ).json()

    formats = payload["exercise_types"]
    assert formats, "a block must offer at least one format"
    assert formats[0] == "MULTIPLE_CHOICE", "the catalogue declares it first"
    # No pool-based format: lesson practice renders one item at a time.
    assert "MATCHING" not in formats
    assert "GAPPED_TEXT" not in formats


def test_a_norwegian_block_does_not_exist_in_the_english_guide(client: TestClient):
    """The client used to send the header language instead of the block's own.

    A Norwegian block opened while English was selected asked for
    `language=en`; the English A1 guide has no such slug, so the learner saw an
    error rather than an exercise. The client now derives the language from the
    block's level key, and this test pins what the wrong pair does: it is not
    silently answered with English content.
    """

    response = client.get(
        "/api/lessons/guides/NO:A1/regla-v2", params={"language": "en"}
    )

    assert response.status_code in (400, 404)


def test_norwegian_blocks_offer_more_than_one_format(client: TestClient):
    """Every Norwegian block used to report one format, which hid the selector.

    The Norwegian catalogue declares multiple choice, true/false, matching and
    gapped text; the first two are per-item, so both can be practised here.
    """

    payload = client.get(
        "/api/lessons/guides/NO:A1/regla-v2", params={"language": "no"}
    ).json()

    formats = payload["exercise_types"]
    assert len(formats) > 1, formats
    assert "MULTIPLE_CHOICE" in formats
    assert "TRUE_FALSE" in formats
    # Shared-pool formats stay out until the item contract can express them.
    assert "MATCHING" not in formats
    assert "GAPPED_TEXT" not in formats


def test_the_formats_follow_the_catalogue_topic(client: TestClient):
    """A lexical topic may lead with word formation, not with multiple choice."""

    payload = client.get(
        "/api/lessons/guides/B1/prefixes", params={"language": "en"}
    ).json()

    assert payload["exercise_types"][0] == "WORD_FORMATION"


def test_the_offline_bank_narrows_the_formats_to_what_it_can_serve(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """A chip that returns 503 is worse than a chip that is not there."""

    # `get_settings` is cached and returns one object, so patching the attribute
    # reaches the route without rebuilding the app.
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_provider", "stub", raising=False)

    payload = client.get(
        "/api/lessons/guides/B1/present-simple", params={"language": "en"}
    ).json()

    # The curated bank has only multiple choice for PRESENT_TENSES, so the
    # open-cloze option must not be offered under the stub provider.
    assert payload["exercise_types"] == ["MULTIPLE_CHOICE"]


def test_practice_honours_the_requested_format(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    provider = FakeExerciseProvider()
    monkeypatch.setattr(generator_module, "get_provider", lambda settings: provider)

    response = client.post(
        "/api/lessons/guides/B1/present-simple/practice",
        params={"language": "en"},
        json={"exercise_type": "OPEN_CLOZE"},
    )

    assert response.status_code == 200, response.text
    assert provider.requests[-1].exercise_type == "OPEN_CLOZE"
    assert response.json()["exercise_type"] == "OPEN_CLOZE"

# --- Practice --------------------------------------------------------------


def test_a_block_without_a_catalogue_topic_still_produces_practice(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """40% of the guide has no matching topic; those blocks must still be usable."""

    provider = FakeExerciseProvider()
    monkeypatch.setattr(generator_module, "get_provider", lambda settings: provider)
    slug = _first_unmapped_slug("B1")

    response = client.post(
        f"/api/lessons/guides/B1/{slug}/practice", params={"language": "en"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["topics"] == [], "a topic-less exercise must not claim a topic"

    with SessionLocal() as db:
        exercise = db.get(Exercise, body["id"])
        assert exercise is not None
        assert exercise.guide_block == f"en:B1:{slug}"
        assert exercise.topic_ids == []

    # The block name and its subtopics must reach the model, or the exercise
    # could be about anything the model likes.
    request = provider.requests[-1]
    assert request.topic_id is None
    assert request.block_label == "Will and Won't"
    assert request.focus, "the block's subtopics must be sent as the focus"


def test_a_block_with_a_catalogue_topic_practises_that_topic(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    provider = FakeExerciseProvider()
    monkeypatch.setattr(generator_module, "get_provider", lambda settings: provider)

    response = client.post(
        "/api/lessons/guides/B1/present-continuous/practice", params={"language": "en"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["topics"] == ["PRESENT_TENSES"]
    request = provider.requests[-1]
    assert request.topic_id == "PRESENT_TENSES"
    # The contrast marker is metadata for the correction screen, never part of
    # the prompt: announcing it would give the answer away.
    item = response.json()["items"][0]
    assert item["metadata"]["tests_contrast"] is True
    assert item["metadata"]["contrast_with"] == "present continuous"
    # The block's own subtopics win over the topic's broader requirements,
    # otherwise "Present Continuous" produced present perfect items.
    assert request.focus == [
        "Actions happening now",
        "Temporary situations",
        "Future arrangements",
        "Changing situations",
        "Verbs not normally used in continuous forms",
    ]


def test_last_practised_comes_from_attempts_on_that_block_and_never_leaks(
    client: TestClient, fresh_client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    provider = FakeExerciseProvider()
    monkeypatch.setattr(generator_module, "get_provider", lambda settings: provider)
    slug = _first_unmapped_slug("B1")

    practice = client.post(
        f"/api/lessons/guides/B1/{slug}/practice", params={"language": "en"}
    ).json()
    before = client.get(
        "/api/lessons/guides", params={"language": "en", "level": "B1"}
    ).json()
    assert _last_practised(before, slug) is None

    submitted = client.post(
        "/api/attempts",
        json={
            "exercise_id": practice["id"],
            "answers": [
                {"item_id": item["id"], "answer": "will"} for item in practice["items"]
            ],
        },
    )
    assert submitted.status_code == 200, submitted.text
    with SessionLocal() as db:
        assert db.query(Attempt).count() > 0

    after = client.get(
        "/api/lessons/guides", params={"language": "en", "level": "B1"}
    ).json()
    assert _last_practised(after, slug) is not None
    # Only the block that was practised reports a date.
    practised = [
        block["topic"]
        for category in after["sections"][0]["categories"]
        for block in category["blocks"]
        if block["last_practised_at"]
    ]
    assert practised == ["Will and Won't"]

    # A second profile shares the machine but not its progress.
    create_profile(fresh_client, "Other learner")
    other = fresh_client.get(
        "/api/lessons/guides", params={"language": "en", "level": "B1"}
    ).json()
    assert _last_practised(other, slug) is None


def _last_practised(payload: dict[str, Any], slug: str) -> str | None:
    for category in payload["sections"][0]["categories"]:
        for block in category["blocks"]:
            if block["slug"] == slug:
                return block["last_practised_at"]
    raise AssertionError(f"block '{slug}' is missing from the listing")


# --- Validator -------------------------------------------------------------


def test_the_validator_refuses_a_topic_less_exercise_unless_asked():
    """The relaxation must be explicit, so ordinary practice still needs a topic."""

    payload = {
        "title": "Practice",
        "level": "B1",
        "skill": "USE_OF_ENGLISH",
        "exercise_type": "MULTIPLE_CHOICE",
        "difficulty": 2,
        "instructions": "Choose the correct option.",
        "topics": [],
        "items": [
            {
                "prompt": "It ___ rain.",
                "options": ["will", "wont"],
                "answer": "will",
                "explanation": "A prediction uses will.",
            }
        ],
    }

    strict = validate_exercise(payload, expected_level="B1")
    assert not strict.valid
    assert any(issue.code == "missing_topics" for issue in strict.errors)

    relaxed = validate_exercise(payload, expected_level="B1", require_topics=False)
    assert relaxed.valid, [issue.code for issue in relaxed.errors]


# --- Guide files -----------------------------------------------------------


def test_every_guide_block_has_a_unique_slug_and_a_level_matching_its_file():
    """The guide files are content, but a corrupt one would show a broken list.

    Slugs are the identity of a block in a URL, in the exercise tag and in the
    explanation cache key. A duplicate would silently make one block unreachable
    and share another's explanation, so it is checked at the source rather than
    discovered later.
    """

    problems: list[str] = []
    for path in sorted(GUIDES.glob("*.json")):
        guide = json.loads(path.read_text(encoding="utf-8"))
        if str(guide.get("level")).upper() != path.stem.upper():
            problems.append(f"{path.name}: level is {guide.get('level')}")
        slugs: set[str] = set()
        for category in guide["categories"]:
            for block in category["blocks"]:
                slug = block.get("slug")
                if not slug:
                    problems.append(f"{path.name}: '{block.get('topic')}' has no slug")
                elif slug in slugs:
                    problems.append(f"{path.name}: duplicate slug '{slug}'")
                slugs.add(str(slug))
                if not block.get("subtopics"):
                    problems.append(f"{path.name}: '{slug}' has no subtopics")

    assert problems == []


# --- One level at a time ---------------------------------------------------


def test_asking_for_a_level_returns_only_that_levels_syllabus(client: TestClient):
    """The screen shows the course being followed, not the whole library."""

    payload = client.get(
        "/api/lessons/guides", params={"language": "en", "level": "B2"}
    ).json()

    assert payload["levels"] == ["B2"]
    assert [section["level"] for section in payload["sections"]] == ["B2"]
    assert payload["requested_level"] == "B2"

    guide = _guide("B2")
    expected = [category["name"] for category in guide["categories"]]
    assert [category["name"] for category in payload["sections"][0]["categories"]] == expected

    # Nothing from another level may slip in: every block must carry the level
    # that was asked for, which is also what the practice link is built from.
    levels = {
        block["level"]
        for category in payload["sections"][0]["categories"]
        for block in category["blocks"]
    }
    assert levels == {"B2"}


def test_a_level_with_no_guide_lists_nothing_instead_of_failing(client: TestClient):
    """C2 has no grammar guide by design; that is not an error to show in red."""

    response = client.get(
        "/api/lessons/guides", params={"language": "en", "level": "C2"}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["sections"] == []
    assert body["levels"] == []
    assert body["requested_level"] == "C2"


def test_a_level_from_another_language_is_rejected(client: TestClient):
    response = client.get(
        "/api/lessons/guides", params={"language": "en", "level": "NO:B1"}
    )

    assert response.status_code == 400
    assert "not a level of en" in response.json()["detail"]["message"]


def test_a_norwegian_level_key_filters_the_same_way(client: TestClient):
    """A prefixed key must not be mistaken for a band.

    The guide is looked up by band inside a language folder, so "NO:A2" has to
    read "no/A2.json" and return only that level.
    """

    payload = client.get(
        "/api/lessons/guides", params={"language": "no", "level": "NO:A2"}
    ).json()

    assert payload["levels"] == ["NO:A2"]
    assert payload["requested_level"] == "NO:A2"
    levels = {
        block["level"]
        for category in payload["sections"][0]["categories"]
        for block in category["blocks"]
    }
    assert levels == {"NO:A2"}

    # B1 has no Norwegian guide yet: an empty listing, not an error.
    empty = client.get(
        "/api/lessons/guides", params={"language": "no", "level": "NO:B1"}
    ).json()
    assert empty["sections"] == []
    assert empty["requested_level"] == "NO:B1"


# --- Lesson / Extra tagging ------------------------------------------------


def test_topics_are_tagged_lesson_or_extra_from_the_guide(client: TestClient):
    """The practice list says whether a topic has theory behind it.

    A topic counts as "Lesson" when a guide block maps to it or a hand-written
    lesson covers it; everything else is practice-only, which is what "Extra"
    means. Both cases must appear, or the tag would be a constant.
    """

    topics = client.get("/api/topics", params={"level": "B1"}).json()
    assert topics, "B1 should have practice topics"

    by_id = {topic["id"]: topic["has_lesson"] for topic in topics}
    # PRESENT_TENSES is taught by the B1 guide (the "Present Simple" block maps
    # to it). A topic with no guide block must be reported as Extra, otherwise
    # the flag would be true for everything and mean nothing.
    assert by_id["PRESENT_TENSES"] is True
    assert any(value is False for value in by_id.values()), "expected some Extra topics"
    assert any(value is True for value in by_id.values())


def test_a_topic_with_a_lesson_is_tagged_at_its_own_level(client: TestClient):
    """The guide is per level, so the tag is computed per level too."""

    b1 = {
        topic["id"]: topic["has_lesson"]
        for topic in client.get("/api/topics", params={"level": "B1"}).json()
    }
    a2 = {
        topic["id"]: topic["has_lesson"]
        for topic in client.get("/api/topics", params={"level": "A2"}).json()
    }

    # HE_THERE_IS is an A2 topic, so the A2 guide covers it; the B1 guide does
    # not have to, and the tag must follow the level that was asked for.
    assert a2["THERE_IS_THERE_ARE"] is True
    assert b1["PRESENT_TENSES"] is True


# --- Norwegian -------------------------------------------------------------


NORWEGIAN_GUIDES = GUIDES.parent / "no"


def _norwegian_blocks(client: TestClient, level: str = "NO:A1") -> list[dict]:
    payload = client.get(
        "/api/lessons/guides", params={"language": "no", "level": level}
    ).json()
    return [
        block
        for section in payload["sections"]
        for category in section["categories"]
        for block in category["blocks"]
    ]


def test_the_norwegian_guides_are_listed_with_their_descriptions(client: TestClient):
    """The Norwegian guides describe each block instead of listing subtopics."""

    blocks = _norwegian_blocks(client, "NO:A1")
    guide = json.loads((NORWEGIAN_GUIDES / "A1.json").read_text(encoding="utf-8"))
    expected = sum(len(category["blocks"]) for category in guide["categories"])

    assert len(blocks) == expected == 77
    assert all(block["subtopics"] == [] for block in blocks)
    assert all(block["description"] for block in blocks)
    assert all(block["level"] == "NO:A1" for block in blocks)


def test_norwegian_blocks_map_to_norwegian_topics_only(client: TestClient):
    """A Norwegian block must never be linked to an English topic id."""

    blocks = _norwegian_blocks(client, "NO:A2")
    mapped = {block["topic_id"] for block in blocks if block["topic_id"]}
    assert mapped, "expected some Norwegian blocks to map to a catalogue topic"
    assert all(topic_id.startswith("NO_") for topic_id in mapped), mapped


def test_the_norwegian_explanation_prompt_is_norwegian_not_english():
    en = topic_explanations.explanation_prompt("en")
    no = topic_explanations.explanation_prompt("no")

    assert "Cambridge English" in en
    assert "Cambridge" not in no
    assert "Norskprøven" in no
    assert "bokmål" in no
    # Same six sections, or the renderer and the learner get a different lesson.
    for heading in ("### 1.", "### 2.", "### 3.", "### 4.", "### 5.", "### 6."):
        assert heading in no


def test_a_norwegian_block_is_explained_and_cached_under_its_language(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    provider = FakeTextProvider()
    monkeypatch.setattr(topic_explanations, "get_provider", lambda settings: provider)

    generated = client.post(
        "/api/lessons/guides/NO:A1/genero-de-los-sustantivos/explain",
        params={"language": "no"},
    )

    assert generated.status_code == 200, generated.text
    assert "Norskprøven" in provider.prompts[-1]
    assert "**Tema gramatical:** Género de los sustantivos" in provider.prompts[-1]

    with SessionLocal() as db:
        row = db.scalar(
            select(topic_explanations.TopicExplanation).where(
                topic_explanations.TopicExplanation.language == "no",
                topic_explanations.TopicExplanation.level_code == "NO:A1",
                topic_explanations.TopicExplanation.topic_key
                == "genero-de-los-sustantivos",
            )
        )
        assert row is not None


def test_a_norwegian_block_practises_its_description(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    """With no subtopics, the description is what the exercise is aimed at."""

    provider = FakeExerciseProvider()
    monkeypatch.setattr(generator_module, "get_provider", lambda settings: provider)

    blocks = _norwegian_blocks(client, "NO:A1")
    block = next(entry for entry in blocks if not entry["topic_id"])

    response = client.post(
        f"/api/lessons/guides/NO:A1/{block['slug']}/practice", params={"language": "no"}
    )

    assert response.status_code == 200, response.text
    request = provider.requests[-1]
    assert request.focus == [block["description"]]
    assert request.block_label == block["topic"]
