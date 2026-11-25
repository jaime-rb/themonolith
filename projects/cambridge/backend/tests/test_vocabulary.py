"""Vocabulary review: importing, session building, grading and statistics.

The suite creates its own entries so it never depends on what was imported into
the developer's database. The importer is exercised through its function, not the
CLI, so a broken argument parser cannot hide a broken import.
"""

from __future__ import annotations

import csv
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.config import get_settings
from app.db import SessionLocal
from app.models import User, VocabularyEntry, VocabularyState
from app.services import vocabulary as service

import importlib.util

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "import_wordlist.py"
_spec = importlib.util.spec_from_file_location("import_wordlist", _SCRIPT)
importer = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(importer)


def _profile_id(client) -> int:
    return client.get("/api/profiles/me").json()["profile"]["id"]


@pytest.fixture()
def words():
    """Five entries across two levels, removed afterwards."""

    created: list[int] = []
    with SessionLocal() as db:
        samples = [
            ("climate", "B2", "noun", "vocabulary"),
            ("subsidy", "C1", "noun", "vocabulary"),
            ("pressing", "C1", "adjective", "vocabulary"),
            ("renewable energy", "B2", "phrase", "vocabulary"),
            ("abolish", "C2", "verb", "vocabulary"),
        ]
        for index, (word, level, pos, topic) in enumerate(samples):
            entry = VocabularyEntry(
                word_key=word,
                display=word,
                part_of_speech=pos,
                guideword="",
                cefr_level=level,
                topic=topic,
                source="test",
                active=True,
            )
            db.add(entry)
            db.flush()
            created.append(entry.id)
        db.commit()
    yield created
    with SessionLocal() as db:
        for entry_id in created:
            state = db.scalar(
                select(VocabularyState).where(VocabularyState.entry_id == entry_id)
            )
            if state:
                db.delete(state)
            entry = db.get(VocabularyEntry, entry_id)
            if entry:
                db.delete(entry)
        db.commit()


def _session(client, *levels):
    params = {"levels": ",".join(levels)} if levels else {}
    return client.get("/api/vocabulary/session", params=params).json()


def test_session_shows_one_card_per_phrase_across_levels(client):
    """The same phrase at two levels is two senses but must not be two cards.

    The card hides the meaning, so an A2 and a B2 ``at least`` side by side look
    like a duplicate. The sense closest to the learner's level is the one shown.
    """

    word = f"dup-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        ids = []
        for level in ("A1", "B1", "C2"):
            entry = VocabularyEntry(
                word_key=word,
                display=word,
                part_of_speech="phrase",
                guideword="",
                cefr_level=level,
                source="test",
                active=True,
            )
            db.add(entry)
            db.flush()
            ids.append(entry.id)
        db.commit()

    try:
        body = _session(client, "B1")
        cards = [card for card in body["cards"] if card["word_key"] == word]

        assert len(cards) == 1, "one card, not one per level"
        assert cards[0]["level"] == "B1", "the sense closest to the learner's level"
    finally:
        with SessionLocal() as db:
            for entry_id in ids:
                db.query(VocabularyState).filter(
                    VocabularyState.entry_id == entry_id
                ).delete()
                db.query(VocabularyEntry).filter(
                    VocabularyEntry.id == entry_id
                ).delete()
            db.commit()


def test_session_returns_cards_without_revealing_progress(client, words):
    body = _session(client, "C1")

    assert body["levels"] == ["C1"]
    assert body["cards"], "there should be cards at C1"
    card = body["cards"][0]
    assert {"id", "word", "level", "status", "reviews"} <= set(card)
    assert card["status"] == "new"
    assert card["reviews"] == 0


def test_session_reviews_exactly_the_selected_levels(client, words):
    """The selection is literal: B1,B2,C1 skips A2 and C2."""

    body = _session(client, "B1", "B2", "C1")

    assert body["levels"] == ["B1", "B2", "C1"]
    assert body["cards"], "the fixture has words at those levels"
    assert {card["level"] for card in body["cards"]} <= {"B1", "B2", "C1"}


def test_session_mixes_the_selected_levels(client, words):
    """A mixed selection has to show the mix, not only its hardest level."""

    body = client.get(
        "/api/vocabulary/session", params={"levels": "B2,C1", "limit": 6}
    ).json()

    levels = {card["level"] for card in body["cards"]}
    assert levels == {"B2", "C1"}, f"both levels should appear, got {levels}"


