"""Stable identifiers shared across the application.

These values are part of the public catalogue contract: do not rename them
without a migration plan. See docs/catalog-format.md.
"""

from __future__ import annotations

# --- Languages -------------------------------------------------------------
#
# Levels used to be a bare CEFR code ("B1") because English was the only
# language. A second language now shares the same CEFR scale, so a level needs
# a language too. The identifier is a *key*, not a pair of columns:
#
#   English   -> "B1"      (unchanged: every stored row already uses this)
#   Norwegian -> "NO:B1"
#
# Keys are UPPERCASE on purpose. The whole codebase normalises a level with
# `.upper()` in ~30 places (route guards, stats filters, cache keys), so an
# uppercase key means `"NO:B1".upper() == "NO:B1"` and none of that code needs
# to change. The language inside a key is always lowercase when read back.
#
# English is deliberately left unprefixed. Prefixing it would mean rewriting
# the levels table, every level foreign key and the level lists stored inside
# topic JSON, for no functional gain — and rewriting a primary key is the riskiest
# migration there is. New languages are prefixed, so the two never collide.
#
# Use `level_key()` to build one and `level_language()` / `level_cefr()` to read
# one. Never split on ":" by hand.

DEFAULT_LANGUAGE = "en"
LEVEL_SEPARATOR = ":"

LANGUAGES: tuple[str, ...] = ("en", "no")

LANGUAGE_META: dict[str, dict[str, object]] = {
    "en": {
        "name": "English",
        "exam_family": "Cambridge English",
        # Folder under data/syllabus/ that holds this language's syllabus.
        "data_dir": "",
        "sort_order": 1,
    },
    "no": {
        "name": "Norsk",
        "exam_family": "Norskprøven",
        "data_dir": "norwegian",
        "sort_order": 2,
    },
}

# Every CEFR band the app understands. A language need not use all of them.
CEFR_LEVELS: tuple[str, ...] = ("A1", "A2", "B1", "B2", "C1", "C2")

# Which bands each language is prepared for. Cambridge English starts at A1 in
# the guides (the A1 syllabus is taught even though the exam starts at A2);
# Norskprøven is sat at A1 through C1.
LANGUAGE_LEVELS: dict[str, tuple[str, ...]] = {
    "en": ("A1", "A2", "B1", "B2", "C1", "C2"),
    "no": ("A1", "A2", "B1", "B2", "C1"),
}

# Cambridge exam names per band, kept here so the seed has one source.
CAMBRIDGE_EXAM_NAMES: dict[str, str] = {
    # Cambridge does not sell an A1 exam, but the A1 grammar syllabus ships with
    # the guides and beginners need somewhere to start. It is labelled by band
    # only, so nothing claims an exam that does not exist.
    "A1": "A1 (Beginner)",
    "A2": "A2 Key",
    "B1": "B1 Preliminary",
    "B2": "B2 First",
    "C1": "C1 Advanced",
    "C2": "C2 Proficiency",
}

# Norskprøven is one exam available at several bands, so every Norwegian level
# carries the same exam name and the level is what distinguishes them.
NORSKPROVE_EXAM_NAME = "Norskprøven"


def level_key(language: str, cefr: str) -> str:
    """Build the globally unique level id for a language and a CEFR band."""

    language = (language or DEFAULT_LANGUAGE).strip().lower()
    cefr = (cefr or "").strip().upper()
    if language == DEFAULT_LANGUAGE:
        return cefr
    return f"{language.upper()}{LEVEL_SEPARATOR}{cefr}"


def is_level_key(value: str | None) -> bool:
    """True when ``value`` is a level this application defines."""

    return bool(value) and value in LEVEL_CODES


def level_language(key: str | None) -> str:
    """The language a level belongs to. Unprefixed ids are English."""

    if not key:
        return DEFAULT_LANGUAGE
    if LEVEL_SEPARATOR in key:
        return key.split(LEVEL_SEPARATOR, 1)[0].lower()
    return DEFAULT_LANGUAGE


def level_cefr(key: str | None) -> str:
    """The bare CEFR band of a level id."""

    if not key:
        return ""
    if LEVEL_SEPARATOR in key:
        return key.split(LEVEL_SEPARATOR, 1)[1].upper()
    return key.upper()


def normalise_level(value: str | None) -> str:
    """Accept ``no:b1``, ``NO:B1`` or ``B1`` and return the canonical key."""

    raw = (value or "").strip()
    if not raw:
        return ""
    if LEVEL_SEPARATOR in raw:
        language, _, cefr = raw.partition(LEVEL_SEPARATOR)
        return level_key(language, cefr)
    return raw.upper()

def levels_for(language: str) -> tuple[str, ...]:
    """The level keys belonging to one language."""

    return tuple(
        level_key(language, cefr) for cefr in LANGUAGE_LEVELS.get(language, ())
    )


