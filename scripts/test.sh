#!/usr/bin/env bash
# Run every test in the factory: the platform's own, then each project's.
#
# A project keeps its tests where its stack expects them, so this script is what
# makes "the whole monorepo is green" a single command. It stops at the first
# failing suite: a broken platform makes the project results meaningless.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-$ROOT/.venv/bin/python}"

echo "==> factory tests"
"$PYTHON" -m pytest -q "$ROOT/tests"

for project in "$ROOT"/projects/*/; do
    name="$(basename "$project")"
    # A project's tests run with the project's own environment, because its
    # dependencies are its own.
    if [ -d "$project/backend/tests" ]; then
        echo "==> $name: backend tests"
        ( cd "$project/backend" && "$PYTHON" -m pytest -q )
    fi
done

echo "All suites passed."
