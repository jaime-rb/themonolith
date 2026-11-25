"""Vocabulary review: what to study next and how to grade it.

The interval logic is not reimplemented here. `engines.learning.scheduler` already
decides when a topic is due, and a word is due on the same terms, so the two
features cannot drift into "due tomorrow" meaning different things.

A review is a three-way decision, not a boolean: a learner can know a word,
forget it, or want it back soon without having failed it.
"""

from __future__ import annotations

import random
import threading
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any, Iterable, Iterator

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.engines.exercise.llm import get_provider
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable
from app.engines.learning.scheduler import next_review
from app.models import User, VocabularyEntry, VocabularyState

# How many new words to introduce per session. Small on purpose: a queue of 200
# unfamiliar words is demoralising and does not fit the spaced-repetition model.
NEW_PER_SESSION = 10
MAX_SESSION = 40
MIN_EASE = 1.3
MAX_EASE = 2.8
LEVEL_ORDER = ["A1", "A2", "B1", "B2", "C1", "C2"]
MAX_DEFINITION_CHARS = 400
MAX_EXAMPLE_CHARS = 400
# How many candidates to draw from the database before choosing the session.
# Drawing more than we need is what makes the choice random instead of "the
# first ten rows", which is always the same ten words in alphabetical order.
CANDIDATE_POOL_FACTOR = 8

DEFINITION_SYSTEM = (
    "You write short, precise dictionary entries for learners of British "
    "English. Answer with JSON only."
)

# Words whose meaning is being written right now. Two tabs, or a double click on
# a slow request, would otherwise each pay for the same definition.
_INFLIGHT: set[int] = set()
_INFLIGHT_LOCK = threading.Lock()


@contextmanager
def _definition_lock(entry_id: int) -> Iterator[bool]:
    """Yield True when this caller is the one that should write the meaning."""

    with _INFLIGHT_LOCK:
        owned = entry_id not in _INFLIGHT
        if owned:
            _INFLIGHT.add(entry_id)
    try:
        yield owned
    finally:
        if owned:
            with _INFLIGHT_LOCK:
                _INFLIGHT.discard(entry_id)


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
        "definition_source": entry.definition_source,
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


def parse_levels(
    raw: str | Iterable[str] | None, *, default: str | None = None
) -> list[str]:
    """Validate a selection of levels, keeping the order the caller gave.

    A session may mix levels, because a learner often wants to push one level up
    without abandoning the one below. The selection is taken literally: asking
    for B2 does not drag A1 along, and asking for B1 and C1 skips B2.
    """

    if raw is None:
        candidates = [default] if default else []
    elif isinstance(raw, str):
        candidates = raw.split(",")
    else:
        candidates = [str(part) for part in raw]

    levels: list[str] = []
    for candidate in candidates:
        level = candidate.strip().upper()
        if not level:
            continue
        if level not in LEVEL_ORDER:
            raise VocabularyError(
                f"Unknown level '{candidate.strip()}'. Use {', '.join(LEVEL_ORDER)}.",
                code="unknown_level",
            )
        if level not in levels:
            levels.append(level)

    if not levels:
        raise VocabularyError("Choose at least one level.", code="unknown_level")
    return levels


def _one_card_per_word(
    cards: list[dict[str, Any]], levels: list[str]
) -> list[dict[str, Any]]:
    """Keep a single card per surface form, at the easiest selected level.

    The word lists hold ``at least`` as an A2, a B1 and a B2 sense, and the review
    shows the word with the meaning hidden, so two identical cards in one session
    read as a duplicate rather than as two senses. The easiest sense of the
    selection wins; the harder ones stay in the pool and come up once that card
    has been graded, so nothing is lost.
    """

    target = min(LEVEL_ORDER.index(level) for level in levels)
    chosen: dict[str, dict[str, Any]] = {}
    for card in cards:
        current = chosen.get(card["word_key"])
        if current is None or abs(LEVEL_ORDER.index(card["level"]) - target) < abs(
            LEVEL_ORDER.index(current["level"]) - target
        ):
            chosen[card["word_key"]] = card
    return [card for card in cards if chosen.get(card["word_key"]) is card]


def due_words(
    db: Session, user: User, *, levels: list[str], limit: int = MAX_SESSION
) -> dict[str, Any]:
    """Words due now, plus a few new ones.

    Overdue words come first, oldest first, because that is the schedule; the new
    words that fill the rest of the session are drawn at random, so the same
    words do not appear in the same alphabetical order every time.
    """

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
        cards.extend(
            serialise_entry(entry)
            for entry in _pick_new_words(db, levels, seen_ids, min(remaining, NEW_PER_SESSION))
        )

    cards = _one_card_per_word(cards, levels)

    return {
        "levels": levels,
        "cards": cards,
        "due_count": sum(1 for card in cards if card["status"] == "learning"),
        "new_count": sum(1 for card in cards if card["status"] == "new"),
        "total_available": count_available(db, levels),
    }


