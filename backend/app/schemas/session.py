from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class CreateSessionRequest(BaseModel):
    mode: str = "TOPIC"
    level: str | None = None
    target_exam: str | None = None
    meta: dict[str, Any] = Field(default_factory=dict)


class AdaptiveSessionRequest(BaseModel):
    level: str | None = None
    size: int = Field(default=5, ge=2, le=10)


class SessionOut(BaseModel):
    id: str
    mode: str
    level_code: str | None
    target_exam: str | None
    started_at: str | None
    finished_at: str | None