def level_dir_name(key: str) -> str:
    """Relative folder under ``data/syllabus`` that holds this level's files."""

    language = level_language(key)
    cefr = level_cefr(key)
    prefix = str(LANGUAGE_META.get(language, {}).get("data_dir") or "")
    return f"{prefix}/levels/{cefr}" if prefix else f"levels/{cefr}"


# Every level id the app accepts. Kept under the old name so existing guards
# (`if level not in LEVEL_CODES`) keep working unchanged.
LEVEL_CODES: tuple[str, ...] = tuple(
    level_key(language, cefr)
    for language in LANGUAGES
    for cefr in LANGUAGE_LEVELS[language]
)

LEVEL_META: dict[str, dict[str, object]] = {
    key: {
        "name": level_cefr(key),
        "exam_name": (
            CAMBRIDGE_EXAM_NAMES[level_cefr(key)]
            if level_language(key) == "en"
            else NORSKPROVE_EXAM_NAME
        ),
        "language": level_language(key),
        "sort_order": index,
    }
    for index, key in enumerate(LEVEL_CODES, start=1)
}

SKILLS: tuple[str, ...] = (
    "READING",
    "USE_OF_ENGLISH",
    "WRITING",
    "LISTENING",
    "SPEAKING",
)

# Skills each language is actually examined on. Cambridge has a Use of English
# paper; Norskprøven does not, so anything built around it is hidden there.
LANGUAGE_SKILLS: dict[str, tuple[str, ...]] = {
    "en": ("READING", "USE_OF_ENGLISH", "WRITING", "LISTENING", "SPEAKING"),
    "no": ("READING", "WRITING", "LISTENING", "SPEAKING"),
}

# Exercise formats each language's exams use. Cambridge adds word formation,
# open cloze and key word transformation; those are withheld from Norwegian
# rather than invented, because Norskprøven does not test them.
LANGUAGE_EXERCISE_TYPES: dict[str, tuple[str, ...]] = {
    "en": (
        "MULTIPLE_CHOICE",
        "OPEN_CLOZE",
        "WORD_FORMATION",
        "KEY_WORD_TRANSFORMATION",
        "GAPPED_TEXT",
        "MATCHING",
    ),
    "no": ("MULTIPLE_CHOICE", "GAPPED_TEXT", "MATCHING", "TRUE_FALSE"),
}


def language_has_skill(language: str, skill: str) -> bool:
    return skill in LANGUAGE_SKILLS.get(language, SKILLS)


def language_has_exercise_type(language: str, exercise_type: str) -> bool:
    return exercise_type in LANGUAGE_EXERCISE_TYPES.get(language, EXERCISE_TYPES)

CATEGORIES: tuple[str, ...] = (
    "GRAMMAR",
    "VOCABULARY",
    "COLLOCATIONS",
    "PHRASAL_VERBS",
    "DEPENDENT_PREPOSITIONS",
    "WORD_FORMATION",
    "COMMUNICATIVE_FUNCTIONS",
    "EXAM_STRATEGIES",
)

EXERCISE_TYPES: tuple[str, ...] = (
    "MULTIPLE_CHOICE",
    "OPEN_CLOZE",
    "WORD_FORMATION",
    "KEY_WORD_TRANSFORMATION",
    "GAPPED_TEXT",
    "MATCHING",
    "TRUE_FALSE",
)

EXERCISE_STATUSES: tuple[str, ...] = ("VALIDATED", "REJECTED", "PUBLISHED")

PRACTICE_MODES: tuple[str, ...] = (
    "ADAPTIVE",
    "TOPIC",
    "EXAM_FORMAT",
    "MOCK_EXAM",
    "ERROR_REVIEW",
    "GENERAL_STUDY",
)

# Kept for the bootstrap seed and the migration that backfills the first
# profile. Learner data is resolved from the signed profile cookie, never from
# these constants.
LOCAL_USERNAME = "local"

CORRECTION_CRITERIA_VERSION = "v1"
VALIDATOR_VERSION = "v1"
PROMPT_VERSION = "v3"

# Provider names that resolve to the offline curated bank. Everything else is
# treated as a remote model that needs an API key.
STUB_PROVIDERS: tuple[str, ...] = ("stub", "curated", "curated-stub-v1")

# DeepSeek names accepted by CAMBRIDGE_LLM_PROVIDER. A bare "deepseek" uses
# CAMBRIDGE_LLM_MODEL (or the default); every other alias pins the model. The
# last two are the ids the current API returns, the first two are legacy
# aliases that DeepSeek still accepts and maps to its current models.
DEEPSEEK_PROVIDER_ALIASES: dict[str, str] = {
    "deepseek-chat": "deepseek-chat",
    "deepseek-reasoner": "deepseek-reasoner",
    "deepseek-flash": "deepseek-flash",
    "deepseek-v4-pro": "deepseek-v4-pro",
}

# Score weighting for mastery estimation. The difficulty of an exercise is
# approximated by its maximum score (1 for standard items).
MIN_ATTEMPTS_FOR_CONFIDENCE = 4
