"""Per-request budget accounting and monotonic deadline enforcement."""

import asyncio
from collections import Counter
from collections.abc import Awaitable, Callable
from decimal import Decimal
from math import isfinite
from time import monotonic

from opentelemetry.trace import Span

from haqmera.config import Settings
from haqmera.core.interfaces import ModelUsage, Principal
from haqmera.observability.tracing import SAFE_MODELS, SAFE_TOOLS, activity_span, get_tracer
from haqmera.runtime.errors import BudgetExceeded, DeadlineExceeded
from haqmera.schemas.envelope import ExecutionBudget


class RequestExecutionContext:
    def __init__(
        self,
        request_id: str,
        principal: Principal,
        settings: Settings | None = None,
        *,
        trace_id: str | None = None,
        budget: ExecutionBudget | None = None,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        self.request_id = request_id
        self.trace_id = trace_id
        self.principal = principal
        if budget is None:
            if settings is None:
                raise TypeError("settings or budget is required")
            budget = ExecutionBudget(
                max_model_calls=settings.max_model_calls_per_request,
                max_tool_calls=settings.max_tool_calls_per_request,
                cost_limit_usd=settings.request_cost_limit_usd,
                timeout_seconds=settings.request_timeout_seconds,
            )
        self.budget = budget.model_copy()
        self._clock = clock
        self._started = clock()
        self._deadline = self._started + self.budget.timeout_seconds
        self._model_span: Span | None = None
        self._model_calls = 0
        self._tool_calls = 0
        self._cost = Decimal(0)
        self._possible_cost = Decimal(0)
        self._current_reservation = Decimal(0)
        self.before_model_dispatch: Callable[[], Awaitable[None]] | None = None
        self._priced_calls = 0
        self._tokens: Counter[str] = Counter()
        self._models: set[str] = set()
        self._tools: set[str] = set()

    def set_time_limit(self, seconds: float) -> None:
        self._deadline = min(self._deadline, self._clock() + seconds)

    def remaining_seconds(self) -> float:
        return max(0.0, self._deadline - self._clock())

    def check_deadline(self) -> None:
        if self.remaining_seconds() <= 0:
            raise DeadlineExceeded()

    @property
    def duration_ms(self) -> float:
        return (self._clock() - self._started) * 1000

    @property
    def accounted_model_cost_usd(self) -> float:
        """Known model costs plus reservations for attempts with no reported price."""
        return float(self._possible_cost)

    def finish_model_span(self, status: str = "unreported") -> None:
        if self._model_span is not None:
            self._model_span.set_attribute("model.status", status)
            self._model_span.end()
            self._model_span = None

    def _checked_cost(self, upper_cost_usd: float | None) -> Decimal:
        self.check_deadline()
        if upper_cost_usd is None or not isfinite(upper_cost_usd) or upper_cost_usd < 0:
            raise BudgetExceeded()
        reserved = Decimal(str(upper_cost_usd))
        if self._possible_cost + reserved > Decimal(str(self.budget.cost_limit_usd)):
            raise BudgetExceeded()
        return reserved

    def reserve_tool_cost(self, upper_cost_usd: float) -> None:
        """Hold the maximum cost of a billed tool so subsequent calls share the request budget."""
        self._possible_cost += self._checked_cost(upper_cost_usd)

    def reserve_model_call(self, upper_cost_usd: float | None) -> None:
        reserved = self._checked_cost(upper_cost_usd)
        self.charge_model_call()
        self._current_reservation = reserved
        self._possible_cost += reserved

    def charge_model_call(self, usage: ModelUsage | None = None) -> None:
        if usage is None:
            self.check_deadline()
            if self._model_calls >= self.budget.max_model_calls or self._possible_cost >= Decimal(
                str(self.budget.cost_limit_usd)
            ):
                raise BudgetExceeded()
            self.finish_model_span()
            self._current_reservation = Decimal(0)
            self._model_calls += 1
            self._model_span = get_tracer().start_span("model")
            return
        if self._model_span is None:
            raise RuntimeError("Model usage requires a reserved call.")
        numbers = {"input": usage.input_tokens, "output": usage.output_tokens, "thinking": usage.thinking_tokens}
        for name, value in numbers.items():
            if type(value) is int and value >= 0:
                self._tokens[name] += value
                self._model_span.set_attribute(f"tokens.{name}", value)
        if usage.model in SAFE_MODELS:
            self._models.add(usage.model)
            self._model_span.set_attribute("model.id", usage.model)
        cost = usage.estimated_cost_usd
        if cost is not None and isfinite(cost) and cost >= 0:
            actual = Decimal(str(cost))
            self._cost += actual
            self._possible_cost += actual - self._current_reservation
            self._priced_calls += 1
            self._model_span.set_attribute("model.estimated_cost_usd", cost)
        self.finish_model_span("reported")
        self.check_deadline()
        if self._possible_cost > Decimal(str(self.budget.cost_limit_usd)):
            raise BudgetExceeded()

    def charge_tool(self, tool_name: str) -> None:
        self.check_deadline()
        if self._tool_calls >= self.budget.max_tool_calls:
            raise BudgetExceeded()
        self._tool_calls += 1
        name = tool_name if tool_name in SAFE_TOOLS else "other"
        self._tools.add(name)
        with activity_span("tool.dispatch", tool=name):
            pass

    def snapshot(self) -> dict:
        complete_cost = self._priced_calls == self._model_calls
        return {
            "model_calls": self._model_calls,
            "tool_calls": self._tool_calls,
            "tokens": dict(self._tokens),
            "est_cost_usd": float(self._cost) if complete_cost else None,
            "models_used": sorted(self._models),
            "tools_used": sorted(self._tools),
        }


async def within_deadline[T](ctx: RequestExecutionContext, operation: Callable[[], Awaitable[T]]) -> T:
    ctx.check_deadline()
    timer = asyncio.timeout(ctx.remaining_seconds())
    try:
        async with timer:
            result = await operation()
        ctx.check_deadline()
        return result
    except TimeoutError:
        if not timer.expired():
            raise
        raise DeadlineExceeded() from None
