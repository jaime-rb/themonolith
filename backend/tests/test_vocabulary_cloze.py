"""Fill-the-gap exercises: generation, validation and grading.

The suite never calls a model. A fake provider returns whatever each test needs,
which is also how the validation branches get exercised: half of these tests are
about rejecting a sentence that would teach the wrong thing.
"""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.models import User, VocabularyCloze, VocabularyEntry, VocabularyState
from app.services import vocabulary as vocab
from app.services import vocabulary_cloze as cloze_service


class _Provider:
    """A model that returns one fixed payload and counts its calls."""

    name = "fake"
    model = "fake-v1"

    def __init__(self, payload: object) -> None:
        self.payload = payload
        self.calls = 0
        self.prompts: list[str] = []

    def complete_json(self, prompt: str, *, system: str | None = None) -> object:
        self.calls += 1
        self.prompts.append(prompt)
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


def _good(entry: VocabularyEntry) -> dict[str, object]:
    return {
        "sentence": f"They decided to {cloze_service.CLOZE_GAP} the old factory.",
        "answer": entry.display,
        "distractors": ["whisper", "kettle", "delay"],
    }


def _entry(level: str = "B2", pos: str = "verb") -> int:
    word = f"gap-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        entry = VocabularyEntry(
            word_key=word,
            display=word,
            part_of_speech=pos,
            guideword="",
            cefr_level=level,
            definition="To destroy something completely.",
            source="test",
            active=True,
        )
        db.add(entry)
        db.commit()
        return entry.id


def _drop(entry_id: int) -> None:
    with SessionLocal() as db:
        db.query(VocabularyCloze).filter(VocabularyCloze.entry_id == entry_id).delete()
        db.query(VocabularyState).filter(VocabularyState.entry_id == entry_id).delete()
        db.query(VocabularyEntry).filter(VocabularyEntry.id == entry_id).delete()
        db.commit()


def _profile_id(client) -> int:
    return client.get("/api/profiles/me").json()["profile"]["id"]


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


def test_cloze_is_written_once_and_reused(client):
    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        provider = _Provider(_good(entry))

        first = cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )
        second = cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )

    try:
        assert provider.calls == 1, "the sentence is stored, not regenerated"
        assert first["sentence"] == second["sentence"]
        assert first["options"] == second["options"] or set(first["options"]) == set(
            second["options"]
        )
        assert first["source"] == "ai:fake/fake-v1"
    finally:
        _drop(entry_id)


def test_cloze_offers_four_options_including_the_answer(client):
    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        body = cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            provider=_Provider(_good(entry)),
        )

    try:
        assert body["option_count"] == 4
        assert len(body["options"]) == 4
        assert len(set(body["options"])) == 4, "no repeated option"
        with SessionLocal() as db:
            answer = db.scalar(
                select(VocabularyCloze.answer).where(
                    VocabularyCloze.entry_id == entry_id
                )
            )
        assert answer in body["options"]
    finally:
        _drop(entry_id)


def test_cloze_hides_the_answer_until_it_is_answered(client):
    """The word is the answer, so sending it with the exercise gives it away."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        body = cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            provider=_Provider(_good(entry)),
        )

    try:
        assert "word" not in body
        assert "answer" not in body
        assert entry.display not in body["sentence"]
    finally:
        _drop(entry_id)


def test_options_are_shuffled_so_the_answer_is_not_always_first(client):
    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        provider = _Provider(_good(entry))
        cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )
        positions = {
            cloze_service.build_or_get(
                db, entry_id=entry_id, settings=get_settings(), provider=provider
            )["options"].index(entry.display)
            for _ in range(12)
        }

    try:
        assert len(positions) > 1, "the answer should not sit in the same slot every time"
    finally:
        _drop(entry_id)


@pytest.mark.parametrize(
    "payload, reason",
    [
        ({"sentence": "No gap here.", "answer": "x", "distractors": ["a", "b", "c"]}, "gap"),
        (
            {"sentence": "A ___ b.", "answer": "x" * 80, "distractors": ["a", "b", "c"]},
            "answer too long to be an option",
        ),
        ({"sentence": "A ___ b.", "answer": "x", "distractors": ["a", "b"]}, "three"),
        ({"sentence": "A ___ b.", "answer": "x", "distractors": "nope"}, "options"),
        ("not a dict", "object"),
    ],
)
def test_a_broken_sentence_is_rejected_instead_of_stored(client, payload, reason):
    entry_id = _entry()
    with SessionLocal() as db:
        provider = _Provider(payload)
        with pytest.raises(vocab.VocabularyError) as error:
            cloze_service.build_or_get(
                db, entry_id=entry_id, settings=get_settings(), provider=provider
            )

        assert error.value.code == "provider_error"
        assert db.scalar(
            select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
        ) is None, "nothing is stored when the exercise is unusable"
    _drop(entry_id)


def test_a_sentence_that_still_contains_the_answer_is_rejected(client):
    """A gap with the word printed elsewhere is not a gap."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        payload = {
            "sentence": f"The {entry.display} was clear: they will ___ it.",
            "answer": entry.display,
            "distractors": ["whisper", "kettle", "delay"],
        }
        with pytest.raises(vocab.VocabularyError):
            cloze_service.build_or_get(
                db, entry_id=entry_id, settings=get_settings(), provider=_Provider(payload)
            )
    _drop(entry_id)


