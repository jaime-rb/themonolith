"""Lightweight spaced-repetition scheduling.

The interval grows after consecutive correct reviews and resets after an
error. Ease is adjusted gradually, in the spirit of SM-2 but intentionally
simple and fully deterministic.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

BASE_INTERVALS_DAYS = (1.0, 3.0, 7.0, 16.0, 35.0, 60.0)


@dataclass
class ReviewUpdate:
    due_at: datetime
    interval_days: float
    ease: float
    reps: int
    lapses: int
    last_result: bool


def next_review(
    *,
    correct: bool,
    ease: float,
    reps: int,
    lapses: int,
    now: datetime,
) -> ReviewUpdate:
    if correct:
        new_reps = reps + 1
        index = min(new_reps - 1, len(BASE_INTERVALS_DAYS) - 1)
        interval = BASE_INTERVALS_DAYS[index] * (max(ease, 1.3) / 2.5)
        new_ease = min(2.8, ease + 0.05)
        new_lapses = lapses
    else:
        new_reps = 0
        interval = 1.0
        new_ease = max(1.3, ease - 0.2)
        new_lapses = lapses + 1

    interval = round(interval, 1)
    return ReviewUpdate(
        due_at=now + timedelta(days=interval),
        interval_days=interval,
        ease=round(new_ease, 2),
        reps=new_reps,
        lapses=new_lapses,
        last_result=correct,
    )
