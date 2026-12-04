"""Standard-tier list prices for uncached input and text output/reasoning."""

import json
from collections.abc import Mapping
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

from haqmera.config import AIProvider, Settings
from haqmera.core.interfaces import CostEstimator

_DEFAULT = Path(__file__).with_name("pricing.json")


@lru_cache(maxsize=8)
def _table(path: Path) -> Mapping[str, list[dict[str, Any]] | None]:
    with path.open(encoding="utf-8") as source:
        return json.load(source)


def _estimate(
    path: Path,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    thinking_tokens: int | None,
    *,
    audio_tokens: int | None = None,
    bundled_developer_api: bool = False,
) -> float | None:
    rates = _table(path).get(model)
    if not rates or input_tokens is None or output_tokens is None:
        return None
    today = datetime.now(UTC).date().isoformat()
    active = [rate for rate in rates if rate.get("effective_on", "") <= today]
    if not active:
        return None
    rate = max(active, key=lambda row: row.get("effective_on", ""))
    input_rate, output_rate = rate["input_usd_per_million"], rate["output_usd_per_million"]
    audio_rate = rate.get("audio_input_usd_per_million")
    if bundled_developer_api and audio_rate is None:
        return None  # This row has only been verified for Vertex.
    if input_rate is None or output_rate is None:
        return None
    input_cost = input_tokens * input_rate
    if audio_tokens is not None:
        if audio_rate is None:
            return None
        input_cost += audio_tokens * (audio_rate - input_rate)
    return (input_cost + (output_tokens + (thinking_tokens or 0)) * output_rate) / 1_000_000


def estimate_cost(
    model: str, input_tokens: int | None, output_tokens: int | None, thinking_tokens: int | None
) -> float | None:
    return _estimate(_DEFAULT, model, input_tokens, output_tokens, thinking_tokens)


def pricing_for(settings: Settings) -> CostEstimator:
    path = Path(settings.pricing_table_path)
    if settings.pricing_table_path == "backend/haqmera/observability/pricing.json":
        if settings.ai_provider == AIProvider.GEMINI_API:
            return lambda model, inputs, outputs, thoughts: _estimate(
                _DEFAULT, model, inputs, outputs, thoughts, bundled_developer_api=True
            )
        if settings.ai_provider != AIProvider.VERTEX or settings.google_cloud_location != "global":
            return lambda *_: None
        return estimate_cost
    # An explicit table belongs to the configured provider/location.
    _table(path)

    def estimate(
        model: str, input_tokens: int | None, output_tokens: int | None, thinking_tokens: int | None
    ) -> float | None:
        return _estimate(path, model, input_tokens, output_tokens, thinking_tokens)

    return estimate


def estimate_audio_cost(
    settings: Settings,
    model: str,
    input_tokens: int | None,
    output_tokens: int | None,
    thinking_tokens: int | None,
    audio_tokens: int,
) -> float | None:
    path = Path(settings.pricing_table_path)
    if settings.pricing_table_path == "backend/haqmera/observability/pricing.json":
        if settings.ai_provider == AIProvider.VERTEX and settings.google_cloud_location != "global":
            return None
        path = _DEFAULT
    return _estimate(
        path, model.rsplit("/", 1)[-1], input_tokens, output_tokens, thinking_tokens, audio_tokens=audio_tokens
    )
