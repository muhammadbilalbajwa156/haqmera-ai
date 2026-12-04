"""Bounded async Gen AI transport with typed errors and provider usage accounting."""

import asyncio
import json
from collections.abc import Callable
from math import ceil
from random import uniform
from time import perf_counter
from typing import TYPE_CHECKING, Any

import httpx
from google.auth import exceptions as auth_errors
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from haqmera.config import AIProvider, Settings
from haqmera.core.interfaces import CostEstimator, ExecutionContext, ModelUsage, StructuredOutput
from haqmera.models.errors import (
    InvalidModelOutput,
    ModelAuthError,
    ModelBillingUnavailable,
    ModelError,
    ModelQuotaExhausted,
    ModelTimeout,
    ModelUnavailable,
)
from haqmera.observability.pricing import estimate_audio_cost
from haqmera.runtime.errors import BudgetExceeded, DeadlineExceeded
from haqmera.schemas.registry import ModelTier

if TYPE_CHECKING:
    from google import genai

_TRANSIENT_CODES = frozenset({408, 500, 502, 503, 504})
_MIN_FALLBACK_SECONDS = 2.0
_REPLY_TIME_SECONDS = 0.25
_AUDIO_TOKENS_PER_SECOND = 32  # https://ai.google.dev/gemini-api/docs/audio#technical-details


def thinking_config(model: str, tier: ModelTier) -> types.ThinkingConfig:
    model_id = model.rsplit("/", 1)[-1].lower()
    if model_id.startswith("gemini-2.5-"):
        if model_id.startswith("gemini-2.5-pro"):
            budget = 128
        else:
            budget = 512 if tier == ModelTier.REASONING else 0
        return types.ThinkingConfig(thinking_budget=budget, include_thoughts=False)
    supports_minimal = model_id.startswith(
        ("gemini-3.5-flash", "gemini-3.6-flash", "gemini-3.1-flash-lite", "gemini-3-flash")
    )
    level = types.ThinkingLevel.LOW
    if tier != ModelTier.REASONING and supports_minimal:
        level = types.ThinkingLevel.MINIMAL
    return types.ThinkingConfig(thinking_level=level, include_thoughts=False)


def classify_api_error(exc: errors.APIError) -> tuple[ModelError, bool]:
    body = exc.details if isinstance(exc.details, dict) else {}
    error = body.get("error", body)
    details = error.get("details", []) if isinstance(error, dict) else []
    entries = [item for item in details if isinstance(item, dict)] if isinstance(details, list) else []
    reasons = {str(item.get("reason", "")).upper() for item in entries}
    kinds = {str(item.get("@type", "")).rsplit(".", 1)[-1] for item in entries}
    message = (exc.message or "").casefold()
    if reasons.intersection({"BILLING_DISABLED", "BILLING_NOT_ENABLED", "BILLING_ACCOUNT_DISABLED"}) or any(
        term in message
        for term in ("billing disabled", "billing is disabled", "billing account is disabled", "enable billing")
    ):
        return ModelBillingUnavailable(), False
    if (
        exc.code in {401, 403}
        or reasons.intersection(
            {"API_KEY_INVALID", "API_KEY_EXPIRED", "ACCESS_TOKEN_EXPIRED", "CREDENTIALS_MISSING", "SERVICE_DISABLED"}
        )
        or "api key not valid" in message
    ):
        return ModelAuthError(), False
    if exc.code == 429 or exc.status == "RESOURCE_EXHAUSTED":
        hard_quota = (
            "QuotaFailure" in kinds
            or any("QUOTA" in reason for reason in reasons)
            or any(term in message for term in ("quota", "billing", "per day", "per minute", "limit: 0"))
        )
        explicit_capacity = bool(reasons & {"CAPACITY_EXHAUSTED", "SERVER_OVERLOADED"}) or any(
            term in message for term in ("temporarily overloaded", "temporarily unavailable due to high demand")
        )
        if explicit_capacity and not hard_quota:
            return ModelUnavailable(), True
        return ModelQuotaExhausted(), False
    if exc.code in {408, 504} or exc.status == "DEADLINE_EXCEEDED":
        return ModelTimeout(), exc.code in _TRANSIENT_CODES
    return ModelUnavailable(), exc.code in _TRANSIENT_CODES


# Some application models are too large for Vertex structured-output limits. A model may register a compact
# provider-facing schema plus a converter; the client requests the compact schema and returns the application
# model, so wrappers and fakes keep using the application model unchanged.
_PROVIDER_SCHEMAS: dict[type[BaseModel], tuple[type[BaseModel], Callable[[Any], BaseModel]]] = {}


def register_provider_schema[M: BaseModel](model: type[M], wire: type[BaseModel], convert: Callable[[Any], M]) -> None:
    _PROVIDER_SCHEMAS[model] = (wire, convert)


