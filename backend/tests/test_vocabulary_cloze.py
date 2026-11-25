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
    """A model that plays back scripted answers and counts its calls.

    Writing one exercise costs two calls: one to write the sentence and one to
    check that only a single option fits. Tests that only care about the writing
    pass can leave the script short and the player repeats the last answer.
    """

    name = "fake"
    model = "fake-v1"

    def __init__(self, payload: object) -> None:
        self.script: list[object] = payload if isinstance(payload, list) else [payload]
        self.calls = 0
        self.prompts: list[str] = []

    def complete_json(self, prompt: str, *, system: str | None = None) -> object:
        index = min(self.calls, len(self.script) - 1)
        self.calls += 1
        self.prompts.append(prompt)
        answer = self.script[index]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _answer_letter(entry_id: int) -> str:
    """The letter the answer occupies in the verification prompt.

    The options are the answer plus three distractors, rotated by the entry id, so
    the answer is not always "A". A checker that always says "A" must not pass.
    """

    return "ABCD"[(-entry_id) % 4]


def _passing_check(entry_id: int) -> dict[str, object]:
    """The verification pass agreeing that only the answer fits."""

    return {"fitting": [_answer_letter(entry_id)]}


def _check_with_two_fitting(entry_id: int) -> dict[str, object]:
    letters = [letter for letter in "ABCD" if letter != _answer_letter(entry_id)]
    return {"fitting": [_answer_letter(entry_id), letters[0]]}


class _SentenceProvider:
    """A model that writes a usable exercise for whatever word it is given.

    Needed by the prefetch tests, which write several cards in one go: a scripted
    provider would run out of answers and start returning the verification reply
    for a generation request.
    """

    name = "fake"
    model = "fake-v1"

    def __init__(self) -> None:
        self.calls = 0
        self.words: list[str] = []
        self.checks = 0

    def complete_json(self, prompt: str, *, system: str | None = None) -> object:
        self.calls += 1
        if "Headword:" in prompt:
            headword = prompt.split("Headword:", 1)[1].split("\n", 1)[0].strip()
            self.words.append(headword)
            return {
                "sentence": "They finally managed to ___ it after weeks of arguing.",
                "answer": headword,
                "distractors": ["whisper", "kettle", "delay"],
            }
        self.checks += 1
        # Report every letter that carries the intended answer, whatever slot the
        # rotation put it in.
        fitting = [
            letter
            for letter, line in zip("ABCD", prompt.split("Options:\n", 1)[1].split("\n"))
            if line.split(". ", 1)[-1].strip() == self.words[self.checks - 1]
        ]
        return {"fitting": fitting or ["A"]}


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
        provider = _Provider([_good(entry), _passing_check(entry_id)])

        first = cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )
        calls_after_first = provider.calls
        second = cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )

    try:
        assert provider.calls == calls_after_first, "the sentence is stored, not regenerated"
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


# ---------------------------------------------------------------------------
# Single-answer verification
# ---------------------------------------------------------------------------


def test_an_exercise_where_two_options_fit_is_rejected(client):
    """The reported defect: "The apple is ___" offered both red and blue."""

    entry_id = _entry(pos="adjective")
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        good = _good(entry)
        provider = _Provider(
            [
                good,
                _check_with_two_fitting(entry_id),
                good,
                _check_with_two_fitting(entry_id),
            ]
        )

        with pytest.raises(vocab.VocabularyError) as error:
            cloze_service.build_or_get(
                db, entry_id=entry_id, settings=get_settings(), provider=provider
            )

        assert error.value.code == "provider_error"
        assert "single correct answer" in str(error.value)
        assert provider.calls == cloze_service.MAX_ATTEMPTS * 2
        assert db.scalar(
            select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
        ) is None, "an ambiguous exercise is never stored"
    _drop(entry_id)


def test_an_option_that_also_fits_is_replaced_instead_of_the_whole_sentence(client):
    """A good sentence with one bad option is repaired, not thrown away."""

    entry_id = _entry(pos="adjective")
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        provider = _Provider(
            [
                _good(entry),
                _check_with_two_fitting(entry_id),
                # The repair pass, offering options that are not already in play.
                {"distractors": ["table", "banner"]},
                _passing_check(entry_id),
            ]
        )

        body = cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )

    try:
        assert body["sentence"] == _good(entry)["sentence"], "the sentence was kept"
        assert len(body["options"]) == 4
        assert body["option_count"] == 4
        with SessionLocal() as db:
            stored = db.scalar(
                select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
            )
        distractors = json.loads(stored.distractors)
        assert len(distractors) == 3
        assert "table" in distractors, "the replacement was used"
    finally:
        _drop(entry_id)


