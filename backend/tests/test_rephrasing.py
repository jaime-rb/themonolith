"""Rephrasing: the structure catalogue and the exercises generated from it.

The suite never calls a model. A fake provider returns whatever each test needs,
which is also how the rejection branches are exercised: half of these tests are
about refusing an exercise that would teach the wrong transformation.
"""

from __future__ import annotations

import importlib.util
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.db import SessionLocal
from app.models import Exercise, RephrasingStructure
from app.services import rephrasing as service

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "import_rephrasing.py"
_spec = importlib.util.spec_from_file_location("import_rephrasing", _SCRIPT)
importer = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(importer)


class _Provider:
    """A model that plays back a scripted reply and counts its calls."""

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


def _structure(level: str = "C1", category: str = "Inversion") -> int:
    """A structure this test owns, removed afterwards."""

    marker = uuid.uuid4().hex[:8]
    with SessionLocal() as db:
        row = RephrasingStructure(
            level=level,
            category=category,
            text=f"Not only... but also ({marker})",
            text_key=f"not only... but also ({marker})",
            source="test",
            active=True,
        )
        db.add(row)
        db.commit()
        return row.id


def _drop(structure_id: int) -> None:
    """Remove the structure and every exercise generated from it.

    Removing only the structure leaves exercises behind, and SQLite reuses the
    next id, so a later test would count them against its own structure.
    """

    with SessionLocal() as db:
        for exercise in db.scalars(
            select(Exercise).where(Exercise.exercise_type == "KEY_WORD_TRANSFORMATION")
        ).all():
            if (exercise.generation_meta or {}).get("structure_id") == structure_id:
                db.delete(exercise)
        db.query(RephrasingStructure).filter(
            RephrasingStructure.id == structure_id
        ).delete()
        db.commit()


def _raw(structure_id: int, items: int = 3) -> dict[str, object]:
    return {
        "title": "Inversion practice",
        "instructions": "Complete the second sentence so that it means the same as the first.",
        "difficulty": 4,
        "topics": ["INVERSION"],
        "items": [
            {
                "prompt": "I have never seen such a view.\nNot only ___ such a view.\nONLY",
                "key_word": "ONLY",
                "answers": ["have I seen"],
                "explanation": "Fronting a negative adverbial inverts subject and auxiliary.",
            }
            for _ in range(items)
        ],
    }


# ---------------------------------------------------------------------------
# Catalogue listing
# ---------------------------------------------------------------------------


def test_catalogue_groups_structures_by_level_and_category(client):
    structure_id = _structure(level="C1", category="Inversión de prueba")
    try:
        catalogue = client.get("/api/rephrasing/catalogue").json()
        c1 = next(entry for entry in catalogue if entry["level"] == "C1")

        assert c1["total"] >= 1
        categories = {row["category"]: row["count"] for row in c1["categories"]}
        assert categories["Inversión de prueba"] == 1
        assert sum(row["count"] for row in c1["categories"]) == c1["total"]
    finally:
        _drop(structure_id)


def test_structures_filter_by_level_category_and_query(client):
    structure_id = _structure(level="C2", category="Concesión de prueba")
    try:
        by_level = client.get("/api/rephrasing/structures", params={"level": "C2"}).json()
        assert any(row["id"] == structure_id for row in by_level)

        by_category = client.get(
            "/api/rephrasing/structures",
            params={"level": "C2", "category": "Concesión de prueba"},
        ).json()
        assert [row["id"] for row in by_category] == [structure_id]

        by_query = client.get(
            "/api/rephrasing/structures", params={"level": "C2", "q": "not only"}
        ).json()
        assert any(row["id"] == structure_id for row in by_query)

        other_level = client.get("/api/rephrasing/structures", params={"level": "B1"}).json()
        assert all(row["id"] != structure_id for row in other_level)
    finally:
        _drop(structure_id)


def test_an_unknown_level_is_refused(client):
    response = client.get("/api/rephrasing/structures", params={"level": "Z9"})

    assert response.status_code == 400


