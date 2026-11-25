#!/usr/bin/env bash
# Check that the factory itself is coherent.
#
# This is the pre-commit gate: configuration parses, schemas are valid Draft
# 2020-12, every registered project exists and its manifests match their schema,
# and every template carries a manifest. It changes nothing.
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON="${PYTHON:-$ROOT/.venv/bin/python}"

if [ ! -x "$PYTHON" ]; then
    echo "No Python at $PYTHON. Create it with: python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'" >&2
    exit 1
fi

"$PYTHON" -m factory.provisioner.cli --root "$ROOT" validate "$@"
