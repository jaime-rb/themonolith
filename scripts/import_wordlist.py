"""Import a vocabulary list from a file you are allowed to use.

The trainer ships no third-party word list. This command reads a CSV or TSV that
you provide, so the app never redistributes a licensed database. Record where the
list came from with `--source`, because a year later nobody remembers.

Expected columns (a header row is required, order does not matter):

    word,pos,level,guideword,topic,definition,example

`word` and `level` are mandatory. Level must be A1–C2. Everything else is
optional, which means a bare `word,level` file also works.

Usage:

    python scripts/import_wordlist.py --file mylist.csv --source "my school licence"
    python scripts/import_wordlist.py --file list.tsv --delimiter tab --dry-run
    python scripts/import_wordlist.py --file list.csv --deactivate-missing
    python scripts/import_wordlist.py --file list.csv --source "EVP Online" --replace
    python scripts/import_wordlist.py --file list.csv --if-empty   # seed only
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import delete, func, select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import VocabularyEntry, VocabularyState  # noqa: E402

LEVELS = {"A1", "A2", "B1", "B2", "C1", "C2"}
REQUIRED = ("word", "level")
KNOWN_COLUMNS = (*REQUIRED, "pos", "guideword", "topic", "definition", "example")


def _clean(value: str | None) -> str:
    return (value or "").strip()


def _normalise_row(row: dict[str, str]) -> dict[str, str] | None:
    """Return a cleaned row, or None when it cannot be used."""

    lowered = {str(key).strip().lower(): _clean(value) for key, value in row.items() if key}
    word = lowered.get("word", "")
    level = lowered.get("level", "").upper()
    if not word or level not in LEVELS:
        return None
    return {
        "display": word,
        "word_key": word.lower(),
        "cefr_level": level,
        "part_of_speech": lowered.get("pos", "")[:30],
        "guideword": lowered.get("guideword", "")[:120],
        "topic": lowered.get("topic") or None,
        "definition": lowered.get("definition") or None,
        "example": lowered.get("example") or None,
    }


def read_rows(path: Path, delimiter: str) -> tuple[list[dict[str, str]], list[str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter=delimiter)
        headers = [str(name).strip().lower() for name in (reader.fieldnames or [])]
        missing = [column for column in REQUIRED if column not in headers]
        if missing:
            raise SystemExit(
                f"The file has no {', '.join(missing)} column. "
                f"Found: {', '.join(headers) or '(nothing)'}. "
                f"Expected at least: {', '.join(REQUIRED)}"
            )
        unknown = [column for column in headers if column and column not in KNOWN_COLUMNS]
        return list(reader), unknown


def import_rows(
    rows: list[dict[str, str]],
    *,
    source: str,
    source_ref: str | None,
    dry_run: bool,
    deactivate_missing: bool,
    replace: bool = False,
) -> dict[str, object]:
    accepted: list[dict[str, str]] = []
    skipped = 0
    for raw in rows:
        cleaned = _normalise_row(raw)
        if cleaned is None:
            skipped += 1
            continue
        accepted.append(cleaned)

    # Later duplicates of the same sense win: a file with two edits of one entry
    # should end with the last one, not with an arbitrary row. The key matches the
    # database constraint, level included, because "at least" is a different
    # entry at A2, B1 and B2.
    unique: dict[tuple[str, str, str, str], dict[str, str]] = {}
    duplicates = 0
    for row in accepted:
        key = (
            row["word_key"],
            row["part_of_speech"],
            row["guideword"],
            row["cefr_level"],
        )
        if key in unique:
            duplicates += 1
        unique[key] = row

    report: dict[str, object] = {
        "rows": len(rows),
        "accepted": len(unique),
        "skipped": skipped,
        "duplicates": duplicates,
        "created": 0,
        "updated": 0,
        "deactivated": 0,
        "deleted": 0,
        "deleted_states": 0,
        "carried_over": 0,
        "by_level": dict(Counter(row["cefr_level"] for row in unique.values())),
    }
    if dry_run:
        return report

    with SessionLocal() as db:
        carried: dict[tuple[str, str, str, str], dict[str, str | None]] = {}
        if replace:
            # A definition is content, not part of the list's identity: the CSV
            # may carry no meaning at all while the row has one that was already
            # written (or paid for). Keep those, keyed by the sense that
            # survives, and re-apply them below.
            carried = {
                (
                    entry.word_key,
                    entry.part_of_speech,
                    entry.guideword,
                    entry.cefr_level,
                ): {
                    "definition": entry.definition,
                    "example": entry.example,
                    "definition_source": entry.definition_source,
                }
                for entry in db.scalars(
                    select(VocabularyEntry).where(
                        VocabularyEntry.definition.is_not(None)
                    )
                ).all()
            }

            # Overwrite means overwrite: everything goes, whatever its source,
            # and the learner's progress for those words with it. Doing it in
            # this same transaction means a failure below leaves the old list
            # intact instead of an empty table.
            report["deleted_states"] = int(
                db.execute(delete(VocabularyState)).rowcount or 0
            )
            report["deleted"] = int(db.execute(delete(VocabularyEntry)).rowcount or 0)
            db.flush()

        existing = {
            (
                entry.word_key,
                entry.part_of_speech,
                entry.guideword,
                entry.cefr_level,
            ): entry
            for entry in db.scalars(select(VocabularyEntry)).all()
        }
        seen: set[tuple[str, str, str, str]] = set()

        for key, row in unique.items():
            seen.add(key)
            entry = existing.get(key)
            # A definition from the file wins; otherwise a meaning the row
            # already had is carried over rather than lost with the old row.
            remembered = carried.get(key, {})
            definition = row["definition"] or remembered.get("definition")
            example = row["example"] or remembered.get("example")
            definition_source = (
                None if row["definition"] else remembered.get("definition_source")
            )
            if not row["definition"] and remembered.get("definition"):
                report["carried_over"] = int(report["carried_over"]) + 1

            if entry is None:
                entry = VocabularyEntry(
                    word_key=row["word_key"],
                    display=row["display"],
                    part_of_speech=row["part_of_speech"],
                    guideword=row["guideword"],
                    cefr_level=row["cefr_level"],
                    topic=row["topic"],
                    definition=definition,
                    example=example,
                    definition_source=definition_source,
                    source=source,
                    source_ref=source_ref,
                    active=True,
                )
                db.add(entry)
                report["created"] = int(report["created"]) + 1
            else:
                entry.display = row["display"]
                entry.topic = row["topic"]
                entry.definition = definition
                entry.example = example
                entry.source = source
                entry.source_ref = source_ref
                entry.active = True
                report["updated"] = int(report["updated"]) + 1

        if deactivate_missing:
            # Only entries from this same source. Otherwise importing a second
            # list would silently retire the first one, which is not what
            # "deactivate what is missing from this file" can reasonably mean.
            for key, entry in existing.items():
                if key not in seen and entry.active and entry.source == source:
                    entry.active = False
                    report["deactivated"] = int(report["deactivated"]) + 1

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
    parser.add_argument(
        "--source",
        default="manual",
        help="Where this list came from, e.g. 'institutional licence 2026'",
    )
    parser.add_argument("--source-ref", default=None, help="URL or licence reference")
    parser.add_argument(
        "--dry-run", action="store_true", help="Parse and report without writing"
    )
    parser.add_argument(
        "--deactivate-missing",
        action="store_true",
        help=(
            "Deactivate entries from the same --source that are not in this file. "
            "Entries imported from other sources are never touched."
        ),
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help=(
            "Delete every existing word (and the learner progress attached to "
            "those words) before importing, so the list in the database is "
            "exactly this file. Back up database/cambridge.db first."
        ),
    )
    parser.add_argument(
        "--if-empty",
        action="store_true",
        help=(
            "Do nothing when the vocabulary table already has entries. The "
            "deployment uses this to seed a fresh database: re-importing would "
            "replace each stored definition with the file's (the EVP list has "
            "none), erasing definitions generated in the app."
        ),
    )
    args = parser.parse_args(argv)

    if args.if_empty:
        with SessionLocal() as db:
            existing = int(
                db.scalar(select(func.count()).select_from(VocabularyEntry)) or 0
            )
        if existing:
            print(
                f"Skipped: {existing} vocabulary entries already in the database "
                f"(--if-empty). Omit the flag to import anyway."
            )
            return 0

    if not args.file.is_file():
        raise SystemExit(f"No such file: {args.file}")

    delimiter = {
        "comma": ",",
        "tab": "\t",
        "semicolon": ";",
    }.get(args.delimiter) or ("\t" if args.file.suffix.lower() == ".tsv" else ",")

    rows, unknown = read_rows(args.file, delimiter)
    if unknown:
        print(f"Ignoring unknown columns: {', '.join(unknown)}")

    report = import_rows(
        rows,
        source=args.source,
        source_ref=args.source_ref,
        dry_run=args.dry_run,
        deactivate_missing=args.deactivate_missing,
        replace=args.replace,
    )
    verb = "Would import" if args.dry_run else "Imported"
    print(f"{verb} {report['accepted']} entries from {args.file.name}")
    if args.replace:
        if args.dry_run:
            print("  --replace: every existing word would be deleted first")
        else:
            print(f"  deleted: {report['deleted']} words, {report['deleted_states']} progress rows")
        if report["carried_over"]:
            print(f"  definitions kept from the replaced rows: {report['carried_over']}")
    print(f"  created: {report['created']}   updated: {report['updated']}")
    if report["duplicates"]:
        print(f"  duplicate senses collapsed: {report['duplicates']}")
    if report["skipped"]:
        print(f"  skipped (missing word or bad level): {report['skipped']}")
    if report["deactivated"]:
        print(f"  deactivated (absent from this file): {report['deactivated']}")
    print(f"  by level: {report['by_level']}")
    if report["accepted"] == 0:
        print("Nothing to import: check the header row and the level values.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