# The assistant speaks as a man in the product video, so its own Urdu/Punjabi words must agree.
PERSONA_NOTE = (
    "\nWhen you write Urdu or Punjabi in the assistant's own voice, the assistant is male: use masculine "
    "first-person verb forms (کروں گا، کرتا ہوں، سکتا ہوں، کراں گا، کردا آں، سکدا آں)."
    " Never use feminine first-person forms."
)


class GenAIClient:
    def __init__(self, settings: Settings, cost_estimator: CostEstimator) -> None:
        self.settings = settings
        self._cost = cost_estimator
        self._slots = asyncio.Semaphore(settings.max_concurrent_model_calls)
        self._sdk: genai.Client | None = None

    def model_for(self, tier: ModelTier) -> str:
        return {
            ModelTier.ROUTER: self.settings.router_model,
            ModelTier.LIGHTWEIGHT: self.settings.lightweight_model,
            ModelTier.REASONING: self.settings.reasoning_model,
        }[tier]

    async def aclose(self) -> None:
        if self._sdk is not None:
            await self._sdk.aio.aclose()
            self._sdk.close()
            self._sdk = None

    def _reserve_call(
        self,
        ctx: ExecutionContext,
        model: str,
        contents: str | list[types.Part],
        config: types.GenerateContentConfig,
        audio_duration_ms: int | None,
    ) -> None:
        reserve = getattr(ctx, "reserve_model_call", None)
        if reserve is None or self.settings.ai_provider == AIProvider.DISABLED:
            # Disabled mode cannot construct a transport. An injected offline SDK still counts attempts.
            ctx.charge_model_call()
            return

        # UTF-8 bytes bound text tokens conservatively. Include the structured schema and
        # reserve additional room for request framing.
        request_bytes = (
            len(json.dumps(config.model_dump(mode="json", exclude_none=True), ensure_ascii=False).encode()) + 256
        )
        model_id = model.rsplit("/", 1)[-1]
        audio_tokens = None
        if isinstance(contents, str):
            inputs = request_bytes + len(contents.encode())
        elif audio_duration_ms is not None:
            # The caller validates and measures the audio before dispatch.
            audio_tokens = (ceil(audio_duration_ms / 1000) + 1) * _AUDIO_TOKENS_PER_SECOND
            inputs = request_bytes + audio_tokens + sum(len(part.text.encode()) for part in contents if part.text)
        else:
            if not model_id.startswith("gemini-3"):
                reserve(None)
                return
            inputs = request_bytes
            for part in contents:
                if part.text is not None:
                    inputs += len(part.text.encode())
                elif part.inline_data is not None and part.inline_data.mime_type in {
                    "image/jpeg",
                    "image/png",
                    "image/webp",
                }:
                    # Upper limit for Gemini 3 image resolution, including ultra-high.
                    inputs += 2240
                else:
                    # Compressed PDFs cannot be bounded by their byte length.
                    inputs += 1_048_576
        # Gemini 3's max_output_tokens includes both the response and thought tokens.
        # Add the explicit numeric thinking allowance on models using thinking_budget.
        thinking = config.thinking_config.thinking_budget if config.thinking_config else None
        output = config.max_output_tokens
        reserve(self._estimate(model, inputs, output, thinking, audio_tokens) if output is not None else None)

    def _estimate(self, model, inputs, outputs, thoughts, audio_tokens) -> float | None:
        if audio_tokens is None:
            return self._cost(model, inputs, outputs, thoughts)
        return estimate_audio_cost(self.settings, model, inputs, outputs, thoughts, audio_tokens)

    async def _request(
        self,
        model: str,
        untrusted_input: str | list[types.Part],
        config: types.GenerateContentConfig,
        ctx: ExecutionContext | None,
        max_retries: int | None = None,
        audio_duration_ms: int | None = None,
    ) -> types.GenerateContentResponse:
        from haqmera.models.factory import build_sdk_client

        if self.settings.ai_provider == AIProvider.DISABLED and self._sdk is None:
            raise ModelUnavailable()
        retries = self.settings.model_max_retries if max_retries is None else max_retries
        for attempt in range(retries + 1):
            async with self._slots:
                if ctx is not None:
                    if check := getattr(ctx, "before_model_dispatch", None):
                        await check()
                    self._reserve_call(ctx, model, untrusted_input, config, audio_duration_ms)
                try:
                    if self._sdk is None:
                        self._sdk = build_sdk_client(self.settings)
                    return await self._sdk.aio.models.generate_content(
                        model=model, contents=untrusted_input, config=config
                    )
                except errors.APIError as exc:
                    failure, transient = classify_api_error(exc)
                except (auth_errors.DefaultCredentialsError, auth_errors.RefreshError):
                    raise ModelAuthError() from None
                except (httpx.ConnectError, httpx.ConnectTimeout, auth_errors.TransportError):
                    failure, transient = ModelUnavailable(), True
                except httpx.TimeoutException:
                    # The provider may have processed a timed-out generation.
                    raise ModelTimeout() from None
                except (httpx.HTTPError, OSError, ValueError):
                    raise ModelUnavailable() from None
            if not transient or attempt == retries:
                raise failure from None
            await asyncio.sleep(uniform(0, min(2.0, 0.25 * 2**attempt)))  # noqa: S311
        raise AssertionError("unreachable")

    async def generate_structured[M: BaseModel](
        self,
        *,
        tier: ModelTier,
        system_instruction: str,
        untrusted_input: str | list[types.Part],
        response_model: type[M],
        max_output_tokens: int = 512,
        ctx: ExecutionContext | None = None,
        max_retries: int | None = None,
        audio_duration_ms: int | None = None,
        allow_model_fallbacks: bool = True,
        model: str | None = None,
    ) -> StructuredOutput[M]:
        output, _ = await self.generate_with_version(
            tier=tier,
            system_instruction=system_instruction,
            untrusted_input=untrusted_input,
            response_model=response_model,
            max_output_tokens=max_output_tokens,
            ctx=ctx,
            max_retries=max_retries,
            audio_duration_ms=audio_duration_ms,
            allow_model_fallbacks=allow_model_fallbacks,
            model=model,
        )
        return output

    async def generate_with_version[M: BaseModel](
        self,
        *,
        tier: ModelTier,
        system_instruction: str,
        untrusted_input: str | list[types.Part],
        response_model: type[M],
        max_output_tokens: int,
        ctx: ExecutionContext | None = None,
        max_retries: int | None = None,
        audio_duration_ms: int | None = None,
        allow_model_fallbacks: bool = True,
        model: str | None = None,
    ) -> tuple[StructuredOutput[M], str | None]:
        primary = model or self.model_for(tier)
        fallbacks = self.settings.model_fallbacks if allow_model_fallbacks else []
        chain = list(dict.fromkeys([primary, *fallbacks]))
        wire_model, convert = _PROVIDER_SCHEMAS.get(response_model, (response_model, None))
        failure: ModelError | None = None
        for index, model in enumerate(chain):
            config = types.GenerateContentConfig(
                system_instruction=system_instruction + PERSONA_NOTE,
                response_mime_type="application/json",
                response_json_schema=wire_model.model_json_schema(),
                thinking_config=thinking_config(model, tier),
                max_output_tokens=max_output_tokens,
                candidate_count=1,
            )
            start = perf_counter()
            timeout = self.settings.model_timeout_seconds
            if ctx is not None:
                timeout = min(timeout, ctx.remaining_seconds() - _REPLY_TIME_SECONDS)
            try:
                if timeout <= 0:
                    raise ModelTimeout()
                async with asyncio.timeout(timeout):
                    response = await self._request(model, untrusted_input, config, ctx, max_retries, audio_duration_ms)
                output = self._structured_output(model, response, start, ctx, wire_model, convert, audio_duration_ms)
                return output, response.model_version
            except BudgetExceeded:
                if failure is None:
                    raise
                raise failure from None
            except (TimeoutError, DeadlineExceeded):
                failure = ModelTimeout()
            except (ModelTimeout, ModelUnavailable, ModelQuotaExhausted, InvalidModelOutput) as exc:
                failure = exc
            if index + 1 == len(chain) or (ctx is not None and ctx.remaining_seconds() < _MIN_FALLBACK_SECONDS):
                raise failure from None
        raise AssertionError("unreachable")

    def _structured_output(
        self,
        model: str,
        response: types.GenerateContentResponse,
        start: float,
        ctx: ExecutionContext | None,
        wire_model: type[BaseModel],
        convert: Callable[[Any], BaseModel] | None,
        audio_duration_ms: int | None,
    ) -> StructuredOutput:
        metadata = response.usage_metadata
        input_tokens = metadata.prompt_token_count if metadata else None
        output_tokens = metadata.candidates_token_count if metadata else None
        thinking_tokens = metadata.thoughts_token_count if metadata else None
        audio_tokens = None
        if audio_duration_ms is not None and input_tokens is not None:
            audio_tokens = sum(
                detail.token_count or 0
                for detail in metadata.prompt_tokens_details or []
                if detail.modality == types.Modality.AUDIO
            ) or min(input_tokens, ceil(audio_duration_ms * _AUDIO_TOKENS_PER_SECOND / 1000))
        usage = ModelUsage(
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            thinking_tokens=thinking_tokens,
            latency_ms=(perf_counter() - start) * 1000,
            estimated_cost_usd=self._estimate(model, input_tokens, output_tokens, thinking_tokens, audio_tokens)
            if metadata is not None
            else None,
        )
        if ctx is not None:
            ctx.charge_model_call(usage)
        try:
            raw = wire_model.model_validate_json(response.text or "")
            value = convert(raw) if convert is not None else raw
        except (ValidationError, ValueError, TypeError):
            raise InvalidModelOutput(usage=usage) from None
        return StructuredOutput(value=value, usage=usage)
