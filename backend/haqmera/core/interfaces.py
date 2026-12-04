"""Shared runtime interfaces (Protocols). OWNER: parent/integrator.

Agent A implements LLMClient + SpecialistAgent; Agent B implements Repository, auth and the runtime;
Agent C tests against these Protocols with fakes. Do not change signatures without coordination.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol, TypeVar, runtime_checkable

from pydantic import BaseModel

from haqmera.schemas.domain import ProfilePatch, WageEntry, WorkerProfile
from haqmera.schemas.envelope import (
    AgentConfirmRequest,
    AgentMessageRequest,
    AgentMessageResponse,
    AgentResult,
    PendingConfirmation,
    ProposedStateChange,
    TaskEnvelope,
)
from haqmera.schemas.registry import AgentRegistration, ModelTier

M = TypeVar("M", bound=BaseModel)


# ---------- identity ----------


@dataclass(frozen=True, slots=True)
class Principal:
    """Verified caller. Built ONLY by the auth layer from a verified token."""

    user_id: str
    auth_provider: str  # "firebase" | "dev"
    roles: frozenset[str] = frozenset()  # "developer" unlocks observability endpoints


# ---------- model access ----------


@dataclass(slots=True)
class ModelUsage:
    model: str
    input_tokens: int | None  # None when the provider did not report it; never invent
    output_tokens: int | None
    thinking_tokens: int | None
    latency_ms: float
    estimated_cost_usd: float | None  # None when pricing table lacks the model


@dataclass(slots=True)
class StructuredOutput[M: BaseModel]:
    value: M
    usage: ModelUsage


class LLMClient(Protocol):
    """Provider-agnostic structured generation. Raises haqmera.models.errors.* on failure."""

    async def generate_structured(
        self,
        *,
        tier: ModelTier,
        system_instruction: str,
        untrusted_input: str,
        response_model: type[M],
        max_output_tokens: int = 512,
    ) -> StructuredOutput[M]: ...


# ---------- persistence ----------


class Repository(Protocol):
    """All methods are scoped by user_id taken from Principal. No cross-user queries exist."""

    backend_name: str  # "firestore" | "local-dev"  (surfaced in /ready)

    async def get_profile(self, user_id: str) -> WorkerProfile | None: ...
    async def upsert_profile(self, profile: WorkerProfile, *, expected_version: int | None) -> WorkerProfile: ...
    async def patch_profile(self, user_id: str, patch: ProfilePatch) -> WorkerProfile: ...

    async def create_wage_entry(self, entry: WageEntry) -> tuple[WageEntry, bool]:
        """Idempotent on (user_id, idempotency_key). Returns (entry, created). Never writes twice."""
        ...

    async def list_wage_entries(
        self, user_id: str, *, start: date | None = None, end: date | None = None, limit: int = 100
    ) -> list[WageEntry]: ...

    async def save_confirmation(self, pending: PendingConfirmation) -> None: ...
    async def get_confirmation(self, user_id: str, confirmation_id: str) -> PendingConfirmation | None: ...
    async def resolve_confirmation(self, user_id: str, confirmation_id: str) -> bool:
        """Atomically mark resolved. False if already resolved (prevents double execution)."""
        ...

    async def get_session(self, user_id: str, session_id: str) -> dict[str, Any] | None: ...
    async def save_session(self, user_id: str, session_id: str, data: dict[str, Any]) -> None: ...

    async def record_execution(self, user_id: str, record: dict[str, Any]) -> None:
        """Sanitised telemetry only (no message text, no PII)."""
        ...

    # ---- Phase 2: closed set of per-user collections (see storage/collections.py) ----

    async def get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None: ...
    async def put_doc(
        self, user_id: str, collection: str, doc_id: str, data: dict[str, Any], *, create_only: bool = False
    ) -> bool:
        """Write a document. With create_only=True returns False instead of overwriting (idempotent creates)."""
        ...

    async def list_docs(self, user_id: str, collection: str, *, limit: int = 50) -> list[dict[str, Any]]: ...
    async def delete_doc(self, user_id: str, collection: str, doc_id: str) -> None: ...
    async def list_pending_confirmations(self, user_id: str) -> list[PendingConfirmation]: ...
    async def export_user(self, user_id: str) -> dict[str, Any]: ...
    async def delete_user(self, user_id: str) -> list[str]:
        """Delete every document of this user. Returns the collection names that existed."""
        ...


# ---------- specialist agents ----------


@dataclass(slots=True)
class AgentDeps:
    """Capabilities injected into a specialist for one task. Agents get nothing else."""

    repo: Repository
    llm: LLMClient | None
    tool_counter: Any = None  # runtime budget guard; agents call .charge_tool(name)
    extras: dict[str, Any] = field(default_factory=dict)


@runtime_checkable
class SpecialistAgent(Protocol):
    registration: AgentRegistration

    async def run(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult: ...


# ---------- runtime contracts (B implements; A consumes) ----------


class ExecutionContext(Protocol):
    """Per-request budget + deadline guard. Raises haqmera.runtime.errors.BudgetExceeded / DeadlineExceeded."""

    request_id: str
    trace_id: str | None
    principal: Principal

    def charge_model_call(self, usage: ModelUsage | None = None) -> None:
        """Call BEFORE a model call (usage=None) to reserve; call again with usage to record actuals."""
        ...

    def charge_tool(self, tool_name: str) -> None: ...
    def remaining_seconds(self) -> float: ...
    def snapshot(self) -> dict[str, Any]:
        """Sanitised counters: model_calls, tool_calls, tokens, est_cost_usd, models_used, tools_used."""
        ...


class StateChangeApplier(Protocol):
    """The ONLY code path that mutates user state from agent proposals. Deterministic, validated, idempotent."""

    async def apply(self, principal: Principal, change: ProposedStateChange, *, request_id: str) -> AgentResult: ...


class CostEstimator(Protocol):
    def __call__(
        self, model: str, input_tokens: int | None, output_tokens: int | None, thinking_tokens: int | None
    ) -> float | None: ...


# ---------- orchestrator entry point (A implements; B's API layer calls) ----------


class Orchestrator(Protocol):
    async def handle_message(
        self, principal: Principal, request: AgentMessageRequest, ctx: ExecutionContext
    ) -> AgentMessageResponse: ...

    async def handle_confirm(
        self, principal: Principal, request: AgentConfirmRequest, ctx: ExecutionContext
    ) -> AgentMessageResponse: ...

    def capabilities(self) -> list[AgentRegistration]: ...
