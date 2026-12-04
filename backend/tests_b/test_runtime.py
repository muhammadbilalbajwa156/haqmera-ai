"""Budget accounting, approval provenance, memory scoping and pricing."""

from datetime import UTC, date, datetime, timedelta

import pytest

from haqmera.core.interfaces import ModelUsage, Principal
from haqmera.memory.retrieval import retrieve_context
from haqmera.memory.sessions import conversation, write_turn
from haqmera.observability.pricing import estimate_cost
from haqmera.runtime.approval import approved_confirmation
from haqmera.runtime.context import RequestExecutionContext
from haqmera.runtime.errors import BudgetExceeded, DeadlineExceeded, RateLimited
from haqmera.runtime.rate_limit import TokenBucketLimiter
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.runtime.writes import set_consents
from haqmera.schemas.common import ErrorCode, Intent
from haqmera.schemas.envelope import ExecutionBudget, PendingConfirmation, ProposedStateChange, StateChangeKind
from haqmera.security.consent import Consent
from haqmera.storage.local import LocalDevRepository


def test_budget_counts_actual_usage_once_and_stops_next_call() -> None:
    budget = ExecutionBudget(max_model_calls=3, max_tool_calls=1, cost_limit_usd=0.01, timeout_seconds=1)
    now = 10.0
    ctx = RequestExecutionContext("test", Principal("worker", "dev"), budget=budget, clock=lambda: now)
    ctx.charge_tool("user-controlled free text")
    with pytest.raises(BudgetExceeded):
        ctx.charge_tool("get_profile")
    ctx.charge_model_call()
    with pytest.raises(BudgetExceeded):
        ctx.charge_model_call(ModelUsage("gemini-3.5-flash", 100, 10, 5, 10, 0.02))
    snapshot = ctx.snapshot()
    assert snapshot["model_calls"] == 1
    assert snapshot["tool_calls"] == 1
    assert snapshot["tokens"] == {"input": 100, "output": 10, "thinking": 5}
    assert snapshot["est_cost_usd"] == 0.02 and snapshot["tools_used"] == ["other"]
    with pytest.raises(BudgetExceeded):
        ctx.charge_model_call()
    now = 11.0
    assert ctx.remaining_seconds() == 0
    with pytest.raises(DeadlineExceeded):
        ctx.charge_model_call()


def test_zero_model_and_incomplete_pricing() -> None:
    budget = ExecutionBudget(max_model_calls=1, max_tool_calls=0, cost_limit_usd=0, timeout_seconds=1)
    ctx = RequestExecutionContext("test", Principal("worker", "dev"), budget=budget)
    with pytest.raises(BudgetExceeded):
        ctx.charge_model_call()
    budget.cost_limit_usd = 1
    ctx = RequestExecutionContext("test", Principal("worker", "dev"), budget=budget)
    ctx.charge_model_call()
    ctx.charge_model_call(ModelUsage("unknown", 10, None, None, 1, None))
    assert ctx.snapshot()["est_cost_usd"] is None
    assert ctx.snapshot()["models_used"] == []


def test_rate_refills_by_elapsed_time() -> None:
    now = 10.0
    limiter = TokenBucketLimiter(2, clock=lambda: now)
    limiter.check("worker-a")
    limiter.check("worker-a")
    with pytest.raises(RateLimited):
        limiter.check("worker-a")
    limiter.check("worker-b")
    now += 30
    limiter.check("worker-a")
    with pytest.raises(RateLimited):
        limiter.check("worker-a")


def test_vertex_rates_include_reasoning() -> None:
    assert estimate_cost("gemini-3.5-flash-lite", 1_000_000, 1_000_000, 1_000_000) == pytest.approx(5.30)
    assert estimate_cost("unconfigured", 10, 10, None) is None
    assert estimate_cost("gemini-3.5-flash-lite", 10, None, None) is None


async def test_applier_binds_sensitive_write_to_this_approval(
    repo: LocalDevRepository,
) -> None:
    worker = Principal("worker-a", "dev")
    applier = DefaultStateChangeApplier(repo)
    wage = ProposedStateChange(
        change_id="change",
        kind=StateChangeKind.WAGE_RECORD_CREATE,
        payload={"work_date": "2026-01-01", "amount_received_pkr": "800.50"},
        requires_confirmation=False,
        summary_for_user="Confirm",
    )
    await set_consents(repo, worker.user_id, {Consent.WAGE_RECORDS: True})
    denied = await applier.apply(worker, wage, request_id="request")
    assert denied.error_code == ErrorCode.FORBIDDEN and denied.receipts[0].status == "denied"
    pending = PendingConfirmation(
        user_id=worker.user_id,
        request_id="proposal",
        session_id="session",
        confirmation_id="pending",
        change=wage,
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    await repo.save_confirmation(pending)
    with approved_confirmation(pending, "request"):
        refused = await applier.apply(worker, wage, request_id="request")
        assert refused.error_code == ErrorCode.FORBIDDEN
        assert await repo.resolve_confirmation(worker.user_id, pending.confirmation_id)
        different = wage.model_copy(update={"payload": {**wage.payload, "amount_received_pkr": "900"}})
        assert (await applier.apply(worker, different, request_id="request")).error_code == ErrorCode.FORBIDDEN
        assert (
            await applier.apply(Principal("worker-b", "dev"), wage, request_id="request")
        ).error_code == ErrorCode.FORBIDDEN
        saved = await applier.apply(worker, wage, request_id="request")
        assert saved.error_code is None and saved.receipts[0].tool == "create_wage_entry"
        assert (await applier.apply(worker, wage, request_id="request")).error_code == ErrorCode.FORBIDDEN
    entries = await repo.list_wage_entries(worker.user_id)
    assert len(entries) == 1 and entries[0].work_date == date(2026, 1, 1)


async def test_bounded_memory_and_context_categories(repo: LocalDevRepository) -> None:
    await repo.save_session("worker-a", "session", {})
    await write_turn(
        repo,
        "worker-a",
        "session",
        user_text="before consent",
        answer="private answer",
        intents=[Intent.DAILY_WAGE_RECORD],
        pending_id=None,
        max_messages=2,
    )
    assert (await repo.get_session("worker-a", "session") or {}).get("history_messages") is None
    await set_consents(repo, "worker-a", {Consent.CONVERSATION_HISTORY: True})
    for text in ("first private turn", "second private turn"):
        await write_turn(
            repo,
            "worker-a",
            "session",
            user_text=text,
            answer="confirmed",
            intents=[Intent.DAILY_WAGE_RECORD],
            pending_id=None,
            max_messages=2,
        )
    data = await repo.get_session("worker-a", "session")
    assert data is not None
    condensed = conversation("session", data, include_history=True)
    assert [entry.text for entry in condensed.messages] == ["second private turn", "confirmed"]
    assert "1 from worker, 1 from assistant" in condensed.summary
    assert "first private turn" not in str(data)
    supporting = await retrieve_context(repo, "worker-a", "session", Intent.DAILY_WAGE_RECORD)
    assert [item["text"] for item in supporting["recent_messages"]] == ["second private turn", "confirmed"]
    assert set(await retrieve_context(repo, "worker-a", "session", Intent.GENERAL_HELP)) == {"language"}
    assert await retrieve_context(repo, "different-worker", "session", Intent.DAILY_WAGE_RECORD) == {}
