"""Make the shared fixtures available to every test in the suite."""

from __future__ import annotations

import sys
from pathlib import Path

# The fixture module lives next to the tests, not in the package under test.
# It is imported by name, not as `factory`, so it cannot shadow the real package.
sys.path.insert(0, str(Path(__file__).resolve().parent / "fixtures"))

from factory_fixtures import factory_root, settings  # noqa: E402,F401
