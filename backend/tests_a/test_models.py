"""Model transport settings, bounded retries, token accounting, and opt-in connectivity."""

import asyncio
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import pytest
from fakes import FakeContext, FakeFailure
from google.genai import errors, types

from haqmera.config import Settings
from haqmera.core.interfaces import Principal
from haqmera.models.budget import BudgetedModel
from haqmera.models.diagnostics import DiagnosticResponse, run_diagnostics, run_diagnostics_async
from haqmera.models.errors import (
    InvalidModelOutput,
    ModelAuthError,
    ModelBillingUnavailable,
    ModelQuotaExhausted,
    ModelTimeout,
    ModelUnavailable,
)
from haqmera.models.factory import build_llm_client, build_sdk_client
from haqmera.models.genai_client import GenAIClient, classify_api_error, thinking_config
from haqmera.schemas.common import ErrorCode
from haqmera.schemas.registry import ModelTier


def settings(**updates: Any) -> Settings:
    configured = Settings(ai_provider="vertex", google_cloud_project="unit-test-project")
    return configured.model_copy(update=updates)


def api_error(code: int, message: str, *, reason: str | None = None, detail: str = "ErrorInfo") -> errors.APIError:
    return errors.APIError(
        code,
        {
            "error": {
                "message": message,
                "details": [{"@type": f"type.googleapis.com/google.rpc.{detail}", "reason": reason}],
            }
        },
    )


@pytest.mark.parametrize(
    ("exc", "expected", "retry"),
    [
        (api_error(429, "resource exhausted"), ModelQuotaExhausted, False),
        (api_error(429, "per day quota", detail="QuotaFailure"), ModelQuotaExhausted, False),
        (api_error(429, "temporarily overloaded", reason="CAPACITY_EXHAUSTED"), ModelUnavailable, True),
        (api_error(429, "temporarily overloaded", reason="QUOTA_EXCEEDED"), ModelQuotaExhausted, False),
        (api_error(403, "forbidden", reason="BILLING_DISABLED"), ModelBillingUnavailable, False),
        (api_error(400, "API key not valid", reason="API_KEY_INVALID"), ModelAuthError, False),
        (api_error(401, "expired"), ModelAuthError, False),
        (api_error(503, "backend unavailable"), ModelUnavailable, True),
        (api_error(504, "gateway timeout"), ModelTimeout, True),
        (api_error(404, "bad model"), ModelUnavailable, False),
    ],
)
def test_error_classification(exc, expected, retry):
    sanitized, retryable = classify_api_error(exc)
    assert type(sanitized) is expected
    assert retryable is retry
    assert str(sanitized) == sanitized.error_code.value


def response(text: str, *, with_usage: bool = True) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(parts=[types.Part(text=text)]))],
        model_version="served-model",
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=9,
            candidates_token_count=5,
            thoughts_token_count=2,
        )
        if with_usage
        else None,
    )


async def generate(client: GenAIClient | BudgetedModel) -> Any:
    return await client.generate_structured(
        tier=ModelTier.ROUTER,
        system_instruction="Return the requested response.",
        untrusted_input="Example.",
        response_model=DiagnosticResponse,
        max_output_tokens=32,
    )


def attach(monkeypatch: pytest.MonkeyPatch, call: Callable[..., Any]) -> None:
    monkeypatch.setattr(
        "haqmera.models.factory.build_sdk_client",
        lambda _: SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=call))),
    )


async def test_usage_schema_and_thinking_are_configured(monkeypatch):
    async def call(**kwargs):
        config = kwargs["config"]
        assert config.response_mime_type == "application/json"
        assert config.response_json_schema["properties"]["ok"]
        assert config.max_output_tokens == 32
        # Default router is gemini-3.5-flash-lite (measured best), which uses MINIMAL thinking.
        assert config.thinking_config.thinking_level == types.ThinkingLevel.MINIMAL
        return response('{"ok":true}')

    attach(monkeypatch, call)
    client = GenAIClient(settings(), lambda model, i, o, t: (i + o + t) / 1_000_000)
    ctx = FakeContext(Principal("worker", "dev"))
    result = await generate(BudgetedModel(client, ctx))
    assert result.value.ok
    assert (result.usage.input_tokens, result.usage.output_tokens, result.usage.thinking_tokens) == (9, 5, 2)
    assert result.usage.estimated_cost_usd == 0.000016
    assert ctx.model_calls == 1 and ctx.usage == [result.usage]
    assert thinking_config("gemini-3.5-flash-lite", ModelTier.ROUTER).thinking_level == types.ThinkingLevel.MINIMAL
    assert thinking_config("gemini-2.5-flash", ModelTier.LIGHTWEIGHT).thinking_budget == 0


async def test_absent_usage_remains_unknown_and_invalid_output_is_accounted(monkeypatch):
    replies = iter([response('{"ok":true}', with_usage=False), response('{"unexpected":true}')])

    async def call(**_kwargs):
        return next(replies)

    attach(monkeypatch, call)
    client = GenAIClient(settings(), lambda *_: None)
    ctx = FakeContext(Principal("worker", "dev"))
    result = await generate(BudgetedModel(client, ctx))
    assert result.usage.input_tokens is result.usage.output_tokens is result.usage.thinking_tokens is None
    assert result.usage.estimated_cost_usd is None
    with pytest.raises(InvalidModelOutput):
        await generate(BudgetedModel(client, ctx))
    assert ctx.model_calls == 2 and ctx.usage[1].output_tokens == 5


