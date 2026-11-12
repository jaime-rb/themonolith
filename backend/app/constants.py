"""Stable identifiers shared across the application.

These values are part of the public catalogue contract: do not rename them
without a migration plan. See docs/catalog-format.md.
"""

from __future__ import annotations

LEVEL_CODES: tuple[str, ...] = ("A2", "B1", "B2", "C1", "C2")

LEVEL_META: dict[str, dict[str, object]] = {
    "A2": {"name": "A2", "exam_name": "A2 Key", "sort_order": 1},
    "B1": {"name": "B1", "exam_name": "B1 Preliminary", "sort_order": 2},
    "B2": {"name": "B2", "exam_name": "B2 First", "sort_order": 3},
    "C1": {"name": "C1", "exam_name": "C1 Advanced", "sort_order": 4},
    "C2": {"name": "C2", "exam_name": "C2 Proficiency", "sort_order": 5},
}

SKILLS: tuple[str, ...] = (
    "READING",
    "USE_OF_ENGLISH",
    "WRITING",
    "LISTENING",
    "SPEAKING",
)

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
PROMPT_VERSION = "v1"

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
