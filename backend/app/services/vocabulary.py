"""Vocabulary review: what to study next and how to grade it.

The interval logic is not reimplemented here. `engines.learning.scheduler` already
decides when a topic is due, and a word is due on the same terms, so the two
features cannot drift into "due tomorrow" meaning different things.

A review is a three-way decision, not a boolean: a learner can know a word,
forget it, or want it back soon without having failed it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any, Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.learning.scheduler import next_review
from app.models import User, VocabularyEntry, VocabularyState

# How many new words to introduce per session. Small on purpose: a queue of 200
# unfamiliar words is demoralising and does not fit the spaced-repetition model.
NEW_PER_SESSION = 10
MAX_SESSION = 40
MIN_EASE = 1.3
MAX_EASE = 2.8


class VocabularyError(Exception):
    """The request cannot be satisfied."""

    def __init__(self, message: str, *, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.code = code


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def serialise_entry(entry: VocabularyEntry, state: VocabularyState | None = None) -> dict[str, Any]:
    due = _aware(state.due_at) if state else None
    return {
        "id": entry.id,
        "word": entry.display,
        "word_key": entry.word_key,
        "part_of_speech": entry.part_of_speech,
        "guideword": entry.guideword,
        "level": entry.cefr_level,
        "topic": entry.topic,
        "definition": entry.definition,
        "example": entry.example,
        "source": entry.source,
        "status": state.status if state else "new",
        "due_at": due.isoformat() if due else None,
        "interval_days": state.interval_days if state else 0.0,
        "reps": state.reps if state else 0,
        "lapses": state.lapses if state else 0,
        "reviews": state.reviews if state else 0,
        "correct": state.correct if state else 0,
    }


def _states_for(db: Session, user_id: int, entry_ids: Iterable[int]) -> dict[int, VocabularyState]:
    ids = list(entry_ids)
    if not ids:
        return {}
    rows = db.scalars(
        select(VocabularyState).where(
            VocabularyState.user_id == user_id, VocabularyState.entry_id.in_(ids)
        )
    ).all()
    return {row.entry_id: row for row in rows}


def levels_for_level(db: Session, level: str) -> list[str]:
    """Words at or below a level, which is what a learner can usefully review."""

    order = ["A1", "A2", "B1", "B2", "C1", "C2"]
    if level not in order:
        raise VocabularyError(f"Unknown level '{level}'", code="unknown_level")
    return order[: order.index(level) + 1]


def due_words(
    db: Session, user: User, *, level: str, limit: int = MAX_SESSION
) -> dict[str, Any]:
    """Words due now, plus a few new ones, in a predictable order.

    Order: overdue first (oldest due date), then brand-new words by level and
    word. Mixing the two is what keeps a session from being either all review or
    all novelty.
    """

    levels = levels_for_level(db, level)
    limit = max(1, min(limit, MAX_SESSION))

    states = db.scalars(
        select(VocabularyState).where(VocabularyState.user_id == user.id)
    ).all()
    seen_ids = {state.entry_id for state in states}
    now = _now()

    due_states = sorted(
        (
            state
            for state in states
            if state.status == "learning"
            and state.due_at is not None
            and _aware(state.due_at) is not None
            and _aware(state.due_at) <= now
        ),
        key=lambda state: _aware(state.due_at) or now,
    )[:limit]

    due_entries = (
        {
            entry.id: entry
            for entry in db.scalars(
                select(VocabularyEntry).where(
                    VocabularyEntry.id.in_([state.entry_id for state in due_states]),
                    VocabularyEntry.active.is_(True),
                )
            ).all()
        }
        if due_states
        else {}
    )

    cards: list[dict[str, Any]] = []
    for state in due_states:
        entry = due_entries.get(state.entry_id)
        if entry is not None and entry.cefr_level in levels:
            cards.append(serialise_entry(entry, state))

    remaining = limit - len(cards)
    if remaining > 0:
        new_query = (
            select(VocabularyEntry)
            .where(
                VocabularyEntry.active.is_(True),
                VocabularyEntry.cefr_level.in_(levels),
            )
            .order_by(VocabularyEntry.cefr_level.desc(), VocabularyEntry.word_key)
            .limit(remaining + NEW_PER_SESSION * 4)
        )
        new_entries = [
            entry
            for entry in db.scalars(new_query).all()
            if entry.id not in seen_ids
        ][: min(remaining, NEW_PER_SESSION)]
        cards.extend(serialise_entry(entry) for entry in new_entries)

    return {
        "level": level,
        "cards": cards,
        "due_count": sum(1 for card in cards if card["status"] == "learning"),
        "new_count": sum(1 for card in cards if card["status"] == "new"),
        "total_available": count_available(db, level, levels),
    }


def count_available(db: Session, level: str, levels: list[str]) -> int:
    return int(
        db.scalar(
            select(func.count(VocabularyEntry.id)).where(
                VocabularyEntry.active.is_(True),
                VocabularyEntry.cefr_level.in_(levels),
            )
        )
        or 0
    )


def _get_state(db: Session, user_id: int, entry_id: int) -> VocabularyState:
    state = db.scalar(
        select(VocabularyState).where(
            VocabularyState.user_id == user_id, VocabularyState.entry_id == entry_id
        )
    )
    if state is None:
        state = VocabularyState(user_id=user_id, entry_id=entry_id, status="new")
        db.add(state)
        db.flush()
    return state


def review_word(
    db: Session,
    user: User,
    *,
    entry_id: int,
    result: str,
) -> dict[str, Any]:
    """Grade one word.

    `known` and `forgot` drive the shared scheduler. `unsure` is deliberately
    not a lapse: it schedules a short interval without punishing the ease, which
    is what a learner means when they say "I sort of remember it".
    """

    entry = db.get(VocabularyEntry, entry_id)
    if entry is None or not entry.active:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")

    outcome = result.strip().lower()
    if outcome not in {"known", "forgot", "unsure"}:
        raise VocabularyError(
            "Use 'known', 'forgot' or 'unsure'.", code="invalid_result"
        )

    state = _get_state(db, user.id, entry_id)
    now = _now()

    if outcome == "unsure":
        state.interval_days = 1.0
        state.due_at = now + timedelta(days=1)
        state.ease = round(max(MIN_EASE, state.ease - 0.05), 2)
        state.reps = max(0, state.reps - 1)
        state.last_result = False
    else:
        update = next_review(
            correct=outcome == "known",
            ease=state.ease,
            reps=state.reps,
            lapses=state.lapses,
            now=now,
        )
        state.due_at = update.due_at
        state.interval_days = update.interval_days
        state.ease = min(MAX_EASE, max(MIN_EASE, update.ease))
        state.reps = update.reps
        state.lapses = update.lapses
        state.last_result = update.last_result

    state.reviews += 1
    if outcome == "known":
        state.correct += 1
    state.last_seen_at = now
    # "Known" after several consecutive successes stops appearing in sessions.
    state.status = "known" if state.reps >= 4 else "learning"

    db.commit()
    return serialise_entry(entry, state) | {"result": outcome}


def dismiss_word(db: Session, user: User, *, entry_id: int) -> dict[str, Any]:
    """Mark a word as known without quizzing it (it was already familiar)."""

    entry = db.get(VocabularyEntry, entry_id)
    if entry is None or not entry.active:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")
    state = _get_state(db, user.id, entry_id)
    state.status = "known"
    state.reps = max(state.reps, 4)
    state.due_at = _now() + timedelta(days=60)
    state.interval_days = 60.0
    state.last_seen_at = _now()
    db.commit()
    return serialise_entry(entry, state)


def reset_word(db: Session, user: User, *, entry_id: int) -> dict[str, Any]:
    state = db.scalar(
        select(VocabularyState).where(
            VocabularyState.user_id == user.id, VocabularyState.entry_id == entry_id
        )
    )
    if state is None:
        raise VocabularyError("This word has no progress to reset.", code="not_found")
    db.delete(state)
    db.commit()
    entry = db.get(VocabularyEntry, entry_id)
    if entry is None:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")
    return serialise_entry(entry)


def list_words(
    db: Session,
    user: User,
    *,
    level: str | None = None,
    status: str | None = None,
    topic: str | None = None,
    query: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    stmt = select(VocabularyEntry).where(VocabularyEntry.active.is_(True))
    if level:
        stmt = stmt.where(VocabularyEntry.cefr_level == level)
    if topic:
        stmt = stmt.where(VocabularyEntry.topic == topic)
    if query:
        stmt = stmt.where(VocabularyEntry.word_key.like(f"%{query.strip().lower()}%"))

    entries = db.scalars(
        stmt.order_by(VocabularyEntry.word_key).limit(limit).offset(offset)
    ).all()
    states = _states_for(db, user.id, [entry.id for entry in entries])
    rows = [serialise_entry(entry, states.get(entry.id)) for entry in entries]

    if status:
        rows = [row for row in rows if row["status"] == status]

    return {
        "words": rows,
        "count": len(rows),
        "total": int(
            db.scalar(
                select(func.count(VocabularyEntry.id)).where(VocabularyEntry.active.is_(True))
            )
            or 0
        ),
    }


def stats(db: Session, user: User, *, level: str | None = None) -> dict[str, Any]:
    levels = levels_for_level(db, level) if level else None

    total_stmt = select(func.count(VocabularyEntry.id)).where(
        VocabularyEntry.active.is_(True)
    )
    if levels:
        total_stmt = total_stmt.where(VocabularyEntry.cefr_level.in_(levels))
    total = int(db.scalar(total_stmt) or 0)

    state_stmt = (
        select(VocabularyState.status, func.count(VocabularyState.id))
        .join(VocabularyEntry, VocabularyEntry.id == VocabularyState.entry_id)
        .where(VocabularyState.user_id == user.id)
        .group_by(VocabularyState.status)
    )
    if levels:
        state_stmt = state_stmt.where(VocabularyEntry.cefr_level.in_(levels))
    counts = {status: 0 for status in ("new", "learning", "known")}
    for status, count in db.execute(state_stmt).all():
        counts[str(status)] = int(count)

    due_now = int(
        db.scalar(
            select(func.count(VocabularyState.id))
            .join(VocabularyEntry, VocabularyEntry.id == VocabularyState.entry_id)
            .where(
                VocabularyState.user_id == user.id,
                VocabularyState.status == "learning",
                VocabularyState.due_at.is_not(None),
                VocabularyState.due_at <= _now(),
            )
        )
        or 0
    )

    reviews = int(
        db.scalar(
            select(func.coalesce(func.sum(VocabularyState.reviews), 0)).where(
                VocabularyState.user_id == user.id
            )
        )
        or 0
    )
    correct = int(
        db.scalar(
            select(func.coalesce(func.sum(VocabularyState.correct), 0)).where(
                VocabularyState.user_id == user.id
            )
        )
        or 0
    )

    seen = counts["learning"] + counts["known"]
    return {
        "level": level,
        "total_words": total,
        "new": max(0, total - seen),
        "learning": counts["learning"],
        "known": counts["known"],
        "due_now": due_now,
        "reviews": reviews,
        "accuracy": round(correct / reviews * 100, 1) if reviews else None,
        "coverage": round(seen / total * 100, 1) if total else 0.0,
    }


def topics(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(
        select(VocabularyEntry.topic, func.count(VocabularyEntry.id))
        .where(VocabularyEntry.active.is_(True), VocabularyEntry.topic.is_not(None))
        .group_by(VocabularyEntry.topic)
        .order_by(func.count(VocabularyEntry.id).desc())
    ).all()
    return [{"topic": topic, "count": int(count)} for topic, count in rows if topic]
