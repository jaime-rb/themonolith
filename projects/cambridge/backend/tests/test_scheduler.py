from datetime import datetime, timezone

from app.engines.learning.scheduler import next_review

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)


def test_correct_reviews_extend_interval():
    first = next_review(correct=True, ease=2.5, reps=0, lapses=0, now=NOW)
    second = next_review(correct=True, ease=first.ease, reps=first.reps, lapses=first.lapses, now=NOW)
    assert first.interval_days == 1.0
    assert second.interval_days > first.interval_days
    assert first.due_at > NOW


def test_error_resets_interval_and_reduces_ease():
    result = next_review(correct=False, ease=2.5, reps=3, lapses=1, now=NOW)
    assert result.reps == 0
    assert result.lapses == 2
    assert result.interval_days == 1.0
    assert result.ease < 2.5
    assert result.last_result is False


def test_ease_is_clamped():
    low = next_review(correct=False, ease=1.3, reps=0, lapses=0, now=NOW)
    high = next_review(correct=True, ease=2.8, reps=0, lapses=0, now=NOW)
    assert low.ease == 1.3
    assert high.ease == 2.8
