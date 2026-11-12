"""Attach a recorded audio file to a listening task.

The trainer does not download audio from third-party sites. If you own or have
licensed a recording, this script copies it into the audio folder and points the
task at it, so the UI switches from synthesised speech to real playback.

Usage:

    python scripts/attach_audio.py C1-LISTEN-LECTURE-01 ~/Downloads/talk.mp3
    python scripts/attach_audio.py C1-LISTEN-LECTURE-01 --remove

The exercise id is the one shown by GET /api/listening/tasks, for example
`curated-c1-listen-lecture-01`.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import select  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.engines.knowledge.audio_files import (  # noqa: E402
    AUDIO_EXTENSIONS,
    audio_directory,
)
from app.models import Exercise  # noqa: E402


def _find_task(db, needle: str) -> Exercise | None:
    needle = needle.strip().lower()
    candidates = db.scalars(select(Exercise).where(Exercise.skill == "LISTENING")).all()
    for exercise in candidates:
        if exercise.id.lower() == needle:
            return exercise
    for exercise in candidates:
        if needle in exercise.id.lower():
            return exercise
    return None


def list_tasks(db) -> None:
    rows = db.scalars(
        select(Exercise).where(Exercise.skill == "LISTENING").order_by(Exercise.id)
    ).all()
    for exercise in rows:
        mode = "RECORDED" if exercise.audio_ref else "SYNTHESISED"
        print(f"{exercise.id:42s} {mode:12s} {exercise.title}")


def attach(target: str, source: Path) -> int:
    suffix = source.suffix.lower()
    if suffix not in AUDIO_EXTENSIONS:
        print(
            f"Unsupported extension '{suffix}'. Allowed: {', '.join(AUDIO_EXTENSIONS)}",
            file=sys.stderr,
        )
        return 2
    if not source.is_file():
        print(f"No such file: {source}", file=sys.stderr)
        return 2

    with SessionLocal() as db:
        exercise = _find_task(db, target)
        if exercise is None:
            print(f"No listening task matches '{target}'. Available tasks:", file=sys.stderr)
            list_tasks(db)
            return 1

        destination = audio_directory() / f"{exercise.id.lower()}{suffix}"
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
        exercise.audio_ref = destination.name
        exercise.audio_mode = "RECORDED"
        db.commit()

    print(f"Attached {source.name} to {exercise.id} as {destination.name}")
    print(f"Audio folder: {audio_directory()} (gitignored)")
    return 0


def remove(target: str) -> int:
    with SessionLocal() as db:
        exercise = _find_task(db, target)
        if exercise is None:
            print(f"No listening task matches '{target}'", file=sys.stderr)
            return 1
        if exercise.audio_ref:
            path = audio_directory() / exercise.audio_ref
            path.unlink(missing_ok=True)
        exercise.audio_ref = None
        exercise.audio_mode = "SYNTHESISED"
        db.commit()
    print(f"{exercise.id} now uses synthesised audio")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", nargs="?", help="Task id, or a unique fragment of it")
    parser.add_argument("file", nargs="?", type=Path, help="Audio file to attach")
    parser.add_argument("--remove", action="store_true", help="Detach the audio")
    parser.add_argument("--list", action="store_true", help="List listening tasks")
    args = parser.parse_args()

    get_settings().ensure_directories()

    if args.list:
        with SessionLocal() as db:
            list_tasks(db)
        return 0
    if not args.task:
        parser.error("a task id is required")
    if args.remove:
        return remove(args.task)
    if args.file is None:
        parser.error("a file is required unless --remove or --list is used")
    return attach(args.task, args.file)


if __name__ == "__main__":
    raise SystemExit(main())
