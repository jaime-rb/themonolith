"""Deterministic answer normalisation used by objective correction."""

from __future__ import annotations

import re
import unicodedata

# Typographic variants that learners may paste from other sources.
_TRANSLATION = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u02bc": "'",
        "\u00b4": "'",
        "`": "'",
        "\u2013": "-",
        "\u2014": "-",
    }
)

_TRAILING_PUNCTUATION = re.compile(r"[\s.!?,;:]+$")


def normalize_answer(value: str | None) -> str:
    """Normalise an answer for comparison.

    Case, surrounding whitespace, typographic apostrophes and trailing
    punctuation are ignored. Internal punctuation is preserved because it can
    be meaningful (e.g. "it's" vs "its").
    """

    if value is None:
        return ""
    text = unicodedata.normalize("NFKC", str(value)).translate(_TRANSLATION).casefold()
    text = re.sub(r"\s+", " ", text).strip()
    text = _TRAILING_PUNCTUATION.sub("", text)
    return text.strip()
