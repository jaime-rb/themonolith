"""Signed profile cookie.

The cookie carries the active profile id and a timestamp. It is signed with
HMAC-SHA256 so a learner cannot silently switch to another profile by editing
the value. It is **not** authentication: anyone with the device can select any
profile from the profile screen.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass


@dataclass
class ProfileToken:
    user_id: int
    issued_at: int


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


class ProfileSigner:
    def __init__(self, secret: str) -> None:
        self._secret = secret.encode("utf-8")

    @classmethod
    def from_secret(cls, secret: str | None) -> "ProfileSigner":
        return cls(secret or secrets.token_urlsafe(48))

    def _signature(self, payload: str) -> str:
        digest = hmac.new(self._secret, payload.encode("ascii"), hashlib.sha256).digest()
        return _b64encode(digest)

    def sign(self, user_id: int, *, issued_at: int | None = None) -> str:
        timestamp = int(issued_at if issued_at is not None else time.time())
        payload = f"{user_id}.{timestamp}"
        return f"{payload}.{self._signature(payload)}"

    def sign_message(self, message: str) -> str:
        """Sign an arbitrary ASCII message, e.g. a playback authorisation."""

        return self._signature(message)

    def verify_message(self, message: str, signature: str) -> bool:
        return hmac.compare_digest(signature, self._signature(message))

    def unsign(self, token: str | None, *, max_age_seconds: int) -> ProfileToken | None:
        if not token:
            return None
        parts = token.split(".")
        if len(parts) != 3:
            return None
        user_id_raw, timestamp_raw, signature = parts
        payload = f"{user_id_raw}.{timestamp_raw}"
        if not hmac.compare_digest(signature, self._signature(payload)):
            return None
        try:
            user_id = int(user_id_raw)
            issued_at = int(timestamp_raw)
        except ValueError:
            return None
        if max_age_seconds > 0 and time.time() - issued_at > max_age_seconds:
            return None
        return ProfileToken(user_id=user_id, issued_at=issued_at)
