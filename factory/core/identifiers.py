"""Project identifiers.

One function decides what a valid id is, because the id becomes a directory
name, a registry key and a Brain scope. Validating it in one place is what
prevents `../escape` from ever reaching the filesystem.
"""

from __future__ import annotations

import re

from factory.core.exceptions import InvalidProjectId

# Lowercase, starts with a letter or digit, then letters, digits and single
# hyphens. No dots, slashes or spaces: the id is used verbatim as a path
# segment and as a YAML key.
_PATTERN = re.compile(r"[a-z0-9][a-z0-9-]{1,49}")


def validate_project_id(value: str) -> str:
    """Return the id if it is usable, else raise.

    Two characters minimum: a one-character id is almost always a typo, and it
    makes an unreadable directory name that is hard to distinguish from a flag.
    """

    if not isinstance(value, str) or not _PATTERN.fullmatch(value):
        raise InvalidProjectId(
            f"Invalid project id {value!r}. Use 2-50 lowercase letters, digits "
            "or hyphens, starting with a letter or digit (e.g. crm-platform)."
        )
    if value.endswith("-"):
        raise InvalidProjectId(
            f"Invalid project id {value!r}: it must not end with a hyphen."
        )
    return value