def test_session_defaults_to_the_profile_level_alone(client, words):
    """No selection means the configured level, not that level and everything below."""

    body = _session(client)

    assert len(body["levels"]) == 1
    assert body["levels"] == [client.get("/api/profiles/me").json()["profile"]["preferred_level"]]
    assert {card["level"] for card in body["cards"]} <= set(body["levels"])


def test_session_rejects_a_mixed_selection_with_an_unknown_level(client):
    response = client.get("/api/vocabulary/session", params={"levels": "B1,Z9"})

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "unknown_level"


def test_level_selection_keeps_the_easiest_sense_of_a_phrase(client):
    """With several levels chosen, one card appears, at the lowest of them."""

    word = f"multi-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        ids = []
        for level in ("A2", "C1", "C2"):
            entry = VocabularyEntry(
                word_key=word,
                display=word,
                part_of_speech="phrase",
                guideword="",
                cefr_level=level,
                source="test",
                active=True,
            )
            db.add(entry)
            db.flush()
            ids.append(entry.id)
        db.commit()

    try:
        body = _session(client, "C1", "C2")
        cards = [card for card in body["cards"] if card["word_key"] == word]

        assert len(cards) == 1, "one card, not one per level"
        assert cards[0]["level"] == "C1", "the easiest level of the selection"
    finally:
        with SessionLocal() as db:
            for entry_id in ids:
                db.query(VocabularyState).filter(
                    VocabularyState.entry_id == entry_id
                ).delete()
                db.query(VocabularyEntry).filter(
                    VocabularyEntry.id == entry_id
                ).delete()
            db.commit()


def test_session_respects_the_level_ceiling(client, words):
    b1 = _session(client, "B1")
    c1 = _session(client, "C1")

    assert b1["cards"] == [], "no A1/A2/B1 entries exist in this fixture"
    assert {card["level"] for card in c1["cards"]} <= {"A1", "A2", "B1", "B2", "C1"}
    assert all(card["level"] in {"B2", "C1"} for card in c1["cards"])


def test_known_word_gets_a_future_due_date(client, words):
    entry_id = words[0]

    reviewed = client.post(
        "/api/vocabulary/review", json={"entry_id": entry_id, "result": "known"}
    )

    assert reviewed.status_code == 200, reviewed.text
    body = reviewed.json()
    assert body["status"] == "learning"
    assert body["reviews"] == 1
    assert body["correct"] == 1
    assert body["interval_days"] >= 1
    due = datetime.fromisoformat(body["due_at"])
    assert due > datetime.now(UTC), "a known word must not be due immediately"


def test_forgot_word_returns_tomorrow_and_counts_a_lapse(client, words):
    entry_id = words[1]
    client.post("/api/vocabulary/review", json={"entry_id": entry_id, "result": "known"})

    body = client.post(
        "/api/vocabulary/review", json={"entry_id": entry_id, "result": "forgot"}
    ).json()

    assert body["lapses"] == 1
    assert body["reps"] == 0
    assert body["interval_days"] == 1.0
    assert body["correct"] == 1


def test_unsure_schedules_soon_without_a_lapse(client, words):
    entry_id = words[2]

    body = client.post(
        "/api/vocabulary/review", json={"entry_id": entry_id, "result": "unsure"}
    ).json()

    assert body["lapses"] == 0, "hesitation is not a failure"
    assert body["interval_days"] == 1.0
    assert body["correct"] == 0
    assert body["reviews"] == 0, "not a verdict, so it must not be scored either way"


def test_four_consecutive_successes_mark_the_word_known(client, words):
    entry_id = words[3]

    for _ in range(4):
        body = client.post(
            "/api/vocabulary/review", json={"entry_id": entry_id, "result": "known"}
        ).json()

    assert body["status"] == "known"
    assert body["reps"] == 4
    assert body["reviews"] == 4


def test_invalid_result_is_refused(client, words):
    response = client.post(
        "/api/vocabulary/review", json={"entry_id": words[0], "result": "maybe"}
    )

    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_result"


