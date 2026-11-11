"""Analytics Engine.

Reads attempts and exercises to produce the statistics shown to the learner.
It never mutates learning data: aggregates are derived and can always be
recomputed from the append-only attempt history.
"""

from app.engines.analytics.service import (
    SUPPORTED_GRANULARITIES,
    build_by_exercise_type,
    build_by_skill,
    build_by_topic,
    build_compare,
    build_error_stats,
    build_evolution,
    build_overview,
    parse_period,
)

__all__ = [
    "SUPPORTED_GRANULARITIES",
    "build_by_exercise_type",
    "build_by_skill",
    "build_by_topic",
    "build_compare",
    "build_error_stats",
    "build_evolution",
    "build_overview",
    "parse_period",
]
