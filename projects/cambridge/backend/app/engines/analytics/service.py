"""Aggregations behind the Statistics screen.

Design rules (plan §20):

- Attempts are the single source of truth; every number is derived from them.
- Periods without activity appear as zero, never interpolated.
- Every metric that compares periods reports its sample size.
- Accuracy is weighted by the item's maximum score.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import case, distinct, func, select
from sqlalchemy.orm import Session

from app.engines.analytics.periods import (
    SUPPORTED_GRANULARITIES,
    Period,
    bucket_expression,
    parse_period,
    previous_period,
)
from app.models import Attempt, ErrorRecord, Exercise, ReviewSchedule, StudySession, Topic, TopicProgress

# Baseline accuracy expected at each difficulty level. Used only to produce the
# difficulty-adjusted accuracy, never to score the learner.
EXPECTED_ACCURACY_BY_DIFFICULTY = {1: 0.90, 2: 0.80, 3: 0.65, 4: 0.50, 5: 0.40}

# Below this number of attempts a comparison is reported with low confidence.
MIN_SAMPLE = 10
MAX_TOPIC_ATTEMPTS = 20000
MAX_FILLED_BUCKETS = 130

_EXPECTED_CASE = case(
    (Exercise.difficulty <= 1, EXPECTED_ACCURACY_BY_DIFFICULTY[1]),
    (Exercise.difficulty == 2, EXPECTED_ACCURACY_BY_DIFFICULTY[2]),
    (Exercise.difficulty == 3, EXPECTED_ACCURACY_BY_DIFFICULTY[3]),
    (Exercise.difficulty == 4, EXPECTED_ACCURACY_BY_DIFFICULTY[4]),
    else_=EXPECTED_ACCURACY_BY_DIFFICULTY[5],
)


def _naive_now() -> datetime:
    """Timestamps are stored as naive UTC by SQLite."""

    return datetime.now(timezone.utc).replace(tzinfo=None)


class StatsFilters:
    def __init__(
        self,
        profile_id: int,
        period: Period,
        *,
        level: str | None = None,
        exercise_type: str | None = None,
        skill: str | None = None,
        difficulty: int | None = None,
    ) -> None:
        self.profile_id = profile_id
        self.period = period
        self.level = level.upper() if level else None
        self.exercise_type = exercise_type.upper() if exercise_type else None
        self.skill = skill.upper() if skill else None
        self.difficulty = difficulty

    def conditions(self, *, period: Period | None = None) -> list:
        window = period or self.period
        items = [
            Attempt.user_id == self.profile_id,
            Attempt.created_at >= window.start,
            Attempt.created_at < window.end,
        ]
        if self.level:
            items.append(Exercise.level_code == self.level)
        if self.exercise_type:
            items.append(Exercise.exercise_type == self.exercise_type)
        if self.skill:
            items.append(Exercise.skill == self.skill)
        if self.difficulty:
            items.append(Exercise.difficulty == self.difficulty)
        return items


def _base_columns() -> list:
    return [
        func.count(Attempt.id).label("attempts"),
        func.coalesce(
            func.sum(case((Attempt.is_correct.is_(True), 1), else_=0)), 0
        ).label("correct"),
        func.coalesce(func.sum(Attempt.score), 0.0).label("score"),
        func.coalesce(func.sum(Attempt.max_score), 0.0).label("max_score"),
        func.count(distinct(Attempt.exercise_id)).label("exercises"),
        func.avg(_EXPECTED_CASE).label("expected_accuracy"),
        func.avg(Exercise.difficulty).label("avg_difficulty"),
    ]


def _recent_columns(now: datetime) -> list:
    last_7 = now - timedelta(days=7)
    last_30 = now - timedelta(days=30)
    return [
        func.coalesce(
            func.sum(
                case(
                    (
                        (Attempt.is_correct.is_(True)) & (Attempt.created_at >= last_7),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("correct_7"),
        func.coalesce(
            func.sum(case((Attempt.created_at >= last_7, 1), else_=0)), 0
        ).label("attempts_7"),
        func.coalesce(
            func.sum(
                case(
                    (
                        (Attempt.is_correct.is_(True)) & (Attempt.created_at >= last_30),
                        1,
                    ),
                    else_=0,
                )
            ),
            0,
        ).label("correct_30"),
        func.coalesce(
            func.sum(case((Attempt.created_at >= last_30, 1), else_=0)), 0
        ).label("attempts_30"),
    ]


def _accuracy(score: float, max_score: float) -> float:
    return round(score / max_score, 4) if max_score else 0.0


def _row_to_metrics(row, global_accuracy: float, now: datetime) -> dict[str, object]:
    attempts = int(row.attempts or 0)
    correct = int(row.correct or 0)
    score = float(row.score or 0.0)
    max_score = float(row.max_score or 0.0)
    accuracy = _accuracy(score, max_score)
    expected = float(row.expected_accuracy or 0.0)

    if attempts:
        adjusted = accuracy - expected + global_accuracy
        adjusted = round(max(0.0, min(1.0, adjusted)), 4)
    else:
        adjusted = 0.0

    attempts_7 = int(getattr(row, "attempts_7", 0) or 0)
    attempts_30 = int(getattr(row, "attempts_30", 0) or 0)

    return {
        "attempts": attempts,
        "correct": correct,
        "incorrect": attempts - correct,
        "accuracy": accuracy,
        "simple_accuracy": round(correct / attempts, 4) if attempts else 0.0,
        "score": round(score, 3),
        "max_score": round(max_score, 3),
        "exercises": int(row.exercises or 0),
        "expected_accuracy": round(expected, 4),
        "adjusted_accuracy": adjusted,
        "avg_difficulty": round(float(row.avg_difficulty or 0.0), 2),
        "accuracy_last_7d": round(int(getattr(row, "correct_7", 0) or 0) / attempts_7, 4)
        if attempts_7
        else None,
        "attempts_last_7d": attempts_7,
        "accuracy_last_30d": round(int(getattr(row, "correct_30", 0) or 0) / attempts_30, 4)
        if attempts_30
        else None,
        "attempts_last_30d": attempts_30,
        "confidence": "low" if attempts and attempts < MIN_SAMPLE else "ok",
        "as_of": now.date().isoformat(),
    }


def _fetch_rows(db: Session, columns: list, conditions: list, group_by=None) -> list:
    stmt = (
        select(*columns)
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .where(*conditions)
    )
    if group_by is not None:
        stmt = stmt.group_by(group_by)
    return db.execute(stmt).all()


def _global_accuracy(db: Session, filters: StatsFilters) -> float:
    row = db.execute(
        select(
            func.coalesce(func.sum(Attempt.score), 0.0),
            func.coalesce(func.sum(Attempt.max_score), 0.0),
        )
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .where(*filters.conditions())
    ).one()
    return _accuracy(float(row[0] or 0.0), float(row[1] or 0.0))


def _active_days(db: Session, profile_id: int, period: Period) -> tuple[int, int]:
    """Return (active days in period, current streak ending today)."""

    rows = db.execute(
        select(func.strftime("%Y-%m-%d", Attempt.created_at))
        .where(
            Attempt.user_id == profile_id,
            Attempt.created_at >= period.end - timedelta(days=400),
            Attempt.created_at < period.end,
        )
        .group_by(func.strftime("%Y-%m-%d", Attempt.created_at))
        .order_by(func.strftime("%Y-%m-%d", Attempt.created_at).desc())
    ).all()
    days = [date.fromisoformat(row[0]) for row in rows if row[0]]
    in_period = sum(
        1 for day in days if period.start.date() <= day < period.end.date()
    )

    streak = 0
    if days:
        today = period.end.date() - timedelta(days=1)
        cursor = today
        if days[0] != today:
            cursor = today - timedelta(days=1)
        day_set = set(days)
        while cursor in day_set:
            streak += 1
            cursor -= timedelta(days=1)
    return in_period, streak


def _level_topics(db: Session, level: str | None) -> dict[str, Topic]:
    topics = db.scalars(select(Topic).where(Topic.active.is_(True))).all()
    if level:
        topics = [topic for topic in topics if level in (topic.levels or [])]
    return {topic.id: topic for topic in topics}


def build_overview(db: Session, filters: StatsFilters) -> dict[str, object]:
    now = _naive_now()
    row = _fetch_rows(db, _base_columns() + _recent_columns(now), filters.conditions())[0]
    global_accuracy = _accuracy(float(row.score or 0.0), float(row.max_score or 0.0))
    metrics = _row_to_metrics(row, global_accuracy, now)

    sessions_started = (
        db.scalar(
            select(func.count(StudySession.id)).where(
                StudySession.user_id == filters.profile_id,
                StudySession.started_at >= filters.period.start,
                StudySession.started_at < filters.period.end,
            )
        )
        or 0
    )
    sessions_finished = (
        db.scalar(
            select(func.count(StudySession.id)).where(
                StudySession.user_id == filters.profile_id,
                StudySession.started_at >= filters.period.start,
                StudySession.started_at < filters.period.end,
                StudySession.finished_at.is_not(None),
            )
        )
        or 0
    )

    error_rows = db.execute(
        select(ErrorRecord.resolved, func.count(ErrorRecord.id))
        .join(Attempt, ErrorRecord.attempt_id == Attempt.id)
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .where(*filters.conditions())
        .group_by(ErrorRecord.resolved)
    ).all()
    errors_open = sum(count for resolved, count in error_rows if not resolved)
    errors_resolved = sum(count for resolved, count in error_rows if resolved)

    active_days, streak = _active_days(db, filters.profile_id, filters.period)

    topic_rows = db.execute(
        select(Attempt.topic_ids)
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .where(*filters.conditions())
        .limit(MAX_TOPIC_ATTEMPTS)
    ).all()
    practised: set[str] = set()
    for (topic_ids,) in topic_rows:
        for topic_id in topic_ids or []:
            practised.add(str(topic_id))

    topics = _level_topics(db, filters.level)
    practised_known = {topic_id for topic_id in practised if topic_id in topics}
    coverage = round(len(practised_known) / len(topics), 4) if topics else 0.0

    progress_rows = db.scalars(
        select(TopicProgress).where(TopicProgress.user_id == filters.profile_id)
    ).all()
    level_progress = [row for row in progress_rows if row.topic_id in topics]
    average_mastery = (
        round(sum(row.mastery for row in level_progress) / len(level_progress), 4)
        if level_progress
        else 0.0
    )

    return {
        "period": filters.period.as_dict(),
        "filters": {
            "level": filters.level,
            "exercise_type": filters.exercise_type,
            "skill": filters.skill,
            "difficulty": filters.difficulty,
        },
        **metrics,
        "study_sessions": sessions_started,
        "sessions_finished": sessions_finished,
        "completion_rate": round(sessions_finished / sessions_started, 4)
        if sessions_started
        else 0.0,
        "active_days": active_days,
        "streak": streak,
        "errors_open": errors_open,
        "errors_resolved": errors_resolved,
        "topics_practised": len(practised_known),
        "topics_available": len(topics),
        "coverage": coverage,
        "average_mastery": average_mastery,
    }


def _period_accuracy(db: Session, filters: StatsFilters, period: Period) -> tuple[float, int]:
    row = db.execute(
        select(
            func.coalesce(func.sum(Attempt.score), 0.0),
            func.coalesce(func.sum(Attempt.max_score), 0.0),
            func.count(Attempt.id),
        )
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .where(*filters.conditions(period=period))
    ).one()
    return _accuracy(float(row[0] or 0.0), float(row[1] or 0.0)), int(row[2] or 0)


def _trend(
    db: Session, filters: StatsFilters
) -> dict[str, object]:
    """Compare the first and second half of the period."""

    period = filters.period
    midpoint = period.start + (period.end - period.start) / 2
    first = Period(start=period.start, end=midpoint, granularity=period.granularity)
    second = Period(start=midpoint, end=period.end, granularity=period.granularity)
    first_accuracy, first_n = _period_accuracy(db, filters, first)
    second_accuracy, second_n = _period_accuracy(db, filters, second)

    delta = second_accuracy - first_accuracy
    if first_n < MIN_SAMPLE or second_n < MIN_SAMPLE:
        direction = "insufficient_data"
    elif delta >= 0.05:
        direction = "improving"
    elif delta <= -0.05:
        direction = "declining"
    else:
        direction = "stable"

    return {
        "direction": direction,
        "delta": round(delta, 4),
        "first_half_accuracy": first_accuracy,
        "second_half_accuracy": second_accuracy,
        "first_half_attempts": first_n,
        "second_half_attempts": second_n,
    }


def _period_delta(current: float, previous: float | None, sample: int) -> dict[str, object]:
    if previous is None or sample < MIN_SAMPLE:
        return {"absolute": None, "relative": None, "confidence": "low"}
    absolute = round(current - previous, 4)
    relative = round(absolute / previous, 4) if previous else None
    return {"absolute": absolute, "relative": relative, "confidence": "ok"}


def build_by_exercise_type(db: Session, filters: StatsFilters) -> list[dict[str, object]]:
    now = _naive_now()
    dimension = Exercise.exercise_type
    rows = _fetch_rows(
        db,
        [dimension.label("bucket")] + _base_columns() + _recent_columns(now),
        filters.conditions(),
        group_by=dimension,
    )
    global_accuracy = _global_accuracy(db, filters)
    previous = previous_period(filters.period)

    previous_rows = {
        str(row.bucket): row
        for row in _fetch_rows(
            db,
            [
                dimension.label("bucket"),
                func.count(Attempt.id).label("attempts"),
                func.coalesce(func.sum(Attempt.score), 0.0).label("score"),
                func.coalesce(func.sum(Attempt.max_score), 0.0).label("max_score"),
            ],
            filters.conditions(period=previous),
            group_by=dimension,
        )
    }

    results: list[dict[str, object]] = []
    for row in rows:
        bucket = str(row.bucket)
        metrics = _row_to_metrics(row, global_accuracy, now)
        prev_row = previous_rows.get(bucket)
        prev_accuracy = (
            _accuracy(float(prev_row.score or 0.0), float(prev_row.max_score or 0.0))
            if prev_row is not None
            else None
        )
        metrics.update(
            {
                "exercise_type": bucket,
                "previous_accuracy": prev_accuracy,
                "change": _period_delta(
                    float(metrics["accuracy"]), prev_accuracy, int(metrics["attempts"])
                ),
                "trend": _trend(db, StatsFilters(
                    filters.profile_id,
                    filters.period,
                    level=filters.level,
                    exercise_type=bucket,
                    skill=filters.skill,
                    difficulty=filters.difficulty,
                )),
            }
        )
        results.append(metrics)

    results.sort(key=lambda item: float(item["accuracy"]))
    return results


def build_by_skill(db: Session, filters: StatsFilters) -> list[dict[str, object]]:
    now = _naive_now()
    dimension = Exercise.skill
    rows = _fetch_rows(
        db,
        [dimension.label("bucket")] + _base_columns() + _recent_columns(now),
        filters.conditions(),
        group_by=dimension,
    )
    global_accuracy = _global_accuracy(db, filters)
    results = []
    for row in rows:
        metrics = _row_to_metrics(row, global_accuracy, now)
        metrics["skill"] = str(row.bucket)
        results.append(metrics)
    results.sort(key=lambda item: float(item["accuracy"]))
    return results


def _bucket_keys(period: Period) -> list[str]:
    keys: list[str] = []
    cursor = period.start.date()
    end = period.end.date()
    while cursor < end:
        if period.granularity == "month":
            key = f"{cursor.year:04d}-{cursor.month:02d}"
        elif period.granularity == "week":
            key = f"{cursor.year:04d}-W{int(cursor.strftime('%W')):02d}"
        else:
            key = cursor.isoformat()
        if not keys or keys[-1] != key:
            keys.append(key)
        cursor += timedelta(days=1)
    return keys


def build_evolution(
    db: Session, filters: StatsFilters, metrics: tuple[str, ...] = ("accuracy", "attempts")
) -> dict[str, object]:
    bucket = bucket_expression(filters.period.granularity)
    rows = _fetch_rows(
        db,
        [
            bucket.label("bucket"),
            func.count(Attempt.id).label("attempts"),
            func.coalesce(
                func.sum(case((Attempt.is_correct.is_(True), 1), else_=0)), 0
            ).label("correct"),
            func.coalesce(func.sum(Attempt.score), 0.0).label("score"),
            func.coalesce(func.sum(Attempt.max_score), 0.0).label("max_score"),
        ],
        filters.conditions(),
        group_by=bucket,
    )

    by_key = {
        str(row.bucket): {
            "attempts": int(row.attempts or 0),
            "correct": int(row.correct or 0),
            "accuracy": _accuracy(float(row.score or 0.0), float(row.max_score or 0.0)),
        }
        for row in rows
    }

    keys = _bucket_keys(filters.period)
    fill = len(keys) <= MAX_FILLED_BUCKETS
    series: list[dict[str, object]] = []
    for key in keys if fill else sorted(by_key):
        entry = by_key.get(
            key, {"attempts": 0, "correct": 0, "accuracy": 0.0}
        )
        series.append({"bucket": key, **entry})
    if not fill:
        series = [
            {"bucket": key, **by_key[key]} for key in sorted(by_key)
        ]

    # 7-bucket moving average over the accuracy, ignoring empty buckets so a
    # quiet week does not drag the trend towards zero.
    window: list[float] = []
    for point in series:
        if point["attempts"]:
            window.append(float(point["accuracy"]))
            window = window[-7:]
        point["moving_average"] = (
            round(sum(window) / len(window), 4) if window else None
        )

    return {
        "period": filters.period.as_dict(),
        "granularity": filters.period.granularity,
        "metrics": list(metrics),
        "points": series,
        "total_attempts": sum(point["attempts"] for point in series),
    }


def build_by_topic(db: Session, filters: StatsFilters) -> list[dict[str, object]]:
    rows = db.execute(
        select(
            Attempt.topic_ids,
            Attempt.is_correct,
            Attempt.score,
            Attempt.max_score,
            Exercise.difficulty,
        )
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .where(*filters.conditions())
        .limit(MAX_TOPIC_ATTEMPTS)
    ).all()

    topics = {topic.id: topic for topic in db.scalars(select(Topic)).all()}
    aggregates: dict[str, dict[str, float]] = defaultdict(
        lambda: {"attempts": 0.0, "correct": 0.0, "score": 0.0, "max_score": 0.0}
    )
    for topic_ids, is_correct, score, max_score, _difficulty in rows:
        for topic_id in topic_ids or []:
            entry = aggregates[str(topic_id)]
            entry["attempts"] += 1
            entry["correct"] += 1 if is_correct else 0
            entry["score"] += float(score or 0.0)
            entry["max_score"] += float(max_score or 0.0)

    results = []
    for topic_id, entry in aggregates.items():
        topic = topics.get(topic_id)
        results.append(
            {
                "topic_id": topic_id,
                "name": topic.name if topic else topic_id,
                "category": topic.category if topic else "UNKNOWN",
                "difficulty": topic.difficulty if topic else 0,
                "attempts": int(entry["attempts"]),
                "correct": int(entry["correct"]),
                "accuracy": _accuracy(entry["score"], entry["max_score"]),
            }
        )
    results.sort(key=lambda item: (float(item["accuracy"]), -int(item["attempts"])))
    return results


def build_error_stats(db: Session, filters: StatsFilters) -> dict[str, object]:
    rows = db.execute(
        select(
            ErrorRecord.category,
            ErrorRecord.resolved,
            func.count(ErrorRecord.id),
        )
        .join(Attempt, ErrorRecord.attempt_id == Attempt.id)
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .where(*filters.conditions())
        .group_by(ErrorRecord.category, ErrorRecord.resolved)
    ).all()

    by_category: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "open": 0, "resolved": 0}
    )
    for category, resolved, count in rows:
        entry = by_category[str(category)]
        entry["total"] += int(count)
        if resolved:
            entry["resolved"] += int(count)
        else:
            entry["open"] += int(count)

    topic_rows = db.execute(
        select(ErrorRecord.topic_id, func.count(ErrorRecord.id))
        .join(Attempt, ErrorRecord.attempt_id == Attempt.id)
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .where(*filters.conditions(), ErrorRecord.topic_id.is_not(None))
        .group_by(ErrorRecord.topic_id)
        .order_by(func.count(ErrorRecord.id).desc())
        .limit(10)
    ).all()
    topics = {topic.id: topic for topic in db.scalars(select(Topic)).all()}

    total = sum(entry["total"] for entry in by_category.values())
    resolved = sum(entry["resolved"] for entry in by_category.values())
    return {
        "period": filters.period.as_dict(),
        "total": total,
        "open": total - resolved,
        "resolved": resolved,
        "resolution_rate": round(resolved / total, 4) if total else 0.0,
        "by_category": [
            {"category": category, **entry}
            for category, entry in sorted(
                by_category.items(), key=lambda item: item[1]["total"], reverse=True
            )
        ],
        "top_topics": [
            {
                "topic_id": topic_id,
                "name": topics[topic_id].name if topic_id in topics else topic_id,
                "errors": int(count),
            }
            for topic_id, count in topic_rows
        ],
    }


def build_compare(db: Session, filters: StatsFilters) -> dict[str, object]:
    previous = previous_period(filters.period)
    current_overview = build_overview(db, filters)
    previous_filters = StatsFilters(
        filters.profile_id,
        previous,
        level=filters.level,
        exercise_type=filters.exercise_type,
        skill=filters.skill,
        difficulty=filters.difficulty,
    )
    previous_overview = build_overview(db, previous_filters)

    current_types = {item["exercise_type"]: item for item in build_by_exercise_type(db, filters)}
    previous_types = {
        item["exercise_type"]: item for item in build_by_exercise_type(db, previous_filters)
    }
    type_deltas = []
    for exercise_type, current in current_types.items():
        before = previous_types.get(exercise_type)
        before_accuracy = float(before["accuracy"]) if before else None
        type_deltas.append(
            {
                "exercise_type": exercise_type,
                "current_accuracy": current["accuracy"],
                "current_attempts": current["attempts"],
                "previous_accuracy": before_accuracy,
                "previous_attempts": before["attempts"] if before else 0,
                "change": _period_delta(
                    float(current["accuracy"]), before_accuracy, int(current["attempts"])
                ),
            }
        )
    type_deltas.sort(key=lambda item: float(item["current_accuracy"]))

    return {
        "period": filters.period.as_dict(),
        "previous_period": previous.as_dict(),
        "current": {
            "attempts": current_overview["attempts"],
            "accuracy": current_overview["accuracy"],
            "active_days": current_overview["active_days"],
            "errors_open": current_overview["errors_open"],
        },
        "previous": {
            "attempts": previous_overview["attempts"],
            "accuracy": previous_overview["accuracy"],
            "active_days": previous_overview["active_days"],
            "errors_open": previous_overview["errors_open"],
        },
        "accuracy_change": _period_delta(
            float(current_overview["accuracy"]),
            float(previous_overview["accuracy"]) if previous_overview["attempts"] else None,
            int(current_overview["attempts"]),
        ),
        "volume_change": int(current_overview["attempts"]) - int(previous_overview["attempts"]),
        "by_exercise_type": type_deltas,
    }


def build_retention(db: Session, filters: StatsFilters) -> dict[str, object]:
    """Accuracy in the first practice versus in later reviews."""

    first_attempts = 0
    first_correct = 0
    repeat_attempts = 0
    repeat_correct = 0

    rows = db.execute(
        select(Attempt.item_id, Attempt.is_correct)
        .join(Exercise, Attempt.exercise_id == Exercise.id)
        .where(*filters.conditions())
        .order_by(Attempt.created_at)
        .limit(MAX_TOPIC_ATTEMPTS)
    ).all()
    seen: set[str] = set()
    for item_id, is_correct in rows:
        if item_id in seen:
            repeat_attempts += 1
            repeat_correct += 1 if is_correct else 0
        else:
            seen.add(item_id)
            first_attempts += 1
            first_correct += 1 if is_correct else 0

    reviews = db.scalars(
        select(ReviewSchedule).where(ReviewSchedule.user_id == filters.profile_id)
    ).all()
    due = sum(1 for review in reviews if review.due_at and review.due_at <= filters.period.end)
    lapses = sum(review.lapses for review in reviews)

    return {
        "period": filters.period.as_dict(),
        "first_attempts": first_attempts,
        "first_accuracy": round(first_correct / first_attempts, 4) if first_attempts else 0.0,
        "review_attempts": repeat_attempts,
        "review_accuracy": round(repeat_correct / repeat_attempts, 4)
        if repeat_attempts
        else 0.0,
        "reviews_due": due,
        "total_lapses": lapses,
    }


__all__ = [
    "EXPECTED_ACCURACY_BY_DIFFICULTY",
    "MIN_SAMPLE",
    "SUPPORTED_GRANULARITIES",
    "StatsFilters",
    "build_by_exercise_type",
    "build_by_skill",
    "build_by_topic",
    "build_compare",
    "build_error_stats",
    "build_evolution",
    "build_overview",
    "build_retention",
    "parse_period",
]
