"""Bounded, process-local execution aggregates and safe recent traces."""

from collections import Counter, deque
from math import ceil
from threading import Lock
from typing import Any

from haqmera.schemas.common import ErrorCode, ExecutionStatus, StrictModel
from haqmera.schemas.envelope import ExecutionSummary


class ExecutionRecord(ExecutionSummary):
    tokens: dict[str, int]
    est_cost_usd: float | None
    models_used: list[str]
    tools_used: list[str]
    tool_statuses: dict[str, str]
    errors: list[ErrorCode]


class AggregateRow(StrictModel):
    intent: str | None
    agent: str | None
    count: int
    p50_ms: float
    p95_ms: float
    model_calls: int
    tool_calls: int
    statuses: dict[ExecutionStatus, int]
    tokens: dict[str, int]
    est_cost_usd: float | None
    errors: dict[ErrorCode, int]


class Observatory:
    def __init__(self, max_records: int = 2000) -> None:
        self._lock = Lock()
        self._recent: deque[ExecutionRecord] = deque(maxlen=max_records)

    def record(self, record: ExecutionRecord) -> None:
        with self._lock:
            self._recent.append(record)

    def recent(self, limit: int) -> list[ExecutionRecord]:
        with self._lock:
            return list(reversed(self._recent))[:limit]

    def summary(self) -> list[AggregateRow]:
        groups: dict[tuple[str | None, str | None], list[ExecutionRecord]] = {}
        for record in self.recent(2000):
            groups.setdefault((None, None), []).append(record)
            for intent in dict.fromkeys(record.intents):
                groups.setdefault((intent, None), []).append(record)
            for agent in dict.fromkeys(["HaqMeraCore", *record.agents]):
                groups.setdefault((None, agent), []).append(record)
        return [_aggregate(key, rows) for key, rows in groups.items()]


def _aggregate(key: tuple[str | None, str | None], records: list[ExecutionRecord]) -> AggregateRow:
    durations = sorted(row.duration_ms for row in records)
    tokens: Counter[str] = Counter()
    errors: Counter[ErrorCode] = Counter()
    cost: list[float] = []
    for row in records:
        tokens.update(row.tokens)
        errors.update(row.errors)
        if row.est_cost_usd is not None:
            cost.append(row.est_cost_usd)
    payload: dict[str, Any] = {
        "intent": key[0],
        "agent": key[1],
        "count": len(records),
        "p50_ms": durations[ceil(len(durations) * 0.50) - 1],
        "p95_ms": durations[ceil(len(durations) * 0.95) - 1],
        "model_calls": sum(row.model_calls for row in records),
        "tool_calls": sum(row.tool_calls for row in records),
        "statuses": dict(Counter(row.status for row in records)),
        "tokens": dict(tokens),
        "errors": dict(errors),
        "est_cost_usd": sum(cost) if len(cost) == len(records) else None,
    }
    return AggregateRow.model_validate(payload)