def _pick_new_words(
    db: Session,
    levels: list[str],
    seen_ids: set[int],
    wanted: int,
    rng: random.Random | None = None,
) -> list[VocabularyEntry]:
    """Pick new words at random from the selection.

    Two things matter here and they are separate. *Which* words come up is
    random, so a learner does not spend every session at the start of the
    alphabet: the first version ordered by `word_key` and took the first ten,
    which meant the same ten words (all punctuation and digits first) every
    single session. *How many* come from each level is balanced, so selecting B1,
    B2 and C1 shows all three rather than whatever level happens to sort first.
    """

    if wanted <= 0:
        return []

    shuffle = rng.shuffle if rng is not None else random.shuffle
    ordered = sorted(levels, key=LEVEL_ORDER.index)
    pool_size = max(wanted * CANDIDATE_POOL_FACTOR, wanted)

    per_level: dict[str, list[VocabularyEntry]] = {}
    for level in ordered:
        stmt = select(VocabularyEntry).where(
            VocabularyEntry.active.is_(True),
            VocabularyEntry.cefr_level == level,
        )
        if seen_ids:
            stmt = stmt.where(VocabularyEntry.id.notin_(seen_ids))
        # `random()` in the database is what makes the sample differ per session;
        # shuffling afterwards only removes any ordering the engine returns.
        rows = list(
            db.scalars(stmt.order_by(func.random()).limit(pool_size)).all()
        )
        shuffle(rows)
        per_level[level] = rows

    picked: list[VocabularyEntry] = []
    position = 0
    while len(picked) < wanted and any(
        position < len(rows) for rows in per_level.values()
    ):
        for level in ordered:
            rows = per_level[level]
            if position < len(rows) and len(picked) < wanted:
                picked.append(rows[position])
        position += 1

    # Balanced by level, but not in a repeating B1, B2, C1, B1... pattern: the
    # mix is in the words chosen, not in the order they are served.
    shuffle(picked)
    return picked


def count_available(db: Session, levels: list[str]) -> int:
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

    Accuracy counts verdicts, so only the two definite answers move it. An
    earlier version counted `unsure` in the denominator, which meant the app
    promised "no penalty" in the interface while quietly scoring the answer as
    wrong; a learner who admitted partial knowledge could sit at 0% forever.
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

    # Only a definite answer is a verdict. "Not sure" reschedules without being
    # scored either way.
    if outcome != "unsure":
        state.reviews += 1
        if outcome == "known":
            state.correct += 1
    state.last_seen_at = now
    # "Known" after several consecutive successes stops appearing in sessions.
    state.status = "known" if state.reps >= 4 else "learning"

    db.commit()
    return serialise_entry(entry, state) | {"result": outcome}


def dismiss_word(db: Session, user: User, *, entry_id: int) -> dict[str, Any]:
    """Mark a word as known without quizzing it (it was already familiar).

    "I already know it" is the learner telling us they know the word, so it
    counts as a known answer: leaving it out made the accuracy figure ignore
    every word a confident learner dismissed and read as a broken 0%.
    """

    entry = db.get(VocabularyEntry, entry_id)
    if entry is None or not entry.active:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")
    state = _get_state(db, user.id, entry_id)
    state.status = "known"
    state.reps = max(state.reps, 4)
    state.due_at = _now() + timedelta(days=60)
    state.interval_days = 60.0
    state.last_seen_at = _now()
    state.reviews += 1
    state.correct += 1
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


def describe_word(
    db: Session,
    user: User,
    *,
    entry_id: int,
    settings: Settings,
    provider=None,
) -> dict[str, Any]:
    """Write a definition and an example for a word that has none.

    Imported lists frequently carry only the headword, and a card whose meaning
    is empty teaches nothing. The text is written by the configured model,
    stored on the row so the next learner gets it for free, and tagged with
    `definition_source = ai:<provider>/<model>` so it is never mistaken for a
    dictionary entry. A definition that already exists is returned untouched.
    """

    entry = db.get(VocabularyEntry, entry_id)
    if entry is None or not entry.active:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")
    if entry.definition:
        return serialise_entry(entry, _get_state(db, user.id, entry.id))

    llm = provider or get_provider(settings)
    with _definition_lock(entry.id) as owned:
        if not owned:
            # Another tab is writing this one, so wait for the stored answer
            # instead of paying for the same definition twice.
            if _wait_for_definition(db, entry):
                return serialise_entry(entry, _get_state(db, user.id, entry.id))
            raise VocabularyError(
                "The meaning of this word is still being written. Try again in a moment.",
                code="definition_pending",
            )
        _write_definition(db, entry, llm)
    return serialise_entry(entry, _get_state(db, user.id, entry.id))


