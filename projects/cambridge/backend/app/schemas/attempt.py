from __future__ import annotations

from pydantic import BaseModel, Field


class AnswerIn(BaseModel):
    item_id: str
    answer: str = ""


class SubmitAttemptRequest(BaseModel):
    exercise_id: str
    session_id: str | None = None
    answers: list[AnswerIn] = Field(..., min_length=1)