# ---------------------------------------------------------------------------
# Generation
# ---------------------------------------------------------------------------


def test_generation_creates_a_validated_key_word_exercise(client, monkeypatch):
    structure_id = _structure()
    provider = _Provider(_raw(structure_id))
    try:
        with SessionLocal() as db:
            exercise = service.generate_exercise(
                db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
            )

        assert exercise.status == "VALIDATED"
        assert exercise.exercise_type == "KEY_WORD_TRANSFORMATION"
        assert exercise.level_code == "C1"
        assert exercise.part == 4
        assert exercise.generation_meta["structure_id"] == structure_id
        assert len(exercise.items) == 3
        assert exercise.items[0].answer_key.accepted_answers == ["have I seen"]
        assert exercise.items[0].metadata_json["key_word"] == "ONLY"
    finally:
        _drop(structure_id)


def test_the_prompt_carries_the_structure_and_the_allowed_topics(client, monkeypatch):
    structure_id = _structure()
    provider = _Provider(_raw(structure_id))
    try:
        with SessionLocal() as db:
            service.generate_exercise(
                db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
            )

        prompt = provider.prompts[0]
        assert "Not only... but also" in prompt
        assert "INVERSION" in prompt, "the model must be told which topic ids it may use"
    finally:
        _drop(structure_id)


def test_an_exercise_attaches_to_real_grammar_topics(client):
    """Progress needs somewhere to land, so the topics must exist at the level."""

    structure_id = _structure(level="B2")
    payload = _raw(structure_id)
    payload["topics"] = ["CONDITIONALS"]
    provider = _Provider(payload)
    try:
        with SessionLocal() as db:
            exercise = service.generate_exercise(
                db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
            )
            from app.models import Topic

            known = {
                topic.id
                for topic in db.scalars(select(Topic)).all()
                if "B2" in (topic.levels or [])
            }
        assert exercise.topic_ids
        assert set(exercise.topic_ids) <= known
    finally:
        _drop(structure_id)


def test_a_topic_that_does_not_exist_at_the_level_is_refused(client):
    """INVERSION is C1 work, so a B2 exercise claiming it is mislabelled."""

    structure_id = _structure(level="B2")
    payload = _raw(structure_id)
    payload["topics"] = ["INVERSION"]
    provider = _Provider(payload)
    try:
        with SessionLocal() as db:
            with pytest.raises(service.RephrasingError) as error:
                service.generate_exercise(
                    db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
                )
        assert error.value.code == "invalid_generated"
        assert "INVERSION" in str(error.value)
    finally:
        _drop(structure_id)


def test_a_reply_with_too_few_items_is_refused(client):
    structure_id = _structure()
    provider = _Provider(_raw(structure_id, items=1))
    try:
        with SessionLocal() as db:
            with pytest.raises(service.RephrasingError) as error:
                service.generate_exercise(
                    db, get_settings(), structure_id=structure_id, item_count=5, provider=provider
                )
        assert error.value.code == "provider_error"
    finally:
        _drop(structure_id)


def test_a_topic_outside_the_catalogue_is_refused(client):
    """The validator is what stops the model inventing a topic id."""

    structure_id = _structure()
    payload = _raw(structure_id)
    payload["topics"] = ["MADE_UP_TOPIC"]
    provider = _Provider(payload)
    try:
        with SessionLocal() as db:
            with pytest.raises(service.RephrasingError) as error:
                service.generate_exercise(
                    db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
                )
        assert error.value.code == "invalid_generated"
    finally:
        _drop(structure_id)


def test_a_key_word_missing_from_the_prompt_is_refused(client):
    structure_id = _structure()
    payload = _raw(structure_id)
    payload["items"][0]["key_word"] = "ABSENT"
    provider = _Provider(payload)
    try:
        with SessionLocal() as db:
            with pytest.raises(service.RephrasingError) as error:
                service.generate_exercise(
                    db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
                )
        assert error.value.code == "invalid_generated"
    finally:
        _drop(structure_id)


