"""Bind provider-agnostic calls to the runtime budget, including transport retries."""

import asyncio

from pydantic import BaseModel

from haqmera.core.interfaces import ExecutionContext, LLMClient, StructuredOutput
from haqmera.models.errors import ModelError, ModelTimeout
from haqmera.models.genai_client import GenAIClient
from haqmera.schemas.registry import ModelTier


class BudgetedModel:
    def __init__(self, llm: LLMClient, ctx: ExecutionContext) -> None:
        self._llm = llm
        self._ctx = ctx

    async def generate_structured[M: BaseModel](
        self,
        *,
        tier: ModelTier,
        system_instruction: str,
        untrusted_input: str,
        response_model: type[M],
        max_output_tokens: int = 512,
    ) -> StructuredOutput[M]:
        params = {
            "tier": tier,
            "system_instruction": system_instruction,
            "untrusted_input": untrusted_input,
            "response_model": response_model,
            "max_output_tokens": max_output_tokens,
        }
        if isinstance(self._llm, GenAIClient):
            return await self._llm.generate_structured(**params, ctx=self._ctx)
        self._ctx.charge_model_call()
        try:
            async with asyncio.timeout(self._ctx.remaining_seconds()):
                result = await self._llm.generate_structured(**params)
        except TimeoutError:
            raise ModelTimeout() from None
        except ModelError as exc:
            if exc.usage is not None:
                self._ctx.charge_model_call(exc.usage)
            raise
        self._ctx.charge_model_call(result.usage)
        return result
