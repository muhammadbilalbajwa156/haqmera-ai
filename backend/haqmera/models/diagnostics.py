"""Run with PYTHONPATH=backend uv run python -m haqmera.models.diagnostics."""

import asyncio
import json
from time import perf_counter
from typing import Any, Literal

from pydantic import ValidationError

from haqmera.config import AIProvider, Settings, get_settings
from haqmera.models.errors import ModelError
from haqmera.models.genai_client import GenAIClient
from haqmera.schemas.common import StrictModel
from haqmera.schemas.registry import ModelTier


class DiagnosticResponse(StrictModel):
    ok: Literal[True]


async def run_diagnostics_async(settings: Settings) -> dict[str, Any]:
    if settings.ai_provider == AIProvider.DISABLED:
        return {"provider": settings.ai_provider.value, "status": "disabled", "models": {}}
    client = GenAIClient(settings.model_copy(update={"model_max_retries": 0}), lambda *_: None)
    reports: dict[str, dict[str, Any]] = {}
    try:
        for tier in (ModelTier.ROUTER, ModelTier.LIGHTWEIGHT, ModelTier.REASONING):
            model = client.model_for(tier)
            if model in reports:
                reports[model]["tiers"].append(tier.value)
                continue
            started = perf_counter()
            try:
                _, version = await client.generate_with_version(
                    tier=tier,
                    response_model=DiagnosticResponse,
                    system_instruction="Return a JSON object with the boolean field ok set to true.",
                    untrusted_input="Connection check.",
                    max_output_tokens=128,
                )
                available, status = True, "ok"
            except ModelError as exc:
                available, status, version = False, exc.error_code.value, None
            reports[model] = {
                "available": available,
                "status": status,
                "latency_ms": round((perf_counter() - started) * 1000, 2),
                "model_version": version,
                "tiers": [tier.value],
            }
    finally:
        await client.aclose()
    if settings.live_model is not None:
        reports.setdefault(
            settings.live_model,
            {
                "available": None,
                "status": "live_not_probed",
                "latency_ms": None,
                "model_version": None,
                "tiers": ["live"],
            },
        )
    return {
        "provider": settings.ai_provider.value,
        "status": "ok" if all(report["available"] for report in reports.values()) else "degraded",
        "models": reports,
    }


def run_diagnostics(settings: Settings) -> dict[str, Any]:
    return asyncio.run(run_diagnostics_async(settings))


def main() -> int:
    try:
        report = run_diagnostics(get_settings())
    except ValidationError:
        print(json.dumps({"status": "configuration_error"}))
        return 2
    print(json.dumps(report, indent=2))
    return int(report["status"] == "degraded")


if __name__ == "__main__":
    raise SystemExit(main())