def test_unknown_word_is_refused(client):
    response = client.post(
        "/api/vocabulary/review", json={"entry_id": 10**9, "result": "known"}
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "not_found"


def test_reviewed_words_leave_the_new_queue(client, words, isolated_client):
    """A reviewed word must not come back as 'new' in the next session."""

    session = _session(isolated_client, "C1")
    first = session["cards"][0]
    isolated_client.post(
        "/api/vocabulary/review", json={"entry_id": first["id"], "result": "known"}
    )

    again = _session(isolated_client, "C1")
    assert all(card["id"] != first["id"] for card in again["cards"])


def test_dismiss_marks_known_and_counts_as_a_known_verdict(client, words):
    """"I already know it" is a claim of knowledge, so it is a known answer.

    Leaving dismissals out of the counters made accuracy ignore every word a
    confident learner skipped, which read as a broken 0%.
    """

    body = client.post(f"/api/vocabulary/{words[4]}/dismiss").json()

    assert body["status"] == "known"
    assert body["reviews"] == 1
    assert body["correct"] == 1
    assert body["interval_days"] == 60.0


def test_accuracy_counts_verdicts_and_ignores_not_sure(client, words, isolated_client):
    """Only definite answers move accuracy.

    The interface promises that "Not sure" carries no penalty, so it cannot be
    scored as a miss: a learner who admitted partial knowledge used to be unable
    to leave 0%.
    """

    # Entries this test owns, and the same client for the reviews and the figure,
    # so another test's history cannot shift the percentages.
    ids = [_bare_entry(level="A1") for _ in range(3)]

    def accuracy() -> float | None:
        return isolated_client.get(
            "/api/vocabulary/stats", params={"levels": "A1"}
        ).json()["accuracy"]

    try:
        assert accuracy() is None, "nothing judged yet, so there is no figure"

        isolated_client.post(
            "/api/vocabulary/review", json={"entry_id": ids[0], "result": "unsure"}
        )
        assert accuracy() is None, "not sure is not a verdict"

        isolated_client.post(
            "/api/vocabulary/review", json={"entry_id": ids[1], "result": "known"}
        )
        assert accuracy() == 100.0

        isolated_client.post(
            "/api/vocabulary/review", json={"entry_id": ids[2], "result": "forgot"}
        )
        assert accuracy() == 50.0, "one right, one wrong; the unsure answer is left out"
    finally:
        for entry_id in ids:
            _drop_entry(entry_id)


def test_accuracy_is_not_zero_for_a_learner_who_dismisses_everything(
    client, words, isolated_client
):
    """The reported bug: the figure sat at 0% for a normal learner."""

    session = _session(isolated_client, "C1")
    for card in session["cards"][:2]:
        isolated_client.post(f"/api/vocabulary/{card['id']}/dismiss")

    stats = isolated_client.get("/api/vocabulary/stats", params={"levels": "C1"}).json()

    assert stats["reviews"] == 2
    assert stats["accuracy"] == 100.0


def test_reset_removes_the_progress(client, words):
    entry_id = words[0]
    client.post("/api/vocabulary/review", json={"entry_id": entry_id, "result": "known"})

    body = client.delete(f"/api/vocabulary/{entry_id}/state").json()

    assert body["status"] == "new"
    assert body["reviews"] == 0


def test_stats_count_statuses_and_due_words(client, words, isolated_client):
    session = _session(isolated_client, "B1", "B2", "C1")
    known_id = session["cards"][0]["id"]
    isolated_client.post(
        "/api/vocabulary/review", json={"entry_id": known_id, "result": "known"}
    )

    stats = isolated_client.get(
        "/api/vocabulary/stats", params={"levels": "B1,B2,C1"}
    ).json()

    # The fixture has four entries at those levels; the C2 one is excluded.
    assert stats["levels"] == ["B1", "B2", "C1"]
    assert stats["total_words"] >= 4
    assert stats["learning"] >= 1
    assert stats["due_now"] == 0, "a reviewed word is due in the future"
    assert stats["coverage"] > 0


def test_due_word_appears_once_its_date_passes(client, words, isolated_client):
    session = _session(isolated_client, "C1")
    entry_id = session["cards"][0]["id"]
    isolated_client.post(
        "/api/vocabulary/review", json={"entry_id": entry_id, "result": "forgot"}
    )

    with SessionLocal() as db:
        state = db.scalar(
            select(VocabularyState).where(VocabularyState.entry_id == entry_id)
        )
        state.due_at = datetime.now(UTC) - timedelta(days=1)
        db.commit()

    again = _session(isolated_client, "C1")
    due_ids = [card["id"] for card in again["cards"] if card["status"] == "learning"]
    assert entry_id in due_ids
    assert again["due_count"] >= 1


def test_words_list_filters_by_level_and_status(client, words):
    by_level = client.get("/api/vocabulary/words", params={"level": "C2"}).json()

    assert by_level["words"], "C2 has entries in the fixture"
    assert all(word["level"] == "C2" for word in by_level["words"])

    learning = client.get("/api/vocabulary/words", params={"status": "known"}).json()
    assert all(word["status"] == "known" for word in learning["words"])


def test_words_list_supports_search(client, words):
    body = client.get("/api/vocabulary/words", params={"q": "clim"}).json()
    assert any("clim" in word["word"] for word in body["words"])


def test_invalid_status_filter_is_refused(client):
    response = client.get("/api/vocabulary/words", params={"status": "maybe"})
    assert response.status_code == 400


def test_unknown_level_in_session_is_refused(client):
    response = client.get("/api/vocabulary/session", params={"level": "Z9"})
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "unknown_level"


def test_progress_is_per_profile(client, words, other_profile_client, isolated_client):
    session = _session(isolated_client, "C1")
    entry_id = session["cards"][0]["id"]
    isolated_client.post(
        "/api/vocabulary/review", json={"entry_id": entry_id, "result": "known"}
    )

    other = other_profile_client.get("/api/vocabulary/words", params={"q": ""}).json()
    matching = [word for word in other["words"] if word["id"] == entry_id]
    assert matching and matching[0]["status"] == "new", "progress must not leak"


# ---------------------------------------------------------------------------
# Importer
# ---------------------------------------------------------------------------


def _write(tmp_path: Path, rows: list[dict[str, str]], delimiter: str = ",") -> Path:
    path = tmp_path / "words.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def test_import_needs_word_and_level_columns(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("term,category\nfoo,B1\n", encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        importer.read_rows(path, ",")
    assert "word" in str(error.value)


def test_import_reports_skipped_and_duplicate_rows(tmp_path):
    rows, unknown = importer.read_rows(
        _write(
            tmp_path,
            [
                {"word": "climate", "level": "B2", "pos": "noun"},
                {"word": "", "level": "B2", "pos": "noun"},
                {"word": "quiet", "level": "Q9", "pos": "adjective"},
                {"word": "climate", "level": "B2", "pos": "noun"},
            ],
        ),
        ",",
    )

    report = importer.import_rows(
        rows, source="test", source_ref=None, dry_run=True, deactivate_missing=False
    )

    assert report["rows"] == 4
    assert report["accepted"] == 1, "one usable sense after cleaning and de-duplication"
    assert report["skipped"] == 2
    assert report["duplicates"] == 1
    assert report["by_level"] == {"B2": 1}


def test_import_dry_run_writes_nothing(tmp_path, words):
    rows, _ = importer.read_rows(
        _write(tmp_path, [{"word": "dryrun-test-word", "level": "B2", "pos": "noun"}]), ","
    )

    importer.import_rows(
        rows, source="test", source_ref=None, dry_run=True, deactivate_missing=False
    )

    with SessionLocal() as db:
        assert (
            db.scalar(
                select(VocabularyEntry).where(
                    VocabularyEntry.word_key == "dryrun-test-word"
                )
            )
            is None
        )


def test_import_keeps_the_same_sense_at_different_levels(tmp_path):
    """A phrase listed at two levels is two senses, not one row to overwrite.

    ``at least`` is A2, B1 and B2 in the EVP, and ``a bit`` is A2 and B2. When the
    unique key left the level out, the import kept only the last level and the
    learner never saw the others.
    """

    source = f"test-{uuid.uuid4().hex[:8]}"
    word = f"{source}-phrase"
    rows, _ = importer.read_rows(
        _write(
            tmp_path,
            [
                {"word": word, "level": "A2", "pos": "phrase"},
                {"word": word, "level": "B1", "pos": "phrase"},
                {"word": word, "level": "B2", "pos": "phrase"},
            ],
        ),
        ",",
    )

    report = importer.import_rows(
        rows, source=source, source_ref=None, dry_run=False, deactivate_missing=False
    )

    assert report["created"] == 3, "same word, same pos, three levels"
    assert report["duplicates"] == 0

    with SessionLocal() as db:
        levels = sorted(
            db.scalars(
                select(VocabularyEntry.cefr_level).where(VocabularyEntry.word_key == word)
            ).all()
        )
        assert levels == ["A2", "B1", "B2"]

        for entry in db.scalars(
            select(VocabularyEntry).where(VocabularyEntry.word_key == word)
        ).all():
            db.delete(entry)
        db.commit()


def test_import_creates_updates_and_deactivates(tmp_path, words):
    # A unique source per run: leftovers from a previous failed run must not be
    # counted as "missing from this file".
    source = f"test-{uuid.uuid4().hex[:8]}"
    first, _ = importer.read_rows(
        _write(
            tmp_path,
            [
                {"word": f"{source}-one", "level": "B2", "pos": "noun"},
                {"word": f"{source}-two", "level": "C1", "pos": "verb"},
            ],
        ),
        ",",
    )
    created = importer.import_rows(
        first, source=source, source_ref="x", dry_run=False, deactivate_missing=False
    )
    assert created["created"] == 2

    second, _ = importer.read_rows(
        _write(
            tmp_path,
            [{"word": f"{source}-one", "level": "C1", "pos": "noun"}],
        ),
        ",",
    )
    updated = importer.import_rows(
        second, source=source, source_ref="y", dry_run=False, deactivate_missing=True
    )
    # The level belongs to the identity of a sense, so moving an entry from B2 to
    # C1 adds the C1 sense and retires the B2 one. Editing the level in place
    # would be the same bug that merged "at least" A2, B1 and B2 into one row.
    assert updated["created"] == 1
    assert updated["deactivated"] == 2, "the old B2 sense and the dropped C1 verb"

    with SessionLocal() as db:
        live = db.scalars(
            select(VocabularyEntry).where(
                VocabularyEntry.word_key == f"{source}-one",
                VocabularyEntry.active.is_(True),
            )
        ).all()
        assert [entry.cefr_level for entry in live] == ["C1"], "the level moved"

        retired = db.scalar(
            select(VocabularyEntry).where(VocabularyEntry.word_key == f"{source}-two")
        )
        assert retired.active is False

        # Entries from another source must survive untouched.
        fixture_entry = db.get(VocabularyEntry, words[0])
        assert fixture_entry.active is True

        for entry in db.scalars(
            select(VocabularyEntry).where(
                VocabularyEntry.word_key.in_([f"{source}-one", f"{source}-two"])
            )
        ).all():
            db.delete(entry)
        db.commit()


class _FakeProvider:
    """Stands in for a model that can answer with JSON."""

    name = "fake"
    model = "fake-v1"

    def __init__(self, payload: dict[str, object]) -> None:
        self.payload = payload
        self.calls = 0

    def complete_json(self, prompt: str, *, system: str | None = None) -> dict[str, object]:
        self.calls += 1
        assert "Headword:" in prompt, "the prompt must carry the word being defined"
        return self.payload


def _bare_entry(level: str = "B2", pos: str = "noun") -> int:
    """An imported word with no definition, which is the case this feature exists for."""

    word = f"bare-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        entry = VocabularyEntry(
            word_key=word,
            display=word,
            part_of_speech=pos,
            guideword="",
            cefr_level=level,
            source="test",
            active=True,
        )
        db.add(entry)
        db.commit()
        return entry.id


