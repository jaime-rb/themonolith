"""Rephrasing: the structure catalogue and the exercises generated from it.

The suite never calls a model. A fake provider returns whatever each test needs,
which is also how the rejection branches are exercised: half of these tests are
about refusing an exercise that would teach the wrong transformation.
"""

from __future__ import annotations

import importlib.util
import random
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


def test_a_flattened_prompt_is_rebuilt_into_three_lines(client):
    """Some replies join the sentences; the item is unreadable if that survives."""

    structure_id = _structure()
    payload = _raw(structure_id)
    for item in payload["items"]:
        item["prompt"] = "I have never seen such a view. Not only ___ such a view. ONLY"
        item["key_word"] = "ONLY"
    provider = _Provider(payload)
    try:
        with SessionLocal() as db:
            exercise = service.generate_exercise(
                db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
            )

        prompt = exercise.items[0].prompt
        assert prompt.splitlines() == [
            "I have never seen such a view.",
            "Not only ___ such a view.",
            "ONLY",
        ]
        assert exercise.status == "VALIDATED"
    finally:
        _drop(structure_id)


def test_an_item_without_a_gap_is_refused(client):
    structure_id = _structure()
    payload = _raw(structure_id)
    for item in payload["items"]:
        item["prompt"] = "I have never seen such a view.\nNot only such a view.\nONLY"
    provider = _Provider(payload)
    try:
        with SessionLocal() as db:
            with pytest.raises(service.RephrasingError) as error:
                service.generate_exercise(
                    db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
                )
        assert error.value.code == "provider_error"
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
# Mixed exercises: one structure per item
# ---------------------------------------------------------------------------


def _raw_mixed(structures: list[tuple[int, str]], items_each: int = 1) -> dict[str, object]:
    """A reply that writes one item per structure, echoing which one it tested."""

    items = []
    for _, text in structures:
        for _ in range(items_each):
            items.append(
                {
                    "structure": text,
                    "prompt": "I have never seen such a view.\nNot only ___ such a view.\nONLY",
                    "key_word": "ONLY",
                    "answers": ["have I seen"],
                    "explanation": "Fronting a negative adverbial inverts subject and auxiliary.",
                }
            )
    return {
        "title": "Mixed practice",
        "instructions": "Complete the second sentence so that it means the same as the first.",
        "difficulty": 4,
        "topics": ["INVERSION"],
        "items": items,
    }


def _texts(ids: list[int]) -> list[tuple[int, str]]:
    with SessionLocal() as db:
        return [(row.id, row.text) for row in (db.get(RephrasingStructure, i) for i in ids)]


