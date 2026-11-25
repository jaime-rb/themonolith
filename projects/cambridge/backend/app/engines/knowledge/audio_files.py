"""Locate recorded audio files shipped with the catalogue.

Audio is *content*, not user data, but it usually cannot be committed: exam
recordings are licensed material. The directory is therefore gitignored and
optional. When a task declares a reference that is not on disk, the importer
falls back to synthesised audio instead of shipping a player with no source.
"""

from __future__ import annotations

import mimetypes
from pathlib import Path

from app.config import get_settings

AUDIO_EXTENSIONS: tuple[str, ...] = (
    ".mp3",
    ".m4a",
    ".aac",
    ".ogg",
    ".oga",
    ".opus",
    ".wav",
    ".webm",
    ".flac",
)


def audio_directory() -> Path:
    return get_settings().listening_audio_dir


def resolve_audio_file(ref: str | None) -> Path | None:
    """Resolve a task's audio reference, refusing anything outside the folder.

    A reference is a bare file name. Absolute paths, subdirectories and `..`
    are rejected: the catalogue is data, so it must not be able to point the
    server at an arbitrary file on the machine.
    """

    if not ref:
        return None
    candidate = str(ref).strip()
    if not candidate or candidate != Path(candidate).name:
        return None
    if candidate in {".", ".."} or candidate.startswith("."):
        return None
    if Path(candidate).suffix.lower() not in AUDIO_EXTENSIONS:
        return None

    directory = audio_directory().resolve()
    path = (directory / candidate).resolve()
    if path.parent != directory:
        return None
    if not path.is_file():
        return None
    return path


def audio_media_type(path: Path) -> str:
    guessed, _ = mimetypes.guess_type(path.name)
    return guessed or "application/octet-stream"


def describe_audio_directory() -> str:
    return str(audio_directory())
