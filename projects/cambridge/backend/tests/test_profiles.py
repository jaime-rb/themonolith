from __future__ import annotations

from fastapi.testclient import TestClient


def create_profile(client: TestClient, name: str) -> dict:
    response = client.post("/api/profiles", json={"display_name": name})
    assert response.status_code == 201, response.text
    return response.json()


def test_requires_profile_cookie(fresh_client: TestClient):
    response = fresh_client.get("/api/progress/summary")
    assert response.status_code == 401
    assert "profile" in response.json()["detail"].lower()


def test_create_profile_sets_cookie_and_me_returns_it(fresh_client: TestClient):
    profile = create_profile(fresh_client, "Ana")
    assert profile["display_name"] == "Ana"
    assert profile["username"] == "ana"
    assert profile["avatar_color"].startswith("#")

    me = fresh_client.get("/api/profiles/me")
    assert me.status_code == 200
    assert me.json()["profile"]["id"] == profile["id"]


def test_create_profile_rejects_short_names(fresh_client: TestClient):
    response = fresh_client.post("/api/profiles", json={"display_name": "A"})
    assert response.status_code == 422


def test_usernames_are_disambiguated(fresh_client: TestClient):
    first = create_profile(fresh_client, "Sam")
    second = create_profile(fresh_client, "Sam")
    assert first["username"] == "sam"
    assert second["username"] == "sam-2"
    assert first["id"] != second["id"]


def test_clear_profile_removes_access(fresh_client: TestClient):
    create_profile(fresh_client, "Temporary")
    assert fresh_client.get("/api/progress/summary").status_code == 200
    cleared = fresh_client.post("/api/profiles/clear")
    assert cleared.status_code == 204
    assert fresh_client.get("/api/progress/summary").status_code == 401
    assert fresh_client.get("/api/profiles/me").json()["profile"] is None


def test_select_switches_active_profile(client: TestClient):
    first = client.get("/api/profiles/me").json()["profile"]
    created = create_profile(client, "Switch target")
    assert client.get("/api/profiles/me").json()["profile"]["id"] == created["id"]

    selected = client.post(f"/api/profiles/{first['id']}/select")
    assert selected.status_code == 200
    assert client.get("/api/profiles/me").json()["profile"]["id"] == first["id"]


def test_rename_does_not_change_username(client: TestClient):
    profile = create_profile(client, "Rename me")
    updated = client.patch(
        f"/api/profiles/{profile['id']}", json={"display_name": "Renamed", "preferred_level": "C1"}
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["display_name"] == "Renamed"
    assert body["username"] == profile["username"]
    assert body["preferred_level"] == "C1"


def test_lists_profiles_with_attempt_counts(client: TestClient):
    profiles = client.get("/api/profiles").json()
    assert profiles
    assert all("attempts" in profile for profile in profiles)


def test_profiles_are_isolated(
    isolated_client: TestClient, other_profile_client: TestClient
):
    """The same database must never leak learning data across profiles."""

    exercise = isolated_client.post(
        "/api/exercises/generate", json={"level": "B1", "topic_id": "PAST_PERFECT"}
    ).json()
    from app.db import SessionLocal
    from app.models import Exercise

    with SessionLocal() as db:
        stored = db.get(Exercise, exercise["id"])
        answers = [
            {"item_id": item.id, "answer": item.answer_key.accepted_answers[0]}
            for item in stored.items
        ]
    assert (
        isolated_client.post(
            "/api/attempts", json={"exercise_id": exercise["id"], "answers": answers}
        ).status_code
        == 200
    )

    mine = isolated_client.get("/api/progress/summary", params={"level": "B1"}).json()
    theirs = other_profile_client.get("/api/progress/summary", params={"level": "B1"}).json()

    assert mine["totals"]["attempts"] > 0
    assert theirs["totals"]["attempts"] == 0
    assert theirs["recent_activities"] == []
    assert other_profile_client.get("/api/attempts").json() == []

    my_stats = isolated_client.get("/api/stats/overview").json()
    their_stats = other_profile_client.get("/api/stats/overview").json()
    assert my_stats["attempts"] > 0
    assert their_stats["attempts"] == 0


def test_delete_profile_removes_its_data(
    fresh_client: TestClient, other_profile_client: TestClient
):
    profile = create_profile(fresh_client, "Doomed")

    exercise = fresh_client.post(
        "/api/exercises/generate", json={"level": "B1", "topic_id": "PAST_PERFECT"}
    ).json()
    from app.db import SessionLocal
    from app.models import Attempt, Exercise

    with SessionLocal() as db:
        stored = db.get(Exercise, exercise["id"])
        answers = [
            {"item_id": item.id, "answer": item.answer_key.accepted_answers[0]}
            for item in stored.items
        ]
    submitted = fresh_client.post(
        "/api/attempts", json={"exercise_id": exercise["id"], "answers": answers}
    )
    assert submitted.status_code == 200
    assert fresh_client.get("/api/attempts").json()

    with SessionLocal() as db:
        before = db.query(Attempt).filter(Attempt.user_id == profile["id"]).count()
    assert before > 0

    deleted = fresh_client.delete(f"/api/profiles/{profile['id']}")
    assert deleted.status_code == 204

    with SessionLocal() as db:
        after = db.query(Attempt).filter(Attempt.user_id == profile["id"]).count()
    assert after == 0
    assert fresh_client.get("/api/progress/summary").status_code == 401
    # The other profile keeps its own history.
    assert other_profile_client.get("/api/profiles/me").status_code == 200


def test_archive_hides_profile_from_picker(client: TestClient):
    original = client.get("/api/profiles/me").json()["profile"]
    profile = create_profile(client, "Archivable")
    assert client.get("/api/profiles/me").json()["profile"]["id"] == profile["id"]

    # Archiving the active profile clears the cookie: the learner must pick again.
    archived = client.patch(f"/api/profiles/{profile['id']}", json={"archived": True})
    assert archived.status_code == 200
    assert client.get("/api/profiles/me").json()["profile"] is None

    visible = {item["id"] for item in client.get("/api/profiles").json()}
    assert profile["id"] not in visible
    everything = {
        item["id"] for item in client.get("/api/profiles", params={"include_archived": True}).json()
    }
    assert profile["id"] in everything

    restored = client.patch(f"/api/profiles/{profile['id']}", json={"archived": False})
    assert restored.status_code == 200
    assert restored.json()["archived_at"] is None

    # Leave the shared client on the profile the other tests expect.
    assert client.post(f"/api/profiles/{original['id']}/select").status_code == 200


def test_tampered_cookie_is_rejected(fresh_client: TestClient):
    create_profile(fresh_client, "Honest")
    cookie = fresh_client.cookies.get("cambridge_profile")
    assert cookie
    user_id, issued_at, signature = cookie.split(".")
    forged = f"{int(user_id) + 1}.{issued_at}.{signature}"

    # The jar must be cleared first: newer test clients keep the original,
    # domain-scoped cookie and would send that instead of the forged value,
    # making the test pass for the wrong reason.
    fresh_client.cookies.clear()
    assert fresh_client.get("/api/progress/summary").status_code == 401, "no cookie at all"

    fresh_client.cookies.set("cambridge_profile", forged)
    assert fresh_client.get("/api/progress/summary").status_code == 401

    # A valid signature for a different timestamp is also refused once it is
    # older than the configured lifetime.
    fresh_client.cookies.clear()
    fresh_client.cookies.set("cambridge_profile", f"{user_id}.{int(issued_at) - 10**7}.{signature}")
    assert fresh_client.get("/api/progress/summary").status_code == 401
