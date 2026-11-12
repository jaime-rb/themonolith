"""Test configuration.

The environment must be configured before importing the application so that
the global engine points at a throwaway SQLite database.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from uuid import uuid4

import pytest

_TMP_DIR = Path(tempfile.mkdtemp(prefix="cambridge-tests-"))
os.environ["CAMBRIDGE_DATABASE_URL"] = f"sqlite:///{_TMP_DIR / 'test.db'}"
os.environ["CAMBRIDGE_AUTO_CREATE_DB"] = "true"
os.environ["CAMBRIDGE_AUTO_SEED"] = "true"
# Never let a developer's real .env leak into the suite: without this, tests
# that check a missing key would read the real one and call the network.
os.environ["CAMBRIDGE_LLM_PROVIDER"] = "stub"
os.environ["CAMBRIDGE_LLM_MODEL"] = "curated-stub-v1"
os.environ["CAMBRIDGE_LLM_API_KEY"] = ""
# The transcription worker would load Whisper and race the tests; the queue is
# exercised directly instead.
os.environ["CAMBRIDGE_TRANSCRIPTION_WORKER"] = "off"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def create_profile(client: TestClient, name: str) -> dict:
    """Create a profile; the response also stores its signed cookie."""

    response = client.post("/api/profiles", json={"display_name": name})
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture(scope="session")
def client():
    """Shared client with an active profile cookie.

    The application bootstraps a default local profile; this fixture creates a
    second one so tests never depend on the seeded row.
    """

    with TestClient(app) as test_client:
        create_profile(test_client, "Test learner")
        yield test_client


@pytest.fixture()
def fresh_client() -> TestClient:
    """Client without a profile cookie."""

    with TestClient(app) as anonymous:
        yield anonymous


@pytest.fixture()
def other_profile_client() -> TestClient:
    """Client with its own cookie jar, used to prove profile isolation."""

    with TestClient(app) as other:
        create_profile(other, "Other learner")
        yield other


@pytest.fixture()
def isolated_client() -> TestClient:
    """Fresh profile and cookie jar for tests that need their own history."""

    with TestClient(app) as isolated:
        create_profile(isolated, f"Learner {uuid4().hex[:8]}")
        yield isolated
