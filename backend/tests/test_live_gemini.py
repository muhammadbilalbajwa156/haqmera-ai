"""A small opt-in smoke test through the real router and configured Gemini provider."""

import pytest

from evaluations.data import RoutingCase, load_jsonl
from evaluations.routing import eval_settings, open_runner
from evaluations.run_routing_eval import performance, primary_correct
from haqmera.config import AIProvider

_SMOKE_IDS = {"dev-002", "dev-004", "dev-007", "dev-021", "dev-025"}


@pytest.mark.live
async def test_real_gemini_routes_five_worker_requests() -> None:
    for module in (
        "haqmera.core.orchestrator",
        "haqmera.core.routing",
        "haqmera.runtime.context",
        "haqmera.runtime.state_changes",
        "haqmera.storage.factory",
        "haqmera.models.factory",
        "haqmera.observability.pricing",
    ):
        pytest.importorskip(module, reason=f"live smoke test requires integrated {module}")

    try:
        settings = eval_settings("live")
    except ValueError:
        pytest.fail(
            "Configure AI_PROVIDER and its project or API key before running the live smoke test.", pytrace=False
        )
    assert settings.ai_provider in {AIProvider.VERTEX, AIProvider.GEMINI_API}
    cases = [case for case in load_jsonl("routing_dev.jsonl", RoutingCase) if case.id in _SMOKE_IDS]
    assert len(cases) == 5
    async with open_runner(settings, "live") as route:
        observations = [await route(case) for case in cases]

    print(performance(observations))
    assert all(row.model_calls <= 1 for row in observations)
    assert any(row.usage for row in observations), "Gemini returned no usage data"
    assert {row.case.id: row.primary for row in observations if not primary_correct(row)} == {}