def test_a_repeated_option_is_dropped_and_the_set_rejected(client):
    """Two identical buttons would leave three real choices, not four."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        payload = _good(entry)
        payload["distractors"] = ["whisper", "whisper", "delay"]
        with pytest.raises(vocab.VocabularyError):
            cloze_service.build_or_get(
                db, entry_id=entry_id, settings=get_settings(), provider=_Provider(payload)
            )
    _drop(entry_id)


def test_a_provider_without_json_is_reported_as_unsupported(client):
    entry_id = _entry()

    class _ExerciseOnly:
        name = "exercise-only"
        model = "v1"

    try:
        with SessionLocal() as db:
            with pytest.raises(vocab.VocabularyError) as error:
                cloze_service.build_or_get(
                    db, entry_id=entry_id, settings=get_settings(), provider=_ExerciseOnly()
                )
        assert error.value.code == "provider_unsupported"
    finally:
        _drop(entry_id)


# ---------------------------------------------------------------------------
# Grading
# ---------------------------------------------------------------------------


def _with_cloze(entry_id: int) -> None:
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            provider=_Provider(_good(entry)),
        )


def test_a_right_answer_counts_as_known_and_grows_the_interval(client):
    entry_id = _entry()
    _with_cloze(entry_id)
    try:
        with SessionLocal() as db:
            entry = db.get(VocabularyEntry, entry_id)
            user = db.get(User, _profile_id(client))
            body = cloze_service.answer(
                db, user, entry_id=entry_id, choice=entry.display
            )

        assert body["correct"] is True
        assert body["word"] == entry.display
        assert body["review"]["reviews"] == 1
        assert body["review"]["correct"] == 1
        assert body["review"]["status"] == "learning"
    finally:
        _drop(entry_id)


def test_a_wrong_answer_counts_as_forgot(client):
    entry_id = _entry()
    _with_cloze(entry_id)
    try:
        with SessionLocal() as db:
            user = db.get(User, _profile_id(client))
            body = cloze_service.answer(db, user, entry_id=entry_id, choice="kettle")

        assert body["correct"] is False
        assert body["answer"] != "kettle"
        assert body["review"]["reviews"] == 1
        assert body["review"]["correct"] == 0
        assert body["review"]["lapses"] == 1
    finally:
        _drop(entry_id)


def test_grading_ignores_case_and_spacing(client):
    """A learner typing "Delay " got the answer right and must be scored so."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            provider=_Provider(
                {
                    **_good(entry),
                    "answer": "Delay",
                    "distractors": ["whisper", "kettle", "banner"],
                }
            ),
        )
        user = db.get(User, _profile_id(client))
        body = cloze_service.answer(db, user, entry_id=entry_id, choice="  delay ")
    try:
        assert body["correct"] is True
    finally:
        _drop(entry_id)


def test_an_omitted_answer_falls_back_to_the_headword(client):
    """The exercise is for that word, so a missing answer is not ambiguous."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        body = cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            provider=_Provider(
                {
                    "sentence": f"They will {cloze_service.CLOZE_GAP} the old factory.",
                    "distractors": ["whisper", "kettle", "delay"],
                }
            ),
        )
        user = db.get(User, _profile_id(client))
        graded = cloze_service.answer(db, user, entry_id=entry_id, choice=entry.display)
    try:
        assert entry.display in body["options"]
        assert graded["correct"] is True
    finally:
        _drop(entry_id)


def test_answering_without_an_exercise_is_refused(client):
    entry_id = _entry()
    try:
        with SessionLocal() as db:
            user = db.get(User, _profile_id(client))
            with pytest.raises(vocab.VocabularyError) as error:
                cloze_service.answer(db, user, entry_id=entry_id, choice="x")
        assert error.value.code == "cloze_missing"
    finally:
        _drop(entry_id)


def test_reset_forgets_the_sentence_so_a_new_one_can_be_written(client):
    entry_id = _entry()
    _with_cloze(entry_id)
    try:
        with SessionLocal() as db:
            assert db.scalar(
                select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
            ) is not None
        with SessionLocal() as db:
            cloze_service.reset(db, entry_id=entry_id)
        with SessionLocal() as db:
            assert db.scalar(
                select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
            ) is None
    finally:
        _drop(entry_id)


def test_the_stored_distractors_survive_a_round_trip(client):
    entry_id = _entry()
    _with_cloze(entry_id)
    try:
        with SessionLocal() as db:
            cloze = db.scalar(
                select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
            )
            stored = json.loads(cloze.distractors)
        assert stored == ["whisper", "kettle", "delay"]
    finally:
        _drop(entry_id)


# ---------------------------------------------------------------------------
# HTTP surface
# ---------------------------------------------------------------------------


def test_the_stub_provider_reports_the_exercise_as_unsupported(client):
    """Without a real provider the exercise must fail loudly, not invent one."""

    entry_id = _entry()
    try:
        response = client.get(f"/api/vocabulary/{entry_id}/cloze")
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "provider_unsupported"
    finally:
        _drop(entry_id)


def test_cloze_for_an_unknown_word_is_404(client):
    response = client.get("/api/vocabulary/999999/cloze")
    assert response.status_code == 404


def test_answering_an_unknown_word_is_404(client):
    response = client.post(
        "/api/vocabulary/999999/cloze/answer", json={"choice": "x"}
    )
    assert response.status_code == 404
