"""Synthetic structured model responses for offline eval and integration tests."""

from dataclasses import dataclass
from time import perf_counter

from pydantic import BaseModel

from haqmera.core.interfaces import ModelUsage, StructuredOutput
from haqmera.schemas.envelope import RoutingDecision
from haqmera.schemas.registry import ModelTier


@dataclass(frozen=True, slots=True)
class ModelCall:
    tier: ModelTier
    system_instruction: str
    untrusted_input: str


class FakeLLM:
    """Record every call and respond with the configured decision or failure."""

    def __init__(self, decision: RoutingDecision | None = None) -> None:
        self.decision = decision
        self.error: Exception | None = None
        self.calls: list[ModelCall] = []

    async def generate_structured[M: BaseModel](
        self,
        *,
        tier: ModelTier,
        system_instruction: str,
        untrusted_input: str,
        response_model: type[M],
        max_output_tokens: int = 512,
    ) -> StructuredOutput[M]:
        start = perf_counter()
        self.calls.append(ModelCall(tier, system_instruction, untrusted_input))
        if self.error is not None:
            raise self.error
        if self.decision is None:
            raise AssertionError("unexpected model call without a canned decision")
        payload = self.decision.model_dump(mode="json", include=set(response_model.model_fields))
        value = response_model.model_validate(payload)
        return StructuredOutput(
            value=value,
            usage=ModelUsage(
                model="mock",
                input_tokens=None,
                output_tokens=None,
                thinking_tokens=None,
                latency_ms=(perf_counter() - start) * 1000,
                estimated_cost_usd=None,
            ),
        )