def test_a_mixed_exercise_draws_each_item_from_a_different_structure(client):
    ids = _structures(4)
    structures = _texts(ids)
    provider = _Provider(_raw_mixed(structures))
    try:
        with SessionLocal() as db:
            exercise = service.generate_mixed_exercise(
                db, get_settings(), level="C1", item_count=4, provider=provider
            )

        assert exercise.status == "VALIDATED"
        assert len(exercise.items) == 4
        used = [item.metadata_json["structure_id"] for item in exercise.items]
        assert len(set(used)) == 4, "every item must test its own structure"
        assert set(used) <= set(ids)
        assert exercise.generation_meta["mixed"] is True
        assert sorted(exercise.generation_meta["structure_ids"]) == sorted(used)
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_a_mixed_exercise_hides_which_structures_it_uses(client):
    """The title and the prompt must not name them: that is the answer."""

    ids = _structures(3)
    structures = _texts(ids)
    provider = _Provider(_raw_mixed(structures))
    try:
        with SessionLocal() as db:
            exercise = service.generate_mixed_exercise(
                db, get_settings(), level="C1", item_count=3, provider=provider
            )

        assert exercise.title == "Rephrasing · mezcla"
        for _, text in structures:
            assert text not in exercise.title
            assert text not in exercise.instructions
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_the_mixed_prompt_lists_every_structure_and_asks_for_one_item_each(client):
    ids = _structures(3)
    structures = _texts(ids)
    provider = _Provider(_raw_mixed(structures))
    try:
        with SessionLocal() as db:
            service.generate_mixed_exercise(
                db, get_settings(), level="C1", item_count=3, provider=provider
            )

        prompt = provider.prompts[0]
        assert "one item for each and in this order" in prompt
        for _, text in structures:
            assert text in prompt
        assert "Do not repeat a structure" in prompt
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_an_unusable_structure_echo_falls_back_to_the_position(client):
    """The echo is trusted only when it names one of the offered structures."""

    ids = _structures(2)
    structures = _texts(ids)
    payload = _raw_mixed(structures)
    payload["items"][0]["structure"] = "A structure that was never offered"
    provider = _Provider(payload)
    try:
        with SessionLocal() as db:
            exercise = service.generate_mixed_exercise(
                db,
                get_settings(),
                level="C1",
                category=_category_of(ids[0]),
                item_count=2,
                provider=provider,
            )

        # The offered order is the pick order, which is shuffled; the contract is
        # "one item per structure, in the order listed", so position decides when
        # the echo is unusable.
        offered = exercise.generation_meta["structure_ids"]
        used = [item.metadata_json["structure_id"] for item in exercise.items]
        assert used[0] == offered[0]
        assert set(used) <= set(offered) == set(ids)
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_a_structure_echo_that_names_an_offered_structure_wins(client):
    """The echo beats the position, which is how the model corrects the order."""

    ids = _structures(2)
    structures = _texts(ids)
    payload = _raw_mixed(structures)
    # Both items claim the same structure, so both must land on it whatever the
    # position says.
    payload["items"][1]["structure"] = structures[0][1]
    provider = _Provider(payload)
    try:
        with SessionLocal() as db:
            exercise = service.generate_mixed_exercise(
                db,
                get_settings(),
                level="C1",
                category=_category_of(ids[0]),
                item_count=2,
                provider=provider,
            )

        used = [item.metadata_json["structure_id"] for item in exercise.items]
        assert used == [structures[0][0], structures[0][0]]
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_a_mixed_exercise_counts_as_practice_for_every_structure_it_uses(client):
    ids = _structures(3)
    structures = _texts(ids)
    provider = _Provider(_raw_mixed(structures))
    try:
        with SessionLocal() as db:
            service.generate_mixed_exercise(
                db, get_settings(), level="C1", item_count=3, provider=provider
            )

        progress = client.get("/api/rephrasing/progress", params={"level": "C1"}).json()
        for structure_id in ids:
            assert progress[str(structure_id)]["exercises"] == 1
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_the_mixed_endpoint_needs_structures_to_draw_from(client):
    response = client.post(
        "/api/rephrasing/mixed",
        json={"level": "C1", "q": f"nothing-matches-{uuid.uuid4().hex}", "item_count": 3},
    )

    assert response.status_code == 404


def test_the_mixed_endpoint_reports_the_stub_provider_as_unsupported(client):
    ids = _structures(3)
    try:
        response = client.post(
            "/api/rephrasing/mixed",
            json={"level": "C1", "category": _category_of(ids[0]), "item_count": 2},
        )
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "provider_unsupported"
    finally:
        for structure_id in ids:
            _drop(structure_id)


def _category_of(structure_id: int) -> str:
    with SessionLocal() as db:
        return str(db.get(RephrasingStructure, structure_id).category)


# ---------------------------------------------------------------------------
# Choosing what to practise next
# ---------------------------------------------------------------------------


def _structures(count: int, *, level: str = "C1", category: str | None = None) -> list[int]:
    """``count`` fresh structures sharing one unique category.

    The category is what keeps a test's structures apart from anything another
    test or the imported list may have left at the same level.
    """

    category = category or f"Prueba {uuid.uuid4().hex[:8]}"
    ids = []
    for index in range(count):
        marker = uuid.uuid4().hex[:8]
        with SessionLocal() as db:
            row = RephrasingStructure(
                level=level,
                category=category,
                text=f"Structure {index} ({marker})",
                text_key=f"structure {index} ({marker})",
                source="test",
                active=True,
            )
            db.add(row)
            db.commit()
            ids.append(row.id)
    return ids


def _attempt(structure_id: int, client) -> None:
    """Generate an exercise for the structure and answer it, as a learner would.

    Only a submitted attempt counts as practice, so the test has to go through
    the same path the browser uses rather than stamping a date by hand.
    """

    provider = _Provider(_raw(structure_id))
    with SessionLocal() as db:
        exercise = service.generate_exercise(
            db, get_settings(), structure_id=structure_id, item_count=3, provider=provider
        )
        answers = [{"item_id": item.id, "answer": "wrong"} for item in exercise.items]

    response = client.post("/api/attempts", json={"exercise_id": exercise.id, "answers": answers})
    assert response.status_code == 200, response.text