def _drop_entry(entry_id: int) -> None:
    with SessionLocal() as db:
        db.query(VocabularyState).filter(VocabularyState.entry_id == entry_id).delete()
        db.query(VocabularyEntry).filter(VocabularyEntry.id == entry_id).delete()
        db.commit()


def test_define_writes_a_definition_once_and_reuses_it(client):
    entry_id = _bare_entry()
    provider = _FakeProvider(
        {"definition": "A tax paid by companies.", "example": "The firm paid the levy."}
    )
    try:
        with SessionLocal() as db:
            user = db.get(User, _profile_id(client))
            first = service.describe_word(
                db, user, entry_id=entry_id, settings=get_settings(), provider=provider
            )
            # Second call: the stored text is returned without paying for another
            # request, which is the whole point of storing it on the row.
            second = service.describe_word(
                db, user, entry_id=entry_id, settings=get_settings(), provider=provider
            )

        assert provider.calls == 1
        assert first["definition"] == "A tax paid by companies."
        assert second["definition"] == first["definition"]
        assert first["definition_source"] == "ai:fake/fake-v1"

        with SessionLocal() as db:
            stored = db.get(VocabularyEntry, entry_id)
            assert stored.definition == "A tax paid by companies."
            assert stored.example == "The firm paid the levy."
    finally:
        _drop_entry(entry_id)