def test_a_wholly_bad_generation_is_retried(client):
    """When the sentence itself is unusable, a new one is written."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        provider = _Provider(
            [
                {"sentence": "No gap at all.", "answer": "x", "distractors": ["a", "b", "c"]},
                _good(entry),
                _passing_check(entry_id),
            ]
        )

        body = cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )

    try:
        assert body["sentence"] == _good(entry)["sentence"]
        assert provider.calls == 3, "one bad shape, then a good one and its check"
    finally:
        _drop(entry_id)


def test_an_unreadable_check_accepts_the_exercise(client):
    """A flaky checker must not make the whole mode unusable."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        provider = _Provider([_good(entry), {"unexpected": "shape"}])

        body = cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )

    try:
        assert body["sentence"]
        assert provider.calls == 2
    finally:
        _drop(entry_id)


def test_a_checker_that_always_says_a_does_not_pass(client):
    """The positional bias this exists to catch.

    With the answer pinned to slot A, a lazy checker that always replies "A"
    looks correct. Rotating the options makes that reply wrong for three words in
    four, so the exercise is rejected and rewritten instead of stored broken.
    """

    # An entry whose rotation puts the answer anywhere but A.
    candidate = None
    for _ in range(4):
        entry_id = _entry()
        if _answer_letter(entry_id) != "A":
            candidate = entry_id
            break
        _drop(entry_id)
    assert candidate is not None, "one of four ids must rotate the answer off slot A"

    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, candidate)
        lazy = {"fitting": ["A"]}
        provider = _Provider([_good(entry), lazy, _good(entry), lazy])

        with pytest.raises(vocab.VocabularyError):
            cloze_service.build_or_get(
                db, entry_id=candidate, settings=get_settings(), provider=provider
            )
    _drop(candidate)


def test_a_checker_that_omits_the_answer_is_rejected(client):
    """If the intended answer is not reported as fitting, the sentence is wrong."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        letters = [letter for letter in "ABCD" if letter != _answer_letter(entry_id)]
        provider = _Provider(
            [
                _good(entry),
                {"fitting": letters[:1]},
                _good(entry),
                {"fitting": letters[:1]},
            ]
        )
        with pytest.raises(vocab.VocabularyError):
            cloze_service.build_or_get(
                db, entry_id=entry_id, settings=get_settings(), provider=provider
            )
    _drop(entry_id)


def test_answering_an_unknown_word_is_404(client):
    response = client.post(
        "/api/vocabulary/999999/cloze/answer", json={"choice": "x"}
    )
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Hard mode
# ---------------------------------------------------------------------------


def test_the_hard_exercise_is_stored_beside_the_standard_one(client):
    """Turning the option on must not replace the sentence the learner had."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        provider = _Provider(
            [
                _good(entry),
                _passing_check(entry_id),
                _good(entry),
                _passing_check(entry_id),
            ]
        )

        standard = cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )
        hard = cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            difficulty="hard",
            provider=provider,
        )
        rows = db.scalars(
            select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
        ).all()
        # Both are still there, so switching back costs nothing.
        again = cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )

    try:
        assert standard["difficulty"] == "standard"
        assert hard["difficulty"] == "hard"
        assert {row.difficulty for row in rows} == {"standard", "hard"}
        assert again["sentence"] == standard["sentence"]
    finally:
        _drop(entry_id)