def test_a_pick_stays_inside_the_level_and_category(client):
    category = f"Prueba {uuid.uuid4().hex[:8]}"
    ids = _structures(3, category=category)
    try:
        with SessionLocal() as db:
            picked = service.pick_structures(
                db, level="C1", category=category, count=1
            )[0]

        assert picked["id"] in ids
        assert picked["category"] == category
        assert picked["last_practised_at"] is None
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_a_pick_prefers_a_structure_that_was_never_practised(client):
    category = f"Prueba {uuid.uuid4().hex[:8]}"
    first, second = _structures(2, category=category)
    try:
        _attempt(first, client)

        # The practised structure is still eligible, but it has to wait: the
        # learner asked for what they have not done yet.
        with SessionLocal() as db:
            for _ in range(15):
                picked = service.pick_structures(
                    db, level="C1", category=category, count=1
                )
                assert picked[0]["id"] == second

            ordered = service.pick_structures(
                db, level="C1", category=category, count=2
            )
        assert [row["id"] for row in ordered][-1] == first
        assert ordered[-1]["last_practised_at"] is not None
    finally:
        _drop(first)
        _drop(second)


def test_the_pick_is_random_inside_a_priority_tier(client):
    """Six structures nobody has practised must not always serve the same one."""

    category = f"Prueba {uuid.uuid4().hex[:8]}"
    ids = _structures(6, category=category)
    try:
        seen = set()
        with SessionLocal() as db:
            for seed in range(30):
                picked = service.pick_structures(
                    db,
                    level="C1",
                    category=category,
                    count=1,
                    rng=random.Random(seed),
                )
                seen.add(picked[0]["id"])

        assert len(seen) > 1, "the choice is not random inside the unpractised tier"
        assert seen <= set(ids)
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_a_pick_reports_no_match_for_an_empty_filter(client):
    with SessionLocal() as db:
        picked = service.pick_structures(
            db, level="C1", query=f"nothing-matches-{uuid.uuid4().hex}", count=1
        )

    assert picked == []


# ---------------------------------------------------------------------------
# Rephrasing inside adaptive sessions
# ---------------------------------------------------------------------------


def test_the_adaptive_plan_can_include_rephrasing_steps(client):
    from app.services.adaptive import build_plan

    category = f"Prueba {uuid.uuid4().hex[:8]}"
    ids = _structures(3, category=category)
    try:
        profile = client.get("/api/profiles/me").json()["profile"]
        with SessionLocal() as db:
            steps = build_plan(
                db, profile["id"], "C1", size=5, bank_index=None, include_rephrasing=True
            )

        rephrasing = [step for step in steps if step.kind == "rephrasing"]
        assert len(rephrasing) == 1, "one rephrasing step every four steps"
        assert rephrasing[0].structure_id in ids
        assert rephrasing[0].topic_id is None
        assert rephrasing[0].exercise_type == "KEY_WORD_TRANSFORMATION"
        assert [step.position for step in steps] == list(range(1, len(steps) + 1))
        assert len(steps) <= 5
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_rephrasing_steps_are_spread_through_the_session(client):
    from app.services.adaptive import build_plan

    category = f"Prueba {uuid.uuid4().hex[:8]}"
    ids = _structures(4, category=category)
    try:
        profile = client.get("/api/profiles/me").json()["profile"]
        with SessionLocal() as db:
            steps = build_plan(
                db, profile["id"], "C1", size=7, bank_index=None, include_rephrasing=True
            )

        kinds = [step.kind for step in steps]
        assert kinds.count("rephrasing") == 2
        assert kinds[0] == "topic", "a session should still open with a topic step"
        assert kinds[-1] == "topic", "and not end on a rephrasing drill"
    finally:
        for structure_id in ids:
            _drop(structure_id)


def test_the_stub_provider_never_plans_rephrasing(client):
    """The offline bank has no key word transformations to serve."""

    session = client.post("/api/sessions/adaptive", json={"level": "C1", "size": 5}).json()

    assert session["plan"], "the session still has its topic steps"
    assert all(step["kind"] == "topic" for step in session["plan"])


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