def test_a_provider_without_json_is_reported_as_unsupported(client):
    structure_id = _structure()

    class _ExerciseOnly:
        name = "exercise-only"
        model = "v1"

    try:
        with SessionLocal() as db:
            with pytest.raises(service.RephrasingError) as error:
                service.generate_exercise(
                    db, get_settings(), structure_id=structure_id, provider=_ExerciseOnly()
                )
        assert error.value.code == "provider_unsupported"
    finally:
        _drop(structure_id)


def test_an_unknown_structure_is_not_found(client):
    with SessionLocal() as db:
        with pytest.raises(service.RephrasingError) as error:
            service.generate_exercise(db, get_settings(), structure_id=10**9)
    assert error.value.code == "not_found"


def test_the_endpoint_reports_the_stub_provider_as_unsupported(client):
    structure_id = _structure()
    try:
        response = client.post(
            "/api/rephrasing/generate", json={"structure_id": structure_id, "item_count": 3}
        )
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "provider_unsupported"
    finally:
        _drop(structure_id)


def test_generated_exercises_are_counted_per_structure(client):
    structure_id = _structure()
    provider = _Provider(_raw(structure_id))
    try:
        with SessionLocal() as db:
            service.generate_exercise(
                db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
            )

        progress = client.get("/api/rephrasing/progress", params={"level": "C1"}).json()
        assert progress[str(structure_id)]["exercises"] == 1
    finally:
        _drop(structure_id)


# ---------------------------------------------------------------------------
# Importer
# ---------------------------------------------------------------------------


def test_importer_reads_the_spanish_headers(tmp_path):
    path = tmp_path / "structures.csv"
    path.write_text(
        "Nivel,Categoria,Estructura_o_expresion\n"
        "B1,Condicionales,First conditional\n"
        "C1,Inversion,Never have I...\n",
        encoding="utf-8",
    )

    rows, _ = importer.read_rows(path, ",")
    report = importer.import_rows(rows, source="test", dry_run=True)

    assert report["accepted"] == 2
    assert report["by_level"] == {"B1": 1, "C1": 1}


def test_importer_rejects_a_file_without_the_expected_columns(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("foo,bar\n1,2\n", encoding="utf-8")

    with pytest.raises(SystemExit) as error:
        importer.read_rows(path, ",")
    assert "level" in str(error.value)


def test_importer_collapses_duplicates_and_skips_bad_rows(tmp_path):
    path = tmp_path / "mixed.csv"
    path.write_text(
        "level,category,text\n"
        "B2,Pasiva,Passive with reporting verbs\n"
        "B2,Otra,Passive with reporting verbs\n"
        "B2,Pasiva,\n"
        "Z9,Pasiva,Impossible level\n",
        encoding="utf-8",
    )

    rows, _ = importer.read_rows(path, ",")
    report = importer.import_rows(rows, source="test", dry_run=True)

    assert report["skipped"] == 2
    assert report["duplicates"] == 1, "the same structure twice in one file"
    assert report["accepted"] == 1


def test_importer_creates_then_updates(tmp_path):
    source = f"test-{uuid.uuid4().hex[:8]}"
    path = tmp_path / "one.csv"
    path.write_text(
        f"level,category,text\nB1,Modales,{source} modal structure\n", encoding="utf-8"
    )
    rows, _ = importer.read_rows(path, ",")
    created = importer.import_rows(rows, source=source, dry_run=False)
    assert created["created"] == 1

    try:
        path.write_text(
            f"level,category,text\nB1,Modales y deducción,{source} modal structure\n",
            encoding="utf-8",
        )
        rows, _ = importer.read_rows(path, ",")
        updated = importer.import_rows(rows, source=source, dry_run=False)
        assert updated["updated"] == 1

        with SessionLocal() as db:
            row = db.scalar(
                select(RephrasingStructure).where(
                    RephrasingStructure.text_key == f"{source} modal structure"
                )
            )
            assert row.category == "Modales y deducción"
    finally:
        with SessionLocal() as db:
            db.query(RephrasingStructure).filter(
                RephrasingStructure.text_key == f"{source} modal structure"
            ).delete()
            db.commit()
