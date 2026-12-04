"""Configured fallback models keep structured calls working when the primary model is busy or rate-limited."""

from types import SimpleNamespace

import pytest
from google.genai import errors, types
from pydantic import BaseModel

from haqmera.config import Settings
from haqmera.models.errors import ModelAuthError, ModelQuotaExhausted, ModelUnavailable
from haqmera.models.genai_client import GenAIClient
from haqmera.schemas.registry import ModelTier


class Answer(BaseModel):
    value: str


def _response() -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(parts=[types.Part(text='{"value": "ok"}')]))],
        model_version="served",
        usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=3, candidates_token_count=2),
    )


def _client(failures: dict[str, Exception], fallbacks: list[str]) -> tuple[GenAIClient, list[str]]:
    settings = Settings(ai_provider="vertex", google_cloud_project="unit-test-project").model_copy(
        update={"model_fallbacks": fallbacks, "model_max_retries": 0}
    )
    calls: list[str] = []

    async def generate_content(*, model, contents, config):
        calls.append(model)
        if model in failures:
            raise failures[model]
        return _response()

    client = GenAIClient(settings, lambda *_: 0.0)
    client._sdk = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    return client, calls


async def _call(client: GenAIClient):
    return await client.generate_structured(
        tier=ModelTier.ROUTER, system_instruction="s", untrusted_input="hi", response_model=Answer, max_retries=0
    )


BUSY = errors.APIError(503, {"error": {"message": "This model is currently experiencing high demand."}})
QUOTA = errors.APIError(429, {"error": {"message": "quota exceeded per day"}})


@pytest.mark.parametrize("failure", [BUSY, QUOTA])
async def test_busy_or_rate_limited_primary_falls_back_to_the_next_model(failure):
    client, calls = _client({"gemini-3.5-flash-lite": failure}, ["gemini-3.5-flash", "gemini-3.8-flash"])
    output = await _call(client)
    assert output.value.value == "ok"
    assert output.usage.model == "gemini-3.5-flash"
    assert calls == ["gemini-3.5-flash-lite", "gemini-3.5-flash"]


async def test_without_fallbacks_a_busy_model_fails_after_one_attempt():
    client, calls = _client({"gemini-3.5-flash-lite": BUSY}, [])
    with pytest.raises(ModelUnavailable):
        await _call(client)
    assert calls == ["gemini-3.5-flash-lite"]


async def test_last_failure_is_raised_when_every_model_is_busy():
    client, calls = _client(
        {"gemini-3.5-flash-lite": BUSY, "gemini-3.5-flash": QUOTA}, ["gemini-3.5-flash", "gemini-3.5-flash-lite"]
    )
    with pytest.raises(ModelQuotaExhausted):
        await _call(client)
    assert calls == ["gemini-3.5-flash-lite", "gemini-3.5-flash"]  # the primary is never repeated


async def test_auth_errors_do_not_fall_back():
    denied = errors.APIError(401, {"error": {"message": "expired"}})
    client, calls = _client({"gemini-3.5-flash-lite": denied}, ["gemini-3.5-flash"])
    with pytest.raises(ModelAuthError):
        await _call(client)
    assert calls == ["gemini-3.5-flash-lite"]
