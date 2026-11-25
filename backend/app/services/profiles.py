"""Profile lifecycle: create, list, rename, archive, delete, activate.

All learning data hangs off ``users.id``. Deleting a profile removes its data in
cascade; archiving keeps the data but hides the profile from the picker.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.constants import (
    LANGUAGES,
    LEVEL_CODES,
    level_cefr,
    level_key,
    level_language,
    levels_for,
    normalise_level,
)
from app.models import Attempt, ErrorRecord, ReviewSchedule, StudySession, TopicProgress, User

AVATAR_COLORS = (
    "#0f5f5a",
    "#2b5e8a",
    "#8a4b2b",
    "#6b3f8a",
    "#2f7a4c",
    "#a33b52",
    "#8a6b1f",
)

# Appearance choices a profile may store. Kept here rather than in the client so
# an unknown value is rejected at the API instead of producing an unstyled page.
THEMES = ("light", "dark", "system")
ACCENTS = ("teal", "indigo", "plum", "forest", "clay", "slate")

MIN_NAME = 2
MAX_NAME = 40


class ProfileError(Exception):
    """Base class for profile errors."""


class ProfileNotFound(ProfileError):
    pass


class ProfileNameInvalid(ProfileError):
    pass


class LastProfileError(ProfileError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _slugify(name: str) -> str:
    normalized = unicodedata.normalize("NFKD", name)
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_only.lower()).strip("-")
    return slug or "learner"


def _unique_username(db: Session, name: str) -> str:
    base = _slugify(name)
    candidate = base
    counter = 2
    while db.scalar(select(User.id).where(User.username == candidate)) is not None:
        candidate = f"{base}-{counter}"
        counter += 1
    return candidate


def _validate_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not MIN_NAME <= len(cleaned) <= MAX_NAME:
        raise ProfileNameInvalid(
            f"The profile name must be between {MIN_NAME} and {MAX_NAME} characters."
        )
    return cleaned


def _first_profile_id(db: Session) -> int | None:
    return db.scalar(select(func.min(User.id)))


def _exam_belongs_to(db: Session, exam_id: str, language: str) -> bool:
    """Whether an exam id belongs to that language.

    Asked of the database rather than guessed from the id: exam ids are branded
    (`A2_KEY`, `B2_FIRST`, `NORSKPROVE_B1`) and a hardcoded list of them would
    silently rot the day a new exam is imported.
    """

    from app.models import ExamType

    exam = db.get(ExamType, exam_id)
    if exam is None:
        return False
    return level_language(exam.level_code) == language


def _remember_level(user: User, level: str) -> None:
    """Record the band this profile chose in that level's language.

    One ``preferred_level`` cannot hold both languages: choosing B1 in Norwegian
    would overwrite the C1 already chosen in English. The map keeps one band per
    language so switching back restores what the learner had picked. A new dict
    is assigned because SQLAlchemy does not track mutation inside JSON.
    """

    remembered = dict(user.level_by_language or {})
    remembered[level_language(level)] = level
    user.level_by_language = remembered


def remembered_level(user: User, language: str) -> str | None:
    """The band this profile last used in ``language``, or None."""

    value = (user.level_by_language or {}).get(language)
    candidate = normalise_level(str(value)) if value else ""
    if candidate in LEVEL_CODES and level_language(candidate) == language:
        return candidate
    return None


def list_profiles(db: Session, *, include_archived: bool = False) -> list[User]:
    stmt = select(User).order_by(User.created_at)
    if not include_archived:
        stmt = stmt.where(User.archived_at.is_(None))
    return list(db.scalars(stmt).all())


def get_profile(db: Session, user_id: int, *, include_archived: bool = False) -> User:
    user = db.get(User, user_id)
    if user is None or (user.archived_at is not None and not include_archived):
        raise ProfileNotFound("Profile not found")
    return user


def create_profile(
    db: Session,
    *,
    display_name: str,
    avatar_color: str | None = None,
    preferred_level: str | None = None,
    preferred_language: str | None = None,
) -> User:
    name = _validate_name(display_name)
    color = avatar_color if avatar_color in AVATAR_COLORS else AVATAR_COLORS[0]
    # The language comes from the chosen level when the caller did not say.
    # A profile that studies Norwegian must not default to English simply
    # because the language field was omitted.
    level = level_key(preferred_language or "en", "B1")
    if preferred_level:
        level = normalise_level(preferred_level)
    if level not in LEVEL_CODES:
        level = level_key(preferred_language or "en", "B1")
    if level not in LEVEL_CODES:
        level = "B1"

    user = User(
        username=_unique_username(db, name),
        display_name=name,
        avatar_color=color,
        preferred_level=level,
        preferred_language=level_language(level),
        level_by_language={level_language(level): level},
        last_active_at=_now(),
    )
    db.add(user)
    db.commit()
    return user


def rename_profile(
    db: Session,
    user_id: int,
    *,
    display_name: str | None = None,
    avatar_color: str | None = None,
    preferred_level: str | None = None,
    preferred_language: str | None = None,
    theme: str | None = None,
    accent: str | None = None,
    target_exam: str | None = None,
) -> User:
    user = get_profile(db, user_id, include_archived=True)
    if display_name is not None:
        user.display_name = _validate_name(display_name)
    if avatar_color is not None:
        if avatar_color not in AVATAR_COLORS:
            raise ProfileNameInvalid("Unknown avatar colour.")
        user.avatar_color = avatar_color
    if preferred_level is not None:
        level = normalise_level(preferred_level)
        if level not in LEVEL_CODES:
            raise ProfileNameInvalid(f"Unknown level '{preferred_level}'.")
        user.preferred_level = level
        user.preferred_language = level_language(level)
        _remember_level(user, level)
    elif preferred_language is not None:
        if preferred_language not in LEVEL_CODES and preferred_language not in LANGUAGES:
            raise ProfileNameInvalid(f"Unknown language '{preferred_language}'.")
        if preferred_language in LANGUAGES:
            # Changing language restores the band last used in that language.
            # Only when there is none does it fall back to the same CEFR band,
            # and only when that band exists there: Norskprøven stops at C1, so a
            # C2 English learner moving to Norwegian lands on the lowest band
            # rather than on a level the exam does not offer.
            restored = remembered_level(user, preferred_language)
            if restored is None:
                cefr = level_cefr(user.preferred_level) or "A1"
                candidate = level_key(preferred_language, cefr)
                restored = candidate if candidate in LEVEL_CODES else levels_for(preferred_language)[0]
            user.preferred_language = preferred_language
            user.preferred_level = restored
            _remember_level(user, restored)
    # An exam goal belongs to one language: "NORSKPROVE_B1" cannot be the goal of
    # an English profile. Switching language therefore clears a goal that the new
    # language does not offer, rather than leaving the dashboard saying "nivel C1
    # · preparando A1 · Norskprøven".
    if user.target_exam and not _exam_belongs_to(db, user.target_exam, user.preferred_language):
        user.target_exam = None
    if theme is not None:
        if theme not in THEMES:
            raise ProfileNameInvalid(f"Unknown theme '{theme}'.")
        user.theme = theme
    if accent is not None:
        if accent not in ACCENTS:
            raise ProfileNameInvalid(f"Unknown accent '{accent}'.")
        user.accent = accent
    if target_exam is not None:
        if target_exam and not _exam_belongs_to(db, target_exam, user.preferred_language):
            raise ProfileNameInvalid(
                f"Exam '{target_exam}' is not part of "
                f"{user.preferred_language}."
            )
        user.target_exam = target_exam or None
    db.commit()
    return user


def mark_active(db: Session, user: User) -> User:
    user.last_active_at = _now()
    db.commit()
    return user


def archive_profile(db: Session, user_id: int, *, archived: bool = True) -> User:
    user = get_profile(db, user_id, include_archived=True)
    if archived:
        remaining = db.scalar(
            select(func.count(User.id)).where(
                User.archived_at.is_(None), User.id != user_id
            )
        )
        if not remaining:
            raise LastProfileError("The last active profile cannot be archived.")
        user.archived_at = _now()
    else:
        user.archived_at = None
    db.commit()
    return user


def delete_profile(db: Session, user_id: int) -> None:
    user = get_profile(db, user_id, include_archived=True)
    total = db.scalar(select(func.count(User.id))) or 0
    if total <= 1:
        raise LastProfileError("The last profile cannot be deleted. Create another profile first.")

    # Explicit deletes keep the behaviour identical on SQLite, where foreign
    # keys are not always enforced, and make the cascade auditable.
    db.execute(delete(ErrorRecord).where(ErrorRecord.user_id == user_id))
    db.execute(delete(Attempt).where(Attempt.user_id == user_id))
    db.execute(delete(TopicProgress).where(TopicProgress.user_id == user_id))
    db.execute(delete(ReviewSchedule).where(ReviewSchedule.user_id == user_id))
    db.execute(delete(StudySession).where(StudySession.user_id == user_id))
    db.delete(user)
    db.commit()


def fallback_profile_id(db: Session) -> int | None:
    """Used after deleting the active profile: the oldest remaining one."""

    return db.scalar(
        select(User.id).where(User.archived_at.is_(None)).order_by(User.id).limit(1)
    )


def ensure_seed_profile(db: Session) -> User:
    """Create a default profile when none exists (fresh install or migration)."""

    existing = db.scalar(select(User).order_by(User.id).limit(1))
    if existing is not None:
        return existing
    return create_profile(db, display_name="Local learner")