def test_define_refuses_a_provider_that_cannot_answer_with_json(client):
    entry_id = _bare_entry()

    class _ExerciseOnly:
        name = "exercise-only"
        model = "v1"

    try:
        with SessionLocal() as db:
            user = db.get(User, _profile_id(client))
            with pytest.raises(service.VocabularyError) as error:
                service.describe_word(
                    db,
                    user,
                    entry_id=entry_id,
                    settings=get_settings(),
                    provider=_ExerciseOnly(),
                )
        assert error.value.code == "provider_unsupported"
    finally:
        _drop_entry(entry_id)


def test_define_endpoint_reports_the_stub_provider_as_unsupported(client):
    entry_id = _bare_entry()
    try:
        response = client.post(f"/api/vocabulary/{entry_id}/define")
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "provider_unsupported"
    finally:
        _drop_entry(entry_id)


def test_define_rejects_an_empty_answer(client):
    entry_id = _bare_entry()
    provider = _FakeProvider({"definition": "   ", "example": "x"})
    try:
        with SessionLocal() as db:
            user = db.get(User, _profile_id(client))
            with pytest.raises(service.VocabularyError) as error:
                service.describe_word(
                    db, user, entry_id=entry_id, settings=get_settings(), provider=provider
                )
        assert error.value.code == "provider_error"

        with SessionLocal() as db:
            assert db.get(VocabularyEntry, entry_id).definition is None, "nothing is stored"
    finally:
        _drop_entry(entry_id)