def _wait_for_definition(
    db: Session, entry: VocabularyEntry, timeout: float = 20.0
) -> bool:
    """Block until another request stores this meaning, or give up."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        # A rollback ends the read transaction; without it this session keeps its
        # original snapshot and never sees the row the other request committed.
        db.rollback()
        fresh = db.get(VocabularyEntry, entry.id)
        if fresh is not None and fresh.definition:
            entry.definition = fresh.definition
            entry.example = fresh.example
            entry.definition_source = fresh.definition_source
            return True
        time.sleep(0.25)
    return False


def _write_definition(db: Session, entry: VocabularyEntry, llm) -> None:
    """Ask the model for this sense and store the answer on the row.

    Raises `VocabularyError` for every way this can fail, because the caller is
    either answering a request and must report it, or prefetching and will
    swallow it.
    """

    complete = getattr(llm, "complete_json", None)
    if complete is None:
        raise VocabularyError(
            "The configured provider cannot write definitions. Set "
            "CAMBRIDGE_LLM_PROVIDER to deepseek, or import a list that includes "
            "definitions.",
            code="provider_unsupported",
        )

    try:
        raw = complete(_definition_prompt(entry), system=DEFINITION_SYSTEM)
    except ExerciseGenerationUnavailable as exc:
        raise VocabularyError(str(exc), code="provider_error") from exc
    if not isinstance(raw, dict):
        raise VocabularyError(
            "The provider did not return a JSON object.", code="provider_error"
        )

    definition = _clean_text(raw.get("definition"), MAX_DEFINITION_CHARS)
    if not definition:
        raise VocabularyError(
            "The provider returned no definition for this word.", code="provider_error"
        )
    example = _clean_text(raw.get("example"), MAX_EXAMPLE_CHARS)

    entry.definition = definition
    if example:
        entry.example = example
    entry.definition_source = (
        f"ai:{getattr(llm, 'name', 'unknown')}/{getattr(llm, 'model', 'unknown')}"
    )
    db.commit()
    db.refresh(entry)


def _definition_prompt(entry: VocabularyEntry) -> str:
    sense = " / ".join(
        part
        for part in (entry.part_of_speech, entry.guideword and f"({entry.guideword})")
        if part
    )
    return (
        f"Headword: {entry.display}\n"
        f"Part of speech: {sense or 'unknown'}\n"
        f"CEFR level: {entry.cefr_level}\n\n"
        "Write a definition a learner at that level can understand: one sentence, "
        "British English, no examples inside the definition, no repetition of the "
        "headword. Then write one natural example sentence that shows the word in "
        "use at that level. Answer as "
        '{"definition": "...", "example": "..."}.'
    )


def _clean_text(value: Any, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    if not text:
        return None
    return text[:limit]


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


def entry_detail(db: Session, user: User, *, entry_id: int) -> dict[str, Any]:
    """One word, its meaning and this profile's schedule.

    A read: no state row is created and no model is called, so a screen that only
    wants to show the card cannot fail or cost anything.
    """

    entry = db.get(VocabularyEntry, entry_id)
    if entry is None or not entry.active:
        raise VocabularyError("Vocabulary entry not found.", code="not_found")
    state = db.scalar(
        select(VocabularyState).where(
            VocabularyState.user_id == user.id, VocabularyState.entry_id == entry_id
        )
    )
    return serialise_entry(entry, state)


def stats(db: Session, user: User, *, levels: list[str] | None = None) -> dict[str, Any]:
    """Progress over a selection of levels, or over everything when none is given."""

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

    due_stmt = (
        select(func.count(VocabularyState.id))
        .join(VocabularyEntry, VocabularyEntry.id == VocabularyState.entry_id)
        .where(
            VocabularyState.user_id == user.id,
            VocabularyState.status == "learning",
            VocabularyState.due_at.is_not(None),
            VocabularyState.due_at <= _now(),
        )
    )
    if levels:
        due_stmt = due_stmt.where(VocabularyEntry.cefr_level.in_(levels))
    due_now = int(db.scalar(due_stmt) or 0)

    reviews_stmt = (
        select(func.coalesce(func.sum(VocabularyState.reviews), 0))
        .join(VocabularyEntry, VocabularyEntry.id == VocabularyState.entry_id)
        .where(VocabularyState.user_id == user.id)
    )
    correct_stmt = (
        select(func.coalesce(func.sum(VocabularyState.correct), 0))
        .join(VocabularyEntry, VocabularyEntry.id == VocabularyState.entry_id)
        .where(VocabularyState.user_id == user.id)
    )
    if levels:
        reviews_stmt = reviews_stmt.where(VocabularyEntry.cefr_level.in_(levels))
        correct_stmt = correct_stmt.where(VocabularyEntry.cefr_level.in_(levels))
    reviews = int(db.scalar(reviews_stmt) or 0)
    correct = int(db.scalar(correct_stmt) or 0)

    seen = counts["learning"] + counts["known"]
    return {
        "levels": levels,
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


def level_counts(db: Session) -> list[dict[str, Any]]:
    """How many words each level holds, in CEFR order.

    Returned for every level in one call so the review screen can add up a
    selection as soon as a chip is clicked, without waiting for another request.
    Levels with nothing imported are included with a zero, because a level that
    silently disappears from the picker looks like a bug.
    """

    rows = db.execute(
        select(VocabularyEntry.cefr_level, func.count(VocabularyEntry.id))
        .where(VocabularyEntry.active.is_(True))
        .group_by(VocabularyEntry.cefr_level)
    ).all()
    counted = {str(level): int(count) for level, count in rows}
    return [
        {"level": level, "count": counted.get(level, 0)} for level in LEVEL_ORDER
    ]
