"""Bring the database schema up to date before the app serves traffic.

The app creates missing tables with `Base.metadata.create_all`, which is enough
for a brand-new database but cannot add a column to a table that already exists.
Schema changes therefore live in Alembic, and this script is what the deployment
runs before starting the new containers.

It handles the three states a database can be in:

* **Tracked by Alembic** (`alembic_version` has a revision): the pending
  migrations are applied normally.
* **Created by `create_all` and not tracked**: the schema is stamped at
  `CREATE_ALL_BASELINE` and then upgraded, so the migrations that follow run and
  the ones already applied by `create_all` do not.
* **Empty or fresh**: `alembic upgrade head` builds the schema from scratch.

Running it twice is a no-op, which is what makes it safe to call on every
deploy.
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, inspect, text  # noqa: E402

from app.config import get_settings  # noqa: E402

# The newest revision whose schema `create_all` also produced. A database that
# was created that way has every table and column up to here, so it must be
# stamped at this point rather than at `base`.
#
# When a migration is added that `create_all` does not reflect (a new column on
# an existing table, like the cloze `difficulty`), this constant stays where it
# is: an untracked database still needs to replay that migration. A database
# built by `create_all` *after* the change already has the column, which the
# `difficulty` check below detects, so it is stamped at head instead.
CREATE_ALL_BASELINE = "f8b3d62c1a04"


def _alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    # Absolute, so the script works from any working directory.
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


def _current_revision(url: str) -> str | None:
    engine = create_engine(url)
    try:
        tables = set(inspect(engine).get_table_names())
        if "alembic_version" not in tables:
            return None
        with engine.connect() as connection:
            row = connection.execute(text("SELECT version_num FROM alembic_version")).first()
        return str(row[0]) if row else None
    finally:
        engine.dispose()


def _has_column(url: str, table: str, column: str) -> bool:
    engine = create_engine(url)
    try:
        inspector = inspect(engine)
        if table not in inspector.get_table_names():
            return False
        return column in {entry["name"] for entry in inspector.get_columns(table)}
    finally:
        engine.dispose()


def main() -> int:
    settings = get_settings()
    url = settings.database_url
    config = _alembic_config()
    current = _current_revision(url)

    if current:
        print(f"Base de datos en {current}; aplicando migraciones pendientes…")
        command.upgrade(config, "head")
    elif _has_column(url, "vocabulary_clozes", "difficulty"):
        # create_all already built the current schema; record that instead of
        # replaying migrations against tables that exist.
        print("Esquema creado por la app y ya actualizado; marcando como head.")
        command.stamp(config, "head")
    elif _has_column(url, "vocabulary_entries", "id"):
        print(f"Esquema creado por la app sin revisión; marcando {CREATE_ALL_BASELINE}.")
        command.stamp(config, CREATE_ALL_BASELINE)
        command.upgrade(config, "head")
    else:
        print("Base de datos vacía; creando el esquema con las migraciones…")
        command.upgrade(config, "head")

    final = _current_revision(url)
    print(f"Esquema al día: {final}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