def test_session_never_calls_the_model(client, words, monkeypatch):
    """A session must cost nothing: the model only runs when the learner asks."""

    calls: list[str] = []

    class _Recorder:
        name = "recorder"
        model = "v1"

        def complete_json(self, prompt, *, system=None):
            calls.append(prompt)
            return {"definition": "x", "example": "y"}

    monkeypatch.setattr(service, "get_provider", lambda settings: _Recorder())

    body = _session(client, "C1")

    assert body["cards"]
    assert calls == [], "serving a session must not spend a model call"


def test_describe_word_does_not_overwrite_an_imported_meaning(client):
    entry_id = _bare_entry()
    with SessionLocal() as db:
        entry = db.get(VocabularyEntry, entry_id)
        entry.definition = "A meaning from the source file."
        db.commit()

    provider = _FakeProvider({"definition": "A meaning from the model.", "example": "Ex."})
    try:
        with SessionLocal() as db:
            user = db.get(User, _profile_id(client))
            body = service.describe_word(
                db, user, entry_id=entry_id, settings=get_settings(), provider=provider
            )

        assert provider.calls == 0, "an imported definition is never regenerated"
        assert body["definition"] == "A meaning from the source file."
    finally:
        _drop_entry(entry_id)


def test_describe_word_leaves_the_writing_to_a_request_that_already_started(
    client, monkeypatch
):
    """Two tabs asking at once must pay for one definition, not two."""

    entry_id = _bare_entry()
    provider = _FakeProvider({"definition": "A meaning.", "example": "Ex."})
    # Pretend the other request is still writing and never finishes.
    monkeypatch.setattr(service, "_wait_for_definition", lambda db, entry: False)
    try:
        with SessionLocal() as db:
            user = db.get(User, _profile_id(client))
            with service._definition_lock(entry_id) as owned:
                assert owned, "the test claims the word first"
                with pytest.raises(service.VocabularyError) as error:
                    service.describe_word(
                        db,
                        user,
                        entry_id=entry_id,
                        settings=get_settings(),
                        provider=provider,
                    )

        assert error.value.code == "definition_pending"
        assert provider.calls == 0
    finally:
        _drop_entry(entry_id)


