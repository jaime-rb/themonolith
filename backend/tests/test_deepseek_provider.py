"""DeepSeek provider contract: configuration, parsing and failure modes.

These tests never touch the network. `httpx.MockTransport` replaces the
transport, so the adapter's request shape, error mapping and JSON tolerance are
all exercised deterministically.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from sqlalchemy import select

from app.config import Settings, get_settings
from app.db import SessionLocal
from app.engines.exercise.generator import ExerciseGenerator, ExerciseValidationError
from app.engines.exercise.llm import get_provider, resolve_model_name
from app.engines.exercise.llm.base import ExerciseGenerationUnavailable, GenerationRequest
from app.engines.exercise.llm.deepseek import DeepSeekProvider, parse_json_object
from app.models import Exercise, Topic


def _payload() -> dict[str, Any]:
    return {
        "title": "Past simple practice",
        "level": "B1",
        "skill": "USE_OF_ENGLISH",
        "exercise_type": "MULTIPLE_CHOICE",
        "part": 1,
        "difficulty": 2,
        "instructions": "Choose the best option for each gap.",
        "context": "A short narrative about last weekend.",
        "topics": ["PAST_SIMPLE"],
        "items": [
            {
                "prompt": "Yesterday I ___ to the market with my sister.",
                "options": ["go", "went", "gone", "going"],
                "answer": "went",
                "explanation": "A finished action in the past needs the past simple form 'went'.",
            }
        ],
    }


def _reply(content: str, *, model: str = "deepseek-chat") -> dict[str, Any]:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion",
        "model": model,
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 400, "completion_tokens": 200, "total_tokens": 600},
    }


def _provider(handler, **kwargs: Any) -> DeepSeekProvider:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return DeepSeekProvider(api_key="sk-test-key", client=client, **kwargs)


REQUEST = GenerationRequest(
    level="B1",
    topic_id="PAST_SIMPLE",
    topic_name="Past Simple",
    exercise_type="MULTIPLE_CHOICE",
    difficulty=2,
)


def test_provider_requires_an_api_key():
    with pytest.raises(ExerciseGenerationUnavailable) as error:
        DeepSeekProvider(api_key=None)

    assert error.value.details["missing"] == "api_key"
    assert "CAMBRIDGE_LLM_API_KEY" in str(error.value)


def test_factory_builds_deepseek_and_ignores_the_stub_model():
    settings = Settings(llm_provider="deepseek", llm_api_key="sk-test")
    provider = get_provider(settings)

    assert isinstance(provider, DeepSeekProvider)
    assert provider.model == "deepseek-chat"
    assert provider.endpoint == "https://api.deepseek.com/chat/completions"


def test_factory_accepts_model_aliases_and_a_custom_base_url():
    reasoner = get_provider(Settings(llm_provider="deepseek-reasoner", llm_api_key="sk-test"))
    assert getattr(reasoner, "model") == "deepseek-reasoner"

    chat = get_provider(Settings(llm_provider="deepseek-chat", llm_api_key="sk-test"))
    assert getattr(chat, "model") == "deepseek-chat"

    proxied = get_provider(
        Settings(
            llm_provider="deepseek",
            llm_api_key="sk-test",
            llm_model="deepseek-reasoner",
            llm_base_url="https://proxy.example.com/v1",
        )
    )
    assert getattr(proxied, "model") == "deepseek-reasoner"
    assert getattr(proxied, "endpoint") == "https://proxy.example.com/v1/chat/completions"


def test_factory_rejects_an_unknown_provider():
    with pytest.raises(ExerciseGenerationUnavailable) as error:
        get_provider(Settings(llm_provider="not-a-provider"))

    assert error.value.details["configured_provider"] == "not-a-provider"


def test_request_sends_the_key_json_mode_and_the_prompt():
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["headers"] = request.headers
        captured["body"] = json.loads(request.read())
        return httpx.Response(200, json=_reply(json.dumps(_payload())))

    _provider(handler).generate_exercise(REQUEST)

    assert captured["headers"]["authorization"] == "Bearer sk-test-key"
    body = captured["body"]
    assert body["model"] == "deepseek-chat"
    assert body["stream"] is False
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"][0]["role"] == "system"
    assert "B1" in body["messages"][1]["content"]
    assert "MULTIPLE_CHOICE" in body["messages"][1]["content"]


def test_reasoning_model_omits_json_mode_and_temperature():
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.read())
        return httpx.Response(200, json=_reply(json.dumps(_payload()), model="deepseek-reasoner"))

    _provider(handler, model="deepseek-reasoner").generate_exercise(REQUEST)

    assert "response_format" not in captured["body"]
    assert "temperature" not in captured["body"]


def test_generate_returns_the_payload_with_traceable_metadata():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_reply(json.dumps(_payload())))

    generated = _provider(handler).generate_exercise(REQUEST)

    assert generated.provider == "deepseek"
    assert generated.model == "deepseek-chat"
    assert generated.payload["items"][0]["answer"] == "went"
    assert generated.meta["usage"]["total_tokens"] == 600
    assert generated.meta["finish_reason"] == "stop"
    assert generated.meta["response_format"] == "json_object"


def test_generate_tolerates_markdown_fences():
    fenced = "```json\n" + json.dumps(_payload()) + "\n```"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_reply(fenced))

    generated = _provider(handler).generate_exercise(REQUEST)

    assert generated.payload["title"] == "Past simple practice"


def test_parse_json_object_extracts_an_object_from_prose():
    text = 'Here is the exercise you asked for:\n{"title": "X", "items": []}\nEnjoy!'

    assert parse_json_object(text)["title"] == "X"
    with pytest.raises(ValueError):
        parse_json_object("no json here")


@pytest.mark.parametrize("status", [401, 403])
def test_unauthorized_responses_mention_the_key(status: int):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": "invalid key"}})

    with pytest.raises(ExerciseGenerationUnavailable) as error:
        _provider(handler).generate_exercise(REQUEST)

    assert error.value.details["reason"] == "unauthorized"
    assert "CAMBRIDGE_LLM_API_KEY" in str(error.value)


def test_rate_limit_is_reported_as_such():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": {"message": "slow down"}})

    with pytest.raises(ExerciseGenerationUnavailable) as error:
        _provider(handler).generate_exercise(REQUEST)

    assert error.value.details["reason"] == "rate_limited"


def test_server_errors_keep_the_status_and_a_body_excerpt():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="upstream unavailable")

    with pytest.raises(ExerciseGenerationUnavailable) as error:
        _provider(handler).generate_exercise(REQUEST)

    assert error.value.details == {
        "provider": "deepseek",
        "reason": "http_error",
        "status": 503,
    }
    assert "upstream unavailable" in str(error.value)


def test_network_failures_are_wrapped():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    with pytest.raises(ExerciseGenerationUnavailable) as error:
        _provider(handler).generate_exercise(REQUEST)

    assert error.value.details["reason"] == "network"


def test_timeouts_are_wrapped():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    with pytest.raises(ExerciseGenerationUnavailable) as error:
        _provider(handler, timeout_seconds=5).generate_exercise(REQUEST)

    assert error.value.details["reason"] == "timeout"
    assert "5 seconds" in str(error.value)


def test_non_json_bodies_are_rejected():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>gateway</html>")

    with pytest.raises(ExerciseGenerationUnavailable) as error:
        _provider(handler).generate_exercise(REQUEST)

    assert error.value.details["reason"] == "invalid_response"


def test_empty_or_prose_content_is_rejected():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_reply("I cannot help with that."))

    with pytest.raises(ExerciseGenerationUnavailable) as error:
        _provider(handler).generate_exercise(REQUEST)

    assert error.value.details["reason"] == "invalid_json"


def test_missing_choices_are_reported():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"model": "deepseek-chat", "choices": []})

    with pytest.raises(ExerciseGenerationUnavailable) as error:
        _provider(handler).generate_exercise(REQUEST)

    assert error.value.details["reason"] == "empty_completion"


def test_rejected_output_is_stored_for_traceability(client):
    """The provider is never trusted: invalid items are persisted as REJECTED."""

    with SessionLocal() as db:
        topic = next(
            (item for item in db.scalars(select(Topic)) if "B1" in (item.levels or [])),
            None,
        )
        assert topic is not None
        payload = _payload()
        payload["topics"] = [topic.id]
        payload["items"][0]["explanation"] = "Too short"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_reply(json.dumps(payload)))

        generator = ExerciseGenerator(db, get_settings(), provider=_provider(handler))
        with pytest.raises(ExerciseValidationError) as error:
            generator.generate(level="B1", exercise_type="MULTIPLE_CHOICE")

        exercise = db.get(Exercise, error.value.exercise_id)
        assert exercise is not None
        assert exercise.status == "REJECTED"
        assert exercise.source == "LLM"
        assert exercise.provider == "deepseek"
        assert exercise.generation_meta["usage"]["total_tokens"] == 600
        assert exercise.generation_meta["request"]["level"] == "B1"


def test_health_reports_provider_and_readiness(client):
    body = client.get("/api/health").json()

    assert body["llm_provider"] == "stub"
    assert body["llm_model"]
    assert body["llm_ready"] is True


@pytest.mark.parametrize(
    ("provider", "configured", "expected"),
    [
        ("stub", "curated-stub-v1", "curated-stub-v1"),
        ("curated", "curated-stub-v1", "curated-stub-v1"),
        ("deepseek", "curated-stub-v1", "deepseek-chat"),
        ("deepseek", "deepseek-reasoner", "deepseek-reasoner"),
        ("deepseek", "deepseek-v4-pro", "deepseek-v4-pro"),
        ("deepseek-chat", "anything", "deepseek-chat"),
        ("deepseek-reasoner", "anything", "deepseek-reasoner"),
        ("deepseek-flash", "anything", "deepseek-flash"),
        ("deepseek-v4-pro", "anything", "deepseek-v4-pro"),
    ],
)
def test_resolved_model_name_matches_the_adapter(provider, configured, expected):
    assert resolve_model_name(provider, configured) == expected


def test_generate_endpoint_reports_a_missing_key_as_503(client, monkeypatch):
    """A misconfigured provider must not surface as a 500."""

    from app.api import routes_exercises

    monkeypatch.setattr(
        routes_exercises,
        "get_settings",
        lambda: Settings(llm_provider="deepseek", llm_api_key=None),
    )

    response = client.post("/api/exercises/generate", json={"level": "B1"})

    assert response.status_code == 503, response.text
    detail = response.json()["detail"]
    assert detail["missing"] == "api_key"
    assert "CAMBRIDGE_LLM_API_KEY" in detail["message"]


def test_generate_endpoint_reports_an_unknown_provider_as_503(client, monkeypatch):
    from app.api import routes_exercises

    monkeypatch.setattr(
        routes_exercises, "get_settings", lambda: Settings(llm_provider="mystery")
    )

    response = client.post("/api/exercises/generate", json={"level": "B1"})

    assert response.status_code == 503, response.text
    assert response.json()["detail"]["configured_provider"] == "mystery"
