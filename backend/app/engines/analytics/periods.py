"""Period parsing and date bucketing helpers.

Dates are stored in UTC. Grouping uses UTC boundaries; the client is
responsible for presenting them in the local time zone.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

SUPPORTED_GRANULARITIES = ("day", "week", "month")
DEFAULT_RANGE_DAYS = 30
MAX_RANGE_DAYS = 1095


class PeriodError(ValueError):
    pass


@dataclass(frozen=True)
class Period:
    start: datetime
    end: datetime
    granularity: str

    @property
    def days(self) -> int:
        return max(1, (self.end - self.start).days)

    def as_dict(self) -> dict[str, str]:
        return {
            "from": self.start.date().isoformat(),
            "to": self.end.date().isoformat(),
            "granularity": self.granularity,
        }


def _parse_date(value: str | None, default: date) -> date:
    if not value:
        return default
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise PeriodError(f"Invalid date '{value}'. Use YYYY-MM-DD.") from exc


def _naive_utc(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, tzinfo=timezone.utc).replace(tzinfo=None)


def auto_granularity(days: int) -> str:
    if days <= 45:
        return "day"
    if days <= 400:
        return "week"
    return "month"


def parse_period(
    date_from: str | None,
    date_to: str | None,
    granularity: str | None,
    *,
    today: date | None = None,
) -> Period:
    today = today or datetime.now(timezone.utc).date()
    end_day = _parse_date(date_to, today)
    start_day = _parse_date(date_from, end_day - timedelta(days=DEFAULT_RANGE_DAYS - 1))

    if start_day > end_day:
        raise PeriodError("The start date must be before the end date.")
    days = (end_day - start_day).days + 1
    if days > MAX_RANGE_DAYS:
        raise PeriodError(f"Ranges longer than {MAX_RANGE_DAYS} days are not supported.")

    chosen = (granularity or auto_granularity(days)).lower()
    if chosen not in SUPPORTED_GRANULARITIES:
        raise PeriodError(
            f"Unknown granularity '{chosen}'. Use day, week or month."
        )

    return Period(
        start=_naive_utc(start_day),
        end=_naive_utc(end_day) + timedelta(days=1),
        granularity=chosen,
    )


def previous_period(period: Period) -> Period:
    span = period.end - period.start
    return Period(
        start=period.start - span,
        end=period.start,
        granularity=period.granularity,
    )


def bucket_expression(granularity: str):
    """SQLite expression that maps a timestamp column to a bucket key."""

    from sqlalchemy import func

    from app.models import Attempt

    if granularity == "month":
        return func.strftime("%Y-%m", Attempt.created_at)
    if granularity == "week":
        return func.strftime("%Y-W%W", Attempt.created_at)
    return func.strftime("%Y-%m-%d", Attempt.created_at)
