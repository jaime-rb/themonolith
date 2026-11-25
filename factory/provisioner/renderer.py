"""Copying a template into a project directory.

Three decisions worth stating:

* **Jinja2 with `StrictUndefined`.** A typo in a template variable fails loudly
  instead of rendering an empty string into a manifest, which is the kind of bug
  that only shows up three commands later.
* **Binary files are copied, not rendered.** Rendering a PNG as text corrupts
  it, and a template may legitimately carry fixtures or images.
* **The destination parent is created.** Rendering a nested file (`brain/x.md`)
  must not depend on the caller having created the folder first.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Iterable

from jinja2 import Environment, StrictUndefined, TemplateError

from factory.core.exceptions import FactoryError

# Extensions that are always copied byte for byte. Everything else is treated as
# text and rendered; a template author who needs a binary of another kind can add
# it here.
_BINARY_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".webp",
    ".pdf",
    ".zip",
    ".gz",
    ".woff",
    ".woff2",
    ".ttf",
    ".mp3",
    ".wav",
    ".webm",
}


def build_environment() -> Environment:
    return Environment(
        undefined=StrictUndefined,
        autoescape=False,
        keep_trailing_newline=True,
    )


def is_binary(path: Path) -> bool:
    return path.suffix.lower() in _BINARY_SUFFIXES


def render_file(source: Path, destination: Path, context: dict[str, Any]) -> None:
    """Render one text file into `destination`."""

    try:
        template = build_environment().from_string(source.read_text(encoding="utf-8"))
        rendered = template.render(**context)
    except TemplateError as exc:
        raise FactoryError(f"{source}: template error: {exc}") from exc
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(rendered, encoding="utf-8")


def render_tree(
    source: Path,
    destination: Path,
    context: dict[str, Any],
    *,
    skip: Iterable[str] = (),
) -> list[Path]:
    """Render every file under `source` into `destination`.

    Returns the written paths, which is what the provisioner reports and what a
    test asserts against. `skip` holds relative POSIX paths (e.g.
    ``template.yaml``) that describe the template rather than its content.
    """

    if not source.is_dir():
        raise FactoryError(f"Template directory not found: {source}")

    skipped = {str(entry).replace("\\", "/") for entry in skip}
    written: list[Path] = []

    for path in sorted(source.rglob("*")):
        if path.is_dir():
            continue
        relative = path.relative_to(source).as_posix()
        if relative in skipped:
            continue
        target = destination / relative
        if is_binary(path):
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        else:
            render_file(path, target, context)
        written.append(target)
    return written
