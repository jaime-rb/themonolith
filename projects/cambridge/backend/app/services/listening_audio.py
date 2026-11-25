"""Listening play metering and playback tokens.

The play limit is the one exam rule a browser cannot enforce by itself: the
client could always call the player again. Two things make it real here:

1. Every play is registered in `listening_plays`, so the server knows how many
   times a profile has started a task.
2. Recording the play returns a short-lived HMAC token. The audio endpoint
   refuses to stream a recorded file without a valid token, so knowing the URL
   is not enough to replay it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.engines.knowledge.audio_files import resolve_audio_file
from app.models import Attempt, Exercise, ListeningPlay, User
from app.services.profile_cookie import ProfileSigner

PLAY_TOKEN_TTL_SECONDS = 300


class ListeningPlaybackError(Exception):
    """The play cannot be granted (limit reached, no audio, bad token)."""

    def __init__(self, message: str, *, code: str = "playback_error") -> None:
        super().__init__(message)
        self.code = code


@dataclass
class PlaybackState:
    audio_available: bool
    audio_mode: str
    play_limit: int
    plays_used: int
    unlimited: bool

    @property
    def plays_left(self) -> int | None:
        return None if self.unlimited else max(0, self.play_limit - self.plays_used)

    def as_dict(self) -> dict[str, object]:
        return {
            "audio_available": self.audio_available,
            "audio_mode": "RECORDED" if self.audio_available else "SYNTHESISED",
            "play_limit": self.play_limit,
            "plays_used": self.plays_used,
            "plays_left": self.plays_left,
            "unlimited": self.unlimited,
        }


def _attempted(db: Session, user_id: int, exercise_id: str) -> bool:
    count = db.scalar(
        select(func.count(Attempt.id)).where(
            Attempt.user_id == user_id, Attempt.exercise_id == exercise_id
        )
    )
    return bool(count)


def play_count(db: Session, user_id: int, exercise_id: str) -> int:
    return (
        db.scalar(
            select(func.count(ListeningPlay.id)).where(
                ListeningPlay.user_id == user_id,
                ListeningPlay.exercise_id == exercise_id,
            )
        )
        or 0
    )


def audio_path_for(exercise: Exercise) -> Path | None:
    return resolve_audio_file(exercise.audio_ref)


def playback_state(db: Session, user: User, exercise: Exercise) -> PlaybackState:
    """Current playback situation for one profile and one task.

    After the learner has submitted an attempt, exam conditions no longer apply:
    the transcript is already visible and replaying the audio is practice.
    """

    available = audio_path_for(exercise) is not None
    return PlaybackState(
        audio_available=available,
        audio_mode="RECORDED" if available else "SYNTHESISED",
        play_limit=int(exercise.play_limit or 0),
        plays_used=play_count(db, user.id, exercise.id),
        unlimited=_attempted(db, user.id, exercise.id),
    )


def _token_message(user_id: int, exercise_id: str, expires_at: int) -> str:
    return f"listen.{user_id}.{exercise_id}.{expires_at}"


def issue_token(signer: ProfileSigner, user_id: int, exercise_id: str) -> tuple[str, int]:
    expires_at = int(time.time()) + PLAY_TOKEN_TTL_SECONDS
    signature = signer.sign_message(_token_message(user_id, exercise_id, expires_at))
    return f"{expires_at}.{signature}", PLAY_TOKEN_TTL_SECONDS


def verify_token(
    signer: ProfileSigner, token: str | None, user_id: int, exercise_id: str
) -> None:
    if not token:
        raise ListeningPlaybackError(
            "Start playback from the task screen to obtain a playback token.",
            code="missing_token",
        )
    raw_expiry, _, signature = token.partition(".")
    try:
        expires_at = int(raw_expiry)
    except ValueError as exc:
        raise ListeningPlaybackError("Invalid playback token.", code="invalid_token") from exc
    if not signature:
        raise ListeningPlaybackError("Invalid playback token.", code="invalid_token")
    message = _token_message(user_id, exercise_id, expires_at)
    if not signer.verify_message(message, signature):
        raise ListeningPlaybackError("Invalid playback token.", code="invalid_token")
    if expires_at < int(time.time()):
        raise ListeningPlaybackError(
            "This playback token expired. Press play again.", code="expired_token"
        )


def start_play(
    db: Session, signer: ProfileSigner, user: User, exercise: Exercise, *, practice: bool = False
) -> dict[str, object]:
    """Register a play and, for recorded audio, return its token.

    `practice=True` means the learner explicitly turned exam conditions off, so
    the play is neither counted nor limited. The UI uses it for the "unlimited
    replays" checkbox, and the response says whether the limit was enforced so
    the client cannot pretend otherwise.
    """

    state = playback_state(db, user, exercise)

    if not practice and not state.unlimited:
        if state.play_limit > 0 and state.plays_used >= state.play_limit:
            raise ListeningPlaybackError(
                f"Play limit reached ({state.play_limit} plays). "
                "Submit your answers to listen again.",
                code="play_limit_reached",
            )
        db.add(ListeningPlay(user_id=user.id, exercise_id=exercise.id))
        db.commit()

    token: str | None = None
    expires_in = 0
    if state.audio_available:
        token, expires_in = issue_token(signer, user.id, exercise.id)

    updated = playback_state(db, user, exercise)
    return {
        **updated.as_dict(),
        "token": token,
        "expires_in": expires_in,
        "enforced": state.audio_available and not practice and not updated.unlimited,
        "practice": practice,
    }


def authorised_audio(
    db: Session,
    signer: ProfileSigner,
    user: User,
    exercise: Exercise,
    token: str | None,
) -> Path:
    """Return the audio file for a valid playback token.

    The signature is the authorisation: it proves the server granted this play
    to this profile for this task, within a short window.
    """

    path = audio_path_for(exercise)
    if path is None:
        raise ListeningPlaybackError(
            "This task has no recorded audio. Use the synthesised playback instead.",
            code="no_audio",
        )
    verify_token(signer, token, user.id, exercise.id)
    return path



def clear_plays(db: Session, user_id: int, exercise_id: str) -> int:
    """Drop the play history for a task, used when a learner restarts it."""

    plays = db.scalars(
        select(ListeningPlay).where(
            ListeningPlay.user_id == user_id, ListeningPlay.exercise_id == exercise_id
        )
    ).all()
    for play in plays:
        db.delete(play)
    db.commit()
    return len(plays)
