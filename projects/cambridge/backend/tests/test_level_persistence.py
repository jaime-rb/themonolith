"""The practice level is stored on the profile, not only in the browser.

Choosing a level must survive a new session and a new device, and the backend
fallbacks (sessions, writing, statistics, listening) must use the same value
instead of defaulting to B1. This module pins both halves of that contract.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import app


def _cookie_of(client: TestClient) -> str:
    value = client.cookies.get("cambridge_profile")
    assert value, "the profile cookie should be set after creating a profile"
    return f"cambridge_profile={value}"


def _me(client: TestClient, cookie: str | None = None) -> dict:
    headers = {"cookie": cookie} if cookie else None
    response = client.get("/api/profiles/me", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()["profile"]


def test_chosen_level_is_saved_on_the_profile(isolated_client: TestClient):
    profile = _me(isolated_client)
    assert profile["preferred_level"] in {None, "B1"}

    response = isolated_client.patch(
        f"/api/profiles/{profile['id']}", json={"preferred_level": "C1"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["preferred_level"] == "C1"
    assert _me(isolated_client)["preferred_level"] == "C1"


def test_level_survives_a_new_session_with_the_same_cookie(isolated_client: TestClient):
    profile = _me(isolated_client)
    isolated_client.patch(f"/api/profiles/{profile['id']}", json={"preferred_level": "B2"})
    cookie = _cookie_of(isolated_client)

    # A brand-new client is the closest stand-in for "next time I open the app".
    with TestClient(app) as next_session:
        restored = _me(next_session, cookie)

    assert restored["id"] == profile["id"]
    assert restored["preferred_level"] == "B2"


def test_level_is_stored_per_profile(isolated_client: TestClient, other_profile_client: TestClient):
    mine = _me(isolated_client)
    theirs = _me(other_profile_client)

    isolated_client.patch(f"/api/profiles/{mine['id']}", json={"preferred_level": "A2"})
    other_profile_client.patch(f"/api/profiles/{theirs['id']}", json={"preferred_level": "C2"})

    assert _me(isolated_client)["preferred_level"] == "A2"
    assert _me(other_profile_client)["preferred_level"] == "C2"


def test_level_is_normalised_to_uppercase(isolated_client: TestClient):
    profile = _me(isolated_client)

    response = isolated_client.patch(
        f"/api/profiles/{profile['id']}", json={"preferred_level": "c2"}
    )

    assert response.status_code == 200
    assert response.json()["preferred_level"] == "C2"


def test_unknown_level_is_rejected(isolated_client: TestClient):
    profile = _me(isolated_client)

    response = isolated_client.patch(
        f"/api/profiles/{profile['id']}", json={"preferred_level": "Z9"}
    )

    assert response.status_code == 422
    assert _me(isolated_client)["preferred_level"] != "Z9"


def test_listening_uses_the_saved_level_when_none_is_passed(isolated_client: TestClient):
    profile = _me(isolated_client)
    isolated_client.patch(f"/api/profiles/{profile['id']}", json={"preferred_level": "C1"})

    tasks = isolated_client.get("/api/listening/tasks").json()

    assert tasks, "C1 has curated listening tasks"
    assert {task["level"] for task in tasks} == {"C1"}


def test_progress_summary_uses_the_saved_level(isolated_client: TestClient):
    profile = _me(isolated_client)
    isolated_client.patch(f"/api/profiles/{profile['id']}", json={"preferred_level": "B2"})

    body = isolated_client.get("/api/progress/summary").json()

    assert body.get("level") == "B2"


def test_changing_the_level_keeps_history(isolated_client: TestClient):
    """Switching level must not reset attempts or mastery."""

    profile = _me(isolated_client)
    before = _me(isolated_client)["attempts"]

    isolated_client.patch(f"/api/profiles/{profile['id']}", json={"preferred_level": "C2"})
    after = _me(isolated_client)

    assert after["attempts"] == before


@pytest.mark.parametrize("level", ["A2", "B1", "B2", "C1", "C2"])
def test_every_level_round_trips(isolated_client: TestClient, level: str):
    profile = _me(isolated_client)

    isolated_client.patch(f"/api/profiles/{profile['id']}", json={"preferred_level": level})

    assert _me(isolated_client)["preferred_level"] == level
