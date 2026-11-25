"""Build a starter vocabulary list from this repository's own catalogue.

No third-party word list is used or downloaded. This script takes the topics and
subtopics already authored in `data/syllabus/`, extracts the multi-word and
single-word terms, and writes a CSV that `scripts/import_wordlist.py` can load.

The result is honest about what it is: vocabulary that the app already teaches,
not a CEFR frequency list. Levels come from the topic's own level, so a B2 topic
yields B2 words — an approximation, labelled as such in the entry source.

Usage:

    python scripts/build_starter_vocabulary.py
    python scripts/build_starter_vocabulary.py --output data/vocabulary/starter.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SYLLABUS = REPO_ROOT / "data" / "syllabus"
DEFAULT_OUTPUT = REPO_ROOT / "data" / "vocabulary" / "starter.csv"

LEVEL_ORDER = ["A1", "A2", "B1", "B2", "C1", "C2"]
LEVEL_ALIASES = {"A2": "A2", "B1": "B1", "B2": "B2", "C1": "C1", "C2": "C2"}

# Words that are grammar metalanguage rather than vocabulary a learner needs to
# review as a lexical item.
STOPWORDS = {
    "the", "a", "an", "of", "and", "or", "to", "in", "on", "for", "with", "as",
    "be", "is", "are", "was", "were", "used", "use", "using", "form", "forms",
    "including", "include", "e.g.", "etc", "etc.", "such", "when", "which", "who",
    "that", "this", "these", "those", "it", "its", "their", "your", "you", "we",
    # Grammar metalanguage: these name a rule, not a word to learn.
    "verb", "verbs", "noun", "nouns", "adjective", "adjectives", "adverb", "adverbs",
    "preposition", "prepositions", "pronoun", "pronouns", "clause", "clauses",
    "sentence", "sentences", "tense", "tenses", "question", "questions",
    "negative", "affirmative", "interrogative", "singular", "plural", "countable",
    "uncountable", "word", "words", "phrase", "phrases", "structure", "structures",
    "order", "position", "pattern", "patterns", "form", "forms", "function",
}
# Terms that describe a category of language rather than a word to learn.
METALANGUAGE = {
    "collocations", "collocation", "vocabulary", "words", "word", "phrases",
    "expressions", "idioms", "describing", "descriptions", "talking about",
    "referring to", "compound", "compounds", "prefixes", "suffixes", "prefix",
    "suffix", "synonyms", "antonyms", "register", "formal", "informal",
    "academic", "everyday", "common", "useful", "advanced", "basic",
}
WORD = re.compile(r"^[a-z][a-z'\-\s]*[a-z]$")
# Only these categories describe lexis. Everything else in the catalogue is a
# grammar point, and turning "adverb position" into a flashcard would be wrong.
LEXICAL_CATEGORIES = {"vocabulary", "collocations", "phrasal_verbs", "word_formation"}


def _is_usable(term: str) -> bool:
    cleaned = term.strip().lower()
    if not cleaned or cleaned in STOPWORDS:
        return False
    if len(cleaned) < 3:
        return False
    if not WORD.match(cleaned):
        return False
    return any(character.isalpha() for character in cleaned)


def _harvest_terms(payload: dict) -> list[str]:
    """Lexical terms worth reviewing from one catalogue object.

    `focus` holds the actual words a topic teaches ("climate", "subsidy").
    `subtopics` and `tags` are used only for lexical categories, because in a
    grammar topic they name a rule rather than a word.
    """

    terms: list[str] = [str(value) for value in payload.get("focus") or []]
    category = str(payload.get("category", "")).strip().lower()
    if category in LEXICAL_CATEGORIES:
        terms.extend(str(value) for value in payload.get("subtopics") or [])
    return terms


def collect() -> list[dict[str, str]]:
    """Whole phrases only: a lexical item is what the catalogue says it teaches."""

    rows: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(term: str, level: str, topic: str, category: str) -> None:
        cleaned = term.strip().lower()
        key = (cleaned, level)
        if not _is_usable(cleaned) or key in seen:
            return
        words = cleaned.split()
        # Reject a term that is only metalanguage, e.g. "academic collocations",
        # "describing people" or "common phrases": those name a category, not a
        # word a learner reviews.
        if any(word in METALANGUAGE for word in words):
            return
        if len(words) == 1 and cleaned.endswith("s") and cleaned[:-1] in STOPWORDS:
            return
        if any(word in STOPWORDS for word in words) and len(words) <= 2:
            return
        seen.add(key)
        rows.append(
            {
                "word": cleaned,
                "level": level,
                "topic": topic[:120],
                "pos": "phrase" if len(words) > 1 else "",
                "guideword": category[:120],
            }
        )

    shared = SYLLABUS / "shared"
    for path in sorted(shared.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for concept in payload.get("concepts", []):
            category = str(concept.get("category", "")).lower()
            if category not in LEXICAL_CATEGORIES:
                continue
            levels = [
                level
                for level in LEVEL_ORDER
                if level in (concept.get("level_requirements") or {})
            ] or ["B1"]
            level = sorted(levels, key=LEVEL_ORDER.index)[0]
            topic = str(concept.get("name") or concept.get("id") or "").lower()
            for term in _harvest_terms(concept):
                add(term, level, topic, category)

    for level_dir in sorted(SYLLABUS.glob("levels/*")):
        level = LEVEL_ALIASES.get(level_dir.name.upper())
        if level is None:
            continue
        for path in sorted(level_dir.glob("*.json")):
            if path.name in {
                "exam_structure.json",
                "learning_objectives.json",
            }:
                continue
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            for topic in payload.get("topics", []):
                category = str(topic.get("category", "")).lower()
                if category not in LEXICAL_CATEGORIES:
                    continue
                name = str(topic.get("name") or topic.get("id") or "").lower()
                for term in _harvest_terms(topic):
                    add(term, level, name, category)

    rows.sort(key=lambda row: (LEVEL_ORDER.index(row["level"]), row["word"]))
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    rows = collect()
    if not rows:
        raise SystemExit("No terms were harvested; is data/syllabus/ populated?")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle, fieldnames=["word", "level", "pos", "guideword", "topic"]
        )
        writer.writeheader()
        writer.writerows(rows)

    counts = Counter(row["level"] for row in rows)
    print(f"Wrote {len(rows)} terms to {args.output}")
    print("  by level:", dict(sorted(counts.items(), key=lambda item: LEVEL_ORDER.index(item[0]))))
    print(
        "\nThese terms come from this repository's own catalogue: they are the "
        "vocabulary the app already teaches, not a CEFR frequency list."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