def test_import_replace_wipes_every_source_and_its_progress(tmp_path, client):
    """--replace is an overwrite: other sources and their progress go too.

    ``--deactivate-missing`` deliberately leaves other sources alone, so it
    cannot be used to make the database match one file. That needs an explicit
    destroy, and the learner's progress on those words goes with them.
    """

    mine = f"test-{uuid.uuid4().hex[:8]}"
    other = f"other-{uuid.uuid4().hex[:8]}"
    first, _ = importer.read_rows(
        _write(
            tmp_path,
            [
                {"word": f"{mine}-a", "level": "B1", "pos": "noun"},
                {"word": f"{mine}-b", "level": "B1", "pos": "noun"},
            ],
        ),
        ",",
    )
    importer.import_rows(
        first, source=mine, source_ref=None, dry_run=False, deactivate_missing=False
    )
    foreign, _ = importer.read_rows(
        _write(tmp_path, [{"word": f"{other}-a", "level": "C1", "pos": "noun"}]), ","
    )
    importer.import_rows(
        foreign, source=other, source_ref=None, dry_run=False, deactivate_missing=False
    )

    with SessionLocal() as db:
        victim_id = db.scalar(
            select(VocabularyEntry.id).where(VocabularyEntry.word_key == f"{mine}-a")
        )
        total_before = int(db.scalar(select(func.count(VocabularyEntry.id))) or 0)
    assert total_before >= 3

    # Progress exactly as the app records it, so the state row is real.
    client.post("/api/vocabulary/review", json={"entry_id": victim_id, "result": "known"})

    replacement, _ = importer.read_rows(
        _write(tmp_path, [{"word": f"{mine}-c", "level": "B2", "pos": "noun"}]), ","
    )
    report = importer.import_rows(
        replacement,
        source=mine,
        source_ref=None,
        dry_run=False,
        deactivate_missing=False,
        replace=True,
    )

    assert report["created"] == 1
    assert int(report["deleted"]) == total_before
    assert int(report["deleted_states"]) >= 1

    with SessionLocal() as db:
        remaining = db.scalars(select(VocabularyEntry)).all()
        assert [entry.word_key for entry in remaining] == [f"{mine}-c"]
        assert db.scalars(select(VocabularyState)).all() == []
        for entry in remaining:
            db.delete(entry)
        db.commit()


def test_import_replace_keeps_a_meaning_that_was_already_written(tmp_path):
    """Replacing the list must not throw away definitions it never carried.

    The CSV has no definition column, so a meaning can only have come from
    somewhere else, and wiping it would make the learner pay for the same words
    again.
    """

    word = f"keep-{uuid.uuid4().hex[:8]}"
    seeded, _ = importer.read_rows(
        _write(tmp_path, [{"word": word, "level": "B2", "pos": "noun"}]), ","
    )
    importer.import_rows(
        seeded, source="seed", source_ref=None, dry_run=False, deactivate_missing=False
    )
    with SessionLocal() as db:
        entry = db.scalar(
            select(VocabularyEntry).where(VocabularyEntry.word_key == word)
        )
        entry.definition = "A meaning already written."
        entry.example = "An example."
        entry.definition_source = "ai:fake/fake-v1"
        db.commit()

    again, _ = importer.read_rows(
        _write(tmp_path, [{"word": word, "level": "B2", "pos": "noun"}]), ","
    )
    report = importer.import_rows(
        again,
        source="seed",
        source_ref=None,
        dry_run=False,
        deactivate_missing=False,
        replace=True,
    )

    assert report["carried_over"] == 1
    with SessionLocal() as db:
        kept = db.scalar(select(VocabularyEntry).where(VocabularyEntry.word_key == word))
        assert kept.definition == "A meaning already written."
        assert kept.example == "An example."
        assert kept.definition_source == "ai:fake/fake-v1"
        db.delete(kept)
        db.commit()


