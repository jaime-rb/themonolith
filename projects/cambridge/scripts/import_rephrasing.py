"""Import the rephrasing structures a learner practises.

The app ships no list of its own. This reads a CSV you provide and stores one row
per transformation, so the section works with whatever list you are licensed to
use.

Expected columns (a header row is required, order does not matter, and both
Spanish and English headers are accepted):

    level, category, text      (Nivel, Categoria, Estructura_o_expresion)

Usage:

    python scripts/import_rephrasing.py --file data/rephrasing/structures.csv
    python scripts/import_rephrasing.py --file list.csv --dry-run
    python scripts/import_rephrasing.py --file list.csv --source "my list" --replace
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import delete, select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import RephrasingStructure  # noqa: E402

LEVELS = {"A1", "A2", "B1", "B2", "C1", "C2"}

# The list the author of this project used is in Spanish; accepting both spellings
# means a translated file does not need editing by hand.
HEADER_ALIASES = {
    "level": ("level", "nivel"),
    "category": ("category", "categoria", "categoría"),
    "text": (
        "text",
        "structure",
        "estructura",
        "estructura_o_expresion",
        "estructura_o_expresión",
    ),
}


def _clean(value: str | None) -> str:
    return " ".join((value or "").split())


def _pick(row: dict[str, str], field: str) -> str:
    for alias in HEADER_ALIASES[field]:
        if alias in row:
            return _clean(row[alias])
    return ""


def read_rows(path: Path, delimiter: str) -> tuple[list[dict[str, str]], list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=delimiter)
        headers = {
            str(name).strip().lower().replace(" ", "_"): name
            for name in (reader.fieldnames or [])
            if name
        }
        missing = [
            field
            for field, aliases in HEADER_ALIASES.items()
            if not any(alias in headers for alias in aliases)
        ]
        if missing:
            raise SystemExit(
                f"The file has no {', '.join(missing)} column. "
                f"Found: {', '.join(headers) or '(nothing)'}. "
                "Expected at least: level, category, text"
            )
        # Rename the columns to the canonical names so the rest is simple.
        renamed = [
            {
                canonical: next(
                    (row.get(headers[a], "") for a in aliases if a in headers), ""
                )
                for canonical, aliases in HEADER_ALIASES.items()
            }
            for row in reader
        ]
        return renamed, []


def import_rows(
    rows: list[dict[str, str]],
    *,
    source: str,
    dry_run: bool,
    replace: bool = False,
) -> dict[str, object]:
    accepted: list[dict[str, str]] = []
    skipped = 0
    for raw in rows:
        level = _pick(raw, "level").upper()
        text = _pick(raw, "text")
        if level not in LEVELS or not text:
            skipped += 1
            continue
        accepted.append(
            {
                "level": level,
                "category": _pick(raw, "category") or "Sin categoría",
                "text": text[:300],
                "text_key": " ".join(text.lower().split())[:300],
            }
        )

    unique: dict[tuple[str, str], dict[str, str]] = {}
    duplicates = 0
    for row in accepted:
        key = (row["level"], row["text_key"])
        if key in unique:
            duplicates += 1
        unique[key] = row

    by_level = Counter(row["level"] for row in unique.values())
    by_category = Counter(f"{row['level']} · {row['category']}" for row in unique.values())
    report: dict[str, object] = {
        "rows": len(rows),
        "accepted": len(unique),
        "skipped": skipped,
        "duplicates": duplicates,
        "created": 0,
        "updated": 0,
        "deleted": 0,
        "by_level": dict(sorted(by_level.items())),
        "by_category": dict(sorted(by_category.items())),
    }
    if dry_run:
        return report

    with SessionLocal() as db:
        if replace:
            report["deleted"] = int(db.execute(delete(RephrasingStructure)).rowcount or 0)
            db.flush()

        existing = {
            (row.level, row.text_key): row
            for row in db.scalars(select(RephrasingStructure)).all()
        }
        for key, row in unique.items():
            current = existing.get(key)
            if current is None:
                db.add(RephrasingStructure(**row, source=source, active=True))
                report["created"] = int(report["created"]) + 1
            else:
                current.category = row["category"]
                current.text = row["text"]
                current.source = source
                current.active = True
                report["updated"] = int(report["updated"]) + 1
        db.commit()

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True, type=Path, help="CSV or TSV file")
    parser.add_argument(
        "--delimiter",
        default="auto",
        choices=["auto", "comma", "tab", "semicolon"],
        help="Field separator; auto sniffs .tsv files",
    )
    parser.add_argument("--source", default="manual", help="Where this list came from")
    parser.add_argument("--dry-run", action="store_true", help="Parse and report without writing")
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Delete every existing structure first, so the database matches this file",
    )
    args = parser.parse_args(argv)

    if not args.file.is_file():
        raise SystemExit(f"No such file: {args.file}")

    delimiter = {
        "comma": ",",
        "tab": "\t",
        "semicolon": ";",
    }.get(args.delimiter) or ("\t" if args.file.suffix.lower() == ".tsv" else ",")

    rows, _ = read_rows(args.file, delimiter)
    report = import_rows(
        rows, source=args.source, dry_run=args.dry_run, replace=args.replace
    )

    verb = "Would import" if args.dry_run else "Imported"
    print(f"{verb} {report['accepted']} structures from {args.file.name}")
    if args.replace:
        if args.dry_run:
            print("  --replace: every existing structure would be deleted first")
        else:
            print(f"  deleted: {report['deleted']} structures")
    print(f"  created: {report['created']}   updated: {report['updated']}")
    if report["duplicates"]:
        print(f"  duplicates collapsed: {report['duplicates']}")
    if report["skipped"]:
        print(f"  skipped (missing level or text): {report['skipped']}")
    print(f"  by level: {report['by_level']}")
    if report["accepted"] == 0:
        print("Nothing to import: check the header row and the level values.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