def test_the_hard_prompt_asks_for_plausible_wrong_options(client):
    """The point of the mode is that elimination does not work."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        provider = _Provider(
            [
                _good(entry),
                _passing_check(entry_id),
                _good(entry),
                _passing_check(entry_id),
            ]
        )
        cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            difficulty="hard",
            provider=provider,
        )
        standard_prompt = provider.prompts[0]

    try:
        assert "grammatically possible in the gap" in standard_prompt
        assert "eliminating absurd" in standard_prompt
        # None of the standard mode's "rule it out immediately" wording leaks in.
        assert "cannot work in that sentence at all" not in standard_prompt
        assert "one that is a real trap" not in standard_prompt
    finally:
        _drop(entry_id)


def test_the_hard_prompt_forbids_options_that_would_also_fit(client):
    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        provider = _Provider(
            [
                _good(entry),
                _passing_check(entry_id),
                _good(entry),
                _passing_check(entry_id),
            ]
        )
        cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            difficulty="hard",
            provider=provider,
        )
        prompt = provider.prompts[0]

    try:
        assert "would also make the sentence" in prompt
        assert "precise, subtle reason" in prompt
    finally:
        _drop(entry_id)


def test_grading_needs_the_difficulty_it_was_written_for(client):
    """A hard sentence must not be graded against the standard one."""

    entry_id = _entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        display = entry.display
        provider = _Provider([_good(entry), _passing_check(entry_id)])
        cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )

    try:
        with SessionLocal() as db:
            profile = db.get(User, _profile_id(client))
            with pytest.raises(vocab.VocabularyError) as error:
                cloze_service.answer(
                    db,
                    profile,
                    entry_id=entry_id,
                    choice=display,
                    difficulty="hard",
                )
        assert error.value.code == "cloze_missing"
    finally:
        _drop(entry_id)


def test_an_unknown_difficulty_is_refused(client):
    entry_id = _entry()
    try:
        with SessionLocal() as db:
            with pytest.raises(vocab.VocabularyError) as error:
                cloze_service.build_or_get(
                    db,
                    entry_id=entry_id,
                    settings=get_settings(),
                    difficulty="impossible",
                )
        assert error.value.code == "invalid_difficulty"
    finally:
        _drop(entry_id)


def test_resetting_one_difficulty_keeps_the_other(client):
    entry_id = _entry()
    with SessionLocal() as db:
        entry_name = db.get(VocabularyEntry, entry_id).display
        provider = _Provider(
            [
                _good(db.get(VocabularyEntry, entry_id)),
                _passing_check(entry_id),
                _good(db.get(VocabularyEntry, entry_id)),
                _passing_check(entry_id),
            ]
        )
        cloze_service.build_or_get(
            db, entry_id=entry_id, settings=get_settings(), provider=provider
        )
        cloze_service.build_or_get(
            db,
            entry_id=entry_id,
            settings=get_settings(),
            difficulty="hard",
            provider=provider,
        )

        cloze_service.reset(db, entry_id=entry_id, difficulty="hard")
        remaining = db.scalars(
            select(VocabularyCloze).where(VocabularyCloze.entry_id == entry_id)
        ).all()

    try:
        assert [row.difficulty for row in remaining] == ["standard"], entry_name
    finally:
        _drop(entry_id)


def test_the_api_serves_each_difficulty_separately(client, monkeypatch):
    """The endpoint the screen calls must honour ``difficulty``."""

    entry_id = _entry(pos="verb")
    provider = _SentenceProvider()
    monkeypatch.setattr(cloze_service, "get_provider", lambda settings: provider)

    try:
        standard = client.get(f"/api/vocabulary/{entry_id}/cloze").json()
        hard = client.get(
            f"/api/vocabulary/{entry_id}/cloze", params={"difficulty": "hard"}
        ).json()
        rejected = client.get(
            f"/api/vocabulary/{entry_id}/cloze", params={"difficulty": "impossible"}
        )

        assert standard["difficulty"] == "standard"
        assert hard["difficulty"] == "hard"
        assert rejected.status_code == 400
    finally:
        _drop(entry_id)


# ---------------------------------------------------------------------------
# Prefetch
# ---------------------------------------------------------------------------


def test_prefetch_writes_the_upcoming_sentences(client, monkeypatch):
    """The next cards must be ready before the learner reaches them."""

    ids = [_entry(pos="verb") for _ in range(3)]
    provider = _SentenceProvider()

    monkeypatch.setattr(cloze_service, "get_provider", lambda settings: provider)
    try:
        written = cloze_service.prefetch(ids)

        assert written == 3
        assert provider.checks == 3, "every card was checked before being stored"
        with SessionLocal() as db:
            for entry_id in ids:
                stored = db.scalar(
                    select(VocabularyCloze).where(
                        VocabularyCloze.entry_id == entry_id
                    )
                )
                assert stored is not None, "every queued card got a sentence"
                entry = db.get(VocabularyEntry, entry_id)
                assert stored.answer == entry.display
    finally:
        for entry_id in ids:
            _drop(entry_id)


def test_prefetch_skips_a_sentence_that_already_exists(client, monkeypatch):
    """Preloading must never pay twice for the same word."""

    ids = [_entry(), _entry()]
    _with_cloze(ids[0])
    provider = _Provider({})
    with SessionLocal() as db:
        provider.script = [_good(db.get(VocabularyEntry, ids[1])), _passing_check(ids[1])]

    monkeypatch.setattr(cloze_service, "get_provider", lambda settings: provider)
    try:
        assert cloze_service.prefetch(ids) == 1
        # Two calls for the one card that needed writing, none for the other.
        assert provider.calls == 2
        with SessionLocal() as db:
            first = db.scalar(
                select(VocabularyCloze).where(VocabularyCloze.entry_id == ids[0])
            )
        assert first is not None, "the existing sentence was left alone"
    finally:
        for entry_id in ids:
            _drop(entry_id)


def test_prefetch_is_bounded_to_the_next_few_cards(client, monkeypatch):
    """Abandoning a session must not pay for the whole list."""

    ids = [_entry() for _ in range(8)]
    provider = _SentenceProvider()

    monkeypatch.setattr(cloze_service, "get_provider", lambda settings: provider)
    try:
        written = cloze_service.prefetch(ids)

        assert written == cloze_service.PREFETCH_AHEAD
        assert len(provider.words) == cloze_service.PREFETCH_AHEAD
        with SessionLocal() as db:
            assert len(db.scalars(select(VocabularyCloze)).all()) == (
                cloze_service.PREFETCH_AHEAD
            ), "only the next few, not all eight"
    finally:
        for entry_id in ids:
            _drop(entry_id)


def test_prefetch_never_raises_when_the_provider_fails(client, monkeypatch):
    """Nobody is waiting for a prefetch, so it must fail silently."""

    ids = [_entry()]
    provider = _Provider(RuntimeError("provider exploded"))
    monkeypatch.setattr(cloze_service, "get_provider", lambda settings: provider)
    try:
        assert cloze_service.prefetch(ids) == 0
    finally:
        for entry_id in ids:
            _drop(entry_id)


def test_prefetch_is_a_no_op_without_a_provider_that_writes_json(client, monkeypatch):
    ids = [_entry()]

    class _ExerciseOnly:
        name = "exercise-only"
        model = "v1"

    monkeypatch.setattr(cloze_service, "get_provider", lambda settings: _ExerciseOnly())
    try:
        assert cloze_service.prefetch(ids) == 0
    finally:
        for entry_id in ids:
            _drop(entry_id)


def test_prefetch_endpoint_queues_only_what_it_can_use(client):
    """The queue is capped at the window, whatever the client sends."""

    oversized = list(range(1, cloze_service.PREFETCH_AHEAD + 5))
    response = client.post("/api/vocabulary/cloze/prefetch", json={"entry_ids": oversized})

    assert response.status_code == 200
    assert response.json()["queued"] == cloze_service.PREFETCH_AHEAD


def test_prefetch_endpoint_accepts_an_empty_queue(client):
    response = client.post("/api/vocabulary/cloze/prefetch", json={"entry_ids": []})

    assert response.status_code == 200
    assert response.json()["queued"] == 0


def test_a_card_waits_for_a_sentence_another_request_is_writing(client, monkeypatch):
    """The prefetch and the click on the next card must share one model call.

    The learner should get the sentence after a short pause, not an error saying
    it is still being written: they did nothing wrong.
    """

    entry_id = _entry()
    provider = _Provider({})
    with SessionLocal() as db:
        provider.script = [_good(db.get(VocabularyEntry, entry_id)), _passing_check(entry_id)]

    try:
        with SessionLocal() as db:
            # Claim the word as the prefetch would, and write it from another
            # session while this one is waiting.
            assert cloze_service._claim(entry_id, "standard")
            try:
                with SessionLocal() as writer:
                    cloze_service._write(
                        writer,
                        writer.get(VocabularyEntry, entry_id),
                        provider,
                        "standard",
                    )
                body = cloze_service.build_or_get(
                    db, entry_id=entry_id, settings=get_settings()
                )
            finally:
                cloze_service._release(entry_id, "standard")

        assert body["entry_id"] == entry_id
        assert body["sentence"]
        # The waiting request must not have run its own generation pass.
        writer_calls = 2
        assert provider.calls == writer_calls
    finally:
        _drop(entry_id)
