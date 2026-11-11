"""Test configuration.

The environment must be configured before importing the application so that
the global engine points at a throwaway SQLite database.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

_TMP_DIR = Path(tempfile.mkdtemp(prefix="cambridge-tests-"))
os.environ["CAMBRIDGE_DATABASE_URL"] = f"sqlite:///{_TMP_DIR / 'test.db'}"
os.environ["CAMBRIDGE_AUTO_CREATE_DB"] = "true"
os.environ["CAMBRIDGE_AUTO_SEED"] = "true"
os.environ["CAMBRIDGE_LLM_PROVIDER"] = "stub"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as test_client:
        yield test_client
