"""DeepSeek adapter.

DeepSeek exposes an OpenAI-compatible chat-completions API, so this provider is
deliberately small: one POST, a tolerant JSON reader and precise errors. The
rest of the application never learns that DeepSeek exists beyond the provider
name stored with each exercise.
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx

from app.engines.exercise.llm.base import (
    ExerciseGenerationUnavailable,
    GeneratedExercise,
    GenerationRequest,
)
from app.engines.exercise.llm.prompts import build_prompt

DEFAULT_BASE_URL = "https://api.deepseek.com"
DEFAULT_MODEL = "deepseek-chat"
# deepseek-reasoner ignores temperature and rejects response_format.
REASONING_MODELS: tuple[str, ...] = ("deepseek-reasoner",)
SYSTEM_MESSAGE = (
    "You are an experienced Cambridge English item writer. "
    "Follow the requested JSON shape exactly and reply with JSON only."
)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def _slice_object(text: str) -> str:
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end <= start:
        return ""
    return text[start : end + 1]


def parse_json_object(text: str) -> dict[str, Any]:
    """Read a JSON object from a model reply, tolerating fences and prose."""

    if not text or not text.strip():
        raise ValueError("the model returned an empty message")
    stripped = _FENCE.sub("", text.strip())
    for candidate in (stripped, _slice_object(stripped)):
        if not candidate:
            continue
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("the model reply is not a JSON object")


class DeepSeekProvider:
    """Generate exercises with DeepSeek's chat-completions endpoint."""

    name = "deepseek"

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: float = 60.0,
        temperature: float = 0.7,
        max_tokens: int = 2000,
        client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ExerciseGenerationUnavailable(
                "DeepSeek needs an API key. Set CAMBRIDGE_LLM_API_KEY in .env; "
                "it is read by the backend only and never sent to the browser.",
                details={"provider": self.name, "missing": "api_key"},
            )
        self.api_key = api_key
        self.model = model or DEFAULT_MODEL
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._client = client

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    @property
    def is_reasoning_model(self) -> bool:
        return self.model.startswith(REASONING_MODELS)

    def _body(self, request: GenerationRequest) -> dict[str, Any]:
        return self._chat_body(
            [
                {"role": "system", "content": SYSTEM_MESSAGE},
                {"role": "user", "content": build_prompt(request)},
            ]
        )

    def _chat_body(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int | None = None,
        json_object: bool = True,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens or self.max_tokens,
            "stream": False,
        }
        if not self.is_reasoning_model:
            body["temperature"] = self.temperature
            # Free-text answers (explanations) must not be forced into a JSON
            # object: the model would escape the markdown into a string.
            if json_object:
                body["response_format"] = {"type": "json_object"}
        return body

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }
        try:
            if self._client is not None:
                return self._client.post(self.endpoint, json=body, headers=headers)
            with httpx.Client(timeout=self.timeout_seconds) as client:
                return client.post(self.endpoint, json=body, headers=headers)
        except httpx.TimeoutException as exc:
            raise ExerciseGenerationUnavailable(
                f"DeepSeek did not answer within {self.timeout_seconds:.0f} seconds.",
                details={"provider": self.name, "reason": "timeout"},
            ) from exc
        except httpx.HTTPError as exc:
            raise ExerciseGenerationUnavailable(
                f"Could not reach DeepSeek ({type(exc).__name__}).",
                details={"provider": self.name, "reason": "network"},
            ) from exc

    def _message(self, response: httpx.Response) -> tuple[dict[str, Any], dict[str, Any]]:
        """Validate the HTTP reply and return (message, full payload)."""

        status = response.status_code
        if status in (401, 403):
            raise ExerciseGenerationUnavailable(
                f"DeepSeek rejected the API key (HTTP {status}). "
                "Check CAMBRIDGE_LLM_API_KEY.",
                details={"provider": self.name, "reason": "unauthorized", "status": status},
            )
        if status == 429:
            raise ExerciseGenerationUnavailable(
                "DeepSeek rate limit reached. Try again later.",
                details={"provider": self.name, "reason": "rate_limited", "status": status},
            )
        if status >= 400:
            raise ExerciseGenerationUnavailable(
                f"DeepSeek returned HTTP {status}: {response.text[:300]}",
                details={"provider": self.name, "reason": "http_error", "status": status},
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise ExerciseGenerationUnavailable(
                "DeepSeek returned a body that is not JSON.",
                details={"provider": self.name, "reason": "invalid_response", "status": status},
            ) from exc

        if not isinstance(payload, dict):
            raise ExerciseGenerationUnavailable(
                "DeepSeek returned an unexpected response shape.",
                details={"provider": self.name, "reason": "invalid_response", "status": status},
            )

        choices = payload.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            raise ExerciseGenerationUnavailable(
                "DeepSeek returned no choices.",
                details={"provider": self.name, "reason": "empty_completion", "status": status},
            )
        message = choices[0].get("message") or {}
        if not isinstance(message, dict):
            raise ExerciseGenerationUnavailable(
                "DeepSeek returned a message with an unexpected shape.",
                details={"provider": self.name, "reason": "empty_completion", "status": status},
            )
        return message, payload

    def generate_exercise(self, request: GenerationRequest) -> GeneratedExercise:
        message, payload = self._message(self._post(self._body(request)))
        exercise = self._read_json(message, payload)
        return GeneratedExercise(
            payload=exercise,
            provider=self.name,
            model=str(payload.get("model") or self.model),
            meta=self._meta(message, payload),
        )

    def complete_json(self, prompt: str, *, system: str | None = None) -> dict[str, Any]:
        """Ask the model for a JSON object with a custom prompt.

        Used by features that are not exercise generation (for example writing
        listening items from a transcript the learner already owns).
        """

        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        message, payload = self._message(
            self._post(self._chat_body(messages, max_tokens=self.max_tokens))
        )
        return self._read_json(message, payload)

    def complete_text(self, prompt: str, *, system: str | None = None) -> str:
        """Ask the model for free-form text, such as a grammar explanation.

        The exercise path always wants JSON; an explanation is markdown, so this
        turns the JSON response format off rather than wrapping prose in a JSON
        string.
        """

        messages: list[dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        message, payload = self._message(
            self._post(self._chat_body(messages, json_object=False))
        )
        text = str(message.get("content") or "").strip()
        if not text:
            raise ExerciseGenerationUnavailable(
                "DeepSeek returned an empty answer.",
                details={
                    "provider": self.name,
                    "reason": "empty_completion",
                    "finish_reason": (payload.get("choices") or [{}])[0].get(
                        "finish_reason"
                    ),
                },
            )
        return text

    def _read_json(
        self, message: dict[str, Any], payload: dict[str, Any]
    ) -> dict[str, Any]:
        content = message.get("content") or ""
        try:
            return parse_json_object(str(content))
        except ValueError as exc:
            raise ExerciseGenerationUnavailable(
                f"DeepSeek did not return usable JSON: {exc}.",
                details={
                    "provider": self.name,
                    "reason": "invalid_json",
                    "finish_reason": (payload.get("choices") or [{}])[0].get("finish_reason"),
                },
            ) from exc

    def _meta(
        self, message: dict[str, Any], payload: dict[str, Any]
    ) -> dict[str, Any]:
        meta: dict[str, Any] = {
            "provider_endpoint": self.endpoint,
            "requested_model": self.model,
            "response_model": str(payload.get("model") or self.model),
            "finish_reason": (payload.get("choices") or [{}])[0].get("finish_reason"),
            "usage": payload.get("usage") or {},
            "response_format": "text" if self.is_reasoning_model else "json_object",
        }
        reasoning = message.get("reasoning_content")
        if reasoning:
            meta["reasoning_characters"] = len(str(reasoning))
        return meta
