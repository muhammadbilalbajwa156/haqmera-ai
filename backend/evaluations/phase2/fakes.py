"""Strict, scripted onboarding extraction with no synthetic usage or pricing."""

from collections import deque
from dataclasses import dataclass
from time import perf_counter

from pydantic import BaseModel

from haqmera.core.interfaces import ModelUsage, StructuredOutput
from haqmera.models.errors import ModelError, ModelQuotaExhausted, ModelUnavailable
from haqmera.schemas.registry import ModelTier

MODEL_FAILURES = {"quota": ModelQuotaExhausted, "unavailable": ModelUnavailable}


@dataclass(frozen=True)
class ExtractionCall:
    tier: ModelTier
    system_instruction: str
    untrusted_input: str


class ExtractionFake:
    def __init__(self) -> None:
        self.calls: list[ExtractionCall] = []
        self.replies: deque[dict | ModelError] = deque()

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
        self.calls.append(ExtractionCall(tier, system_instruction, untrusted_input))
        assert self.replies, "unexpected onboarding model call"
        reply = self.replies.popleft()
        if isinstance(reply, ModelError):
            raise reply
        return StructuredOutput(
            value=response_model.model_validate(reply),
            usage=ModelUsage(
                model="mock",
                input_tokens=None,
                output_tokens=None,
                thinking_tokens=None,
                latency_ms=(perf_counter() - start) * 1000,
                estimated_cost_usd=None,
            ),
        )
