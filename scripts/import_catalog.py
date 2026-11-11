#!/usr/bin/env python3
"""Import the JSON syllabus catalogue into SQLite.

Usage:
    .venv/bin/python scripts/import_catalog.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal, engine  # noqa: E402
from app.engines.knowledge.importer import import_catalog  # noqa: E402
from app.models import Base  # noqa: E402


def main() -> int:
    settings = get_settings()
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        report = import_catalog(db, settings.syllabus_dir)
    print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