def test_new_words_are_drawn_at_random_not_from_the_start_of_the_alphabet(
    client, isolated_client
):
    """A session must not always open with the same ten words.

    The first version ordered candidates by `word_key` and took the first ten of
    each level, so every session began with the same punctuation, digits and
    "a..." words and the learner could predict the whole card list.
    """

    prefix = f"shuf-{uuid.uuid4().hex[:6]}"
    created: list[int] = []
    with SessionLocal() as db:
        for index in range(40):
            entry = VocabularyEntry(
                word_key=f"{prefix}-{index:02d}",
                display=f"{prefix}-{index:02d}",
                part_of_speech="noun",
                guideword="",
                cefr_level="A1",
                source="test",
                active=True,
            )
            db.add(entry)
            db.flush()
            created.append(entry.id)
        db.commit()

    try:
        first = _session(isolated_client, "A1")["cards"]
        mine = [card["word_key"] for card in first if card["word_key"].startswith(prefix)]

        assert len(mine) == service.NEW_PER_SESSION
        alphabetical = sorted(f"{prefix}-{index:02d}" for index in range(40))
        assert mine != alphabetical[: service.NEW_PER_SESSION], (
            "the ten alphabetically first words is exactly the bug"
        )
        assert mine != sorted(mine), "the cards themselves should not be in order"

        # A second session draws from the same pool but not the same words.
        second = _session(isolated_client, "A1")["cards"]
        again = [card["word_key"] for card in second if card["word_key"].startswith(prefix)]
        assert set(again) != set(mine), "consecutive sessions should differ"
    finally:
        with SessionLocal() as db:
            for entry_id in created:
                db.query(VocabularyState).filter(
                    VocabularyState.entry_id == entry_id
                ).delete()
                db.query(VocabularyEntry).filter(
                    VocabularyEntry.id == entry_id
                ).delete()
            db.commit()


def test_a_mixed_selection_still_covers_every_level_it_draws_from(client, words, isolated_client):
    """Shuffling must not cost the balance between selected levels."""

    body = _session(isolated_client, "B2", "C1")
    levels = {card["level"] for card in body["cards"]}

    assert body["cards"], "the fixture has words at these levels"
    assert levels <= {"B2", "C1"}
    assert levels == {"B2", "C1"}, "random order must not collapse the mix to one level"


def test_level_counts_report_every_level_in_order(client, words):
    """The picker totals a selection from these counts, so none may be missing."""

    rows = client.get("/api/vocabulary/levels").json()

    assert [row["level"] for row in rows] == ["A1", "A2", "B1", "B2", "C1", "C2"]
    assert all(isinstance(row["count"], int) for row in rows)
    # The fixture has one B2 noun, so that level can never be empty here.
    by_level = {row["level"]: row["count"] for row in rows}
    assert by_level["B2"] >= 1

    total = sum(by_level.values())
    all_levels = client.get(
        "/api/vocabulary/stats", params={"levels": "A1,A2,B1,B2,C1,C2"}
    ).json()
    assert total == all_levels["total_words"], "the parts must add up to the whole"


def test_level_counts_ignore_retired_entries(client):
    """A level's count must match what a session could actually serve."""

    entry_id = _bare_entry(level="A1", pos="noun")
    try:
        before = {
            row["level"]: row["count"]
            for row in client.get("/api/vocabulary/levels").json()
        }
        with SessionLocal() as db:
            entry = db.get(VocabularyEntry, entry_id)
            entry.active = False
            db.commit()

        after = {
            row["level"]: row["count"]
            for row in client.get("/api/vocabulary/levels").json()
        }
        assert after["A1"] == before["A1"] - 1
    finally:
        _drop_entry(entry_id)


def test_import_accepts_a_tab_separated_file(tmp_path):
    path = tmp_path / "words.tsv"
    path.write_text("word\tlevel\nmixolydian\tC2\n", encoding="utf-8")

    rows, _ = importer.read_rows(path, "\t")
    assert rows[0]["word"] == "mixolydian"


def test_session_never_exceeds_the_limit(client):
    body = client.get(
        "/api/vocabulary/session", params={"levels": "C2", "limit": 3}
    ).json()
    assert len(body["cards"]) <= 3


def test_new_words_per_session_are_capped(client, isolated_client):
    body = isolated_client.get(
        "/api/vocabulary/session",
        params={"levels": "C2", "limit": service.MAX_SESSION},
    ).json()
    assert body["new_count"] <= service.NEW_PER_SESSION