async def test_retry_is_metered_and_stops_at_request_budget(monkeypatch):
    attempts = 0

    async def call(**_kwargs):
        nonlocal attempts
        attempts += 1
        raise api_error(503, "temporarily unavailable")

    attach(monkeypatch, call)
    monkeypatch.setattr("haqmera.models.genai_client.uniform", lambda *_: 0)
    client = GenAIClient(settings(model_max_retries=3), lambda *_: None)
    ctx = FakeContext(Principal("worker", "dev"), model_limit=2)
    with pytest.raises(FakeFailure) as failure:
        await generate(BudgetedModel(client, ctx))
    assert failure.value.error_code == ErrorCode.BUDGET_EXCEEDED
    assert ctx.model_calls == attempts == 2


async def test_quota_is_not_retried(monkeypatch):
    attempts = 0

    async def call(**_kwargs):
        nonlocal attempts
        attempts += 1
        raise api_error(429, "quota exhausted")

    attach(monkeypatch, call)
    client = GenAIClient(settings(model_max_retries=3), lambda *_: None)
    with pytest.raises(ModelQuotaExhausted):
        await generate(client)
    assert attempts == 1


async def test_concurrency_and_timeout(monkeypatch):
    maximum = active = 0

    async def call(**_kwargs):
        nonlocal maximum, active
        active += 1
        maximum = max(maximum, active)
        try:
            await asyncio.sleep(0.02)
            return response('{"ok":true}')
        finally:
            active -= 1

    attach(monkeypatch, call)
    bounded = GenAIClient(settings(max_concurrent_model_calls=2), lambda *_: None)
    await asyncio.gather(*(generate(bounded) for _ in range(5)))
    assert maximum == 2
    timeout = GenAIClient(settings(model_timeout_seconds=0.001), lambda *_: None)
    with pytest.raises(ModelTimeout):
        await generate(timeout)
    assert active == 0


def test_disabled_diagnostics_and_factory():
    disabled = Settings(ai_provider="disabled")
    assert build_llm_client(disabled, lambda *_: None) is None
    assert run_diagnostics(disabled) == {"provider": "disabled", "status": "disabled", "models": {}}


def test_factory_selects_explicit_backend_and_disables_sdk_retries(monkeypatch):
    monkeypatch.setattr("haqmera.models.factory.genai.Client", lambda **kwargs: kwargs)
    vertex = build_sdk_client(settings())
    assert vertex["vertexai"] is True and vertex["location"] == "global"
    assert "api_key" not in vertex and vertex["http_options"].api_version == "v1"
    fake_key = "fixture"
    developer = Settings(ai_provider="gemini_api", gemini_api_key=fake_key)
    api = build_sdk_client(developer)
    assert api["vertexai"] is False and api["api_key"] == fake_key
    assert "project" not in api and api["http_options"].api_version == "v1beta"
    assert api["http_options"].retry_options.attempts == vertex["http_options"].retry_options.attempts == 1
    with pytest.raises(ModelAuthError):
        build_sdk_client(Settings(ai_provider="gemini_api", gemini_api_key=""))


@pytest.mark.live
async def test_vertex_diagnostics_reports_actual_connectivity():
    configured = Settings()
    report = await run_diagnostics_async(configured)
    assert report["status"] == "ok", report
    assert report["models"]
    for result in report["models"].values():
        assert result["available"]
        assert result["latency_ms"] > 0
        assert result["model_version"]
    print(report)


@pytest.mark.parametrize(
    ("failures", "action", "expected_attempts"), [(2, None, 2), (1, None, 2), (2, "WAGE_HISTORY", 0)]
)
async def test_simple_routing_counts_transport_attempts(monkeypatch, failures, action, expected_attempts):
    from haqmera.core.routing import route
    from haqmera.schemas.common import Intent, Language
    from haqmera.schemas.envelope import AgentMessageRequest

    attempts = 0

    async def call(**_kwargs):
        nonlocal attempts
        attempts += 1
        if attempts <= failures:
            raise api_error(503, "temporarily unavailable")
        return response('{"primary":{"intent":"WAGE_HISTORY","confidence":0.99}}')

    attach(monkeypatch, call)
    monkeypatch.setattr("haqmera.models.genai_client.uniform", lambda *_: 0)
    configured = Settings(_env_file=None, ai_provider="vertex", google_cloud_project="unit-test-project")
    client = GenAIClient(configured, lambda *_: None)
    ctx = FakeContext(Principal("worker", "dev"), model_limit=configured.max_model_calls_per_request)
    text = "Show my pay history"
    decision, error = await route(
        AgentMessageRequest(session_id="s", text=text, action=action),
        text,
        Language.ENGLISH,
        BudgetedModel(client, ctx),
        None,
        history_limit=0,
    )
    assert attempts == ctx.model_calls == expected_attempts
    if action is None and failures == 2:
        assert isinstance(error, ModelUnavailable)
    else:
        assert error is None and decision.primary.intent == Intent.WAGE_HISTORY
