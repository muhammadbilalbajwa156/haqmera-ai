"""Replay labelled HaqDiary turns through HaqMeraCore, with mocked routing or real Gemini."""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from tempfile import gettempdir
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from pydantic import Field

from evaluations.fakes import FakeLLM
from haqmera.automation.proposals import DiaryProposal
from haqmera.config import AIProvider, Settings
from haqmera.core.interfaces import LLMClient, Principal
from haqmera.core.orchestrator import build_core
from haqmera.models.factory import build_llm_client
from haqmera.observability.pricing import estimate_cost
from haqmera.runtime.context import RequestExecutionContext
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.common import ExecutionStatus, InputSource, Intent, Language, Script, StrictModel, pakistan_today
from haqmera.schemas.domain import WorkerProfile
from haqmera.schemas.envelope import AgentMessageRequest, IntentCandidate, RoutingDecision, StateChangeKind
from haqmera.storage.local import LocalDevRepository

_DATASET = Path(__file__).resolve().parents[1] / "datasets" / "diary_nl_scenarios.jsonl"


class Scenario(StrictModel):
    id: str
    text: str
    locale: str
    mock_intent: Intent
    mock_slots: dict[str, str]
    expected_intent: Intent
    status: ExecutionStatus
    jobs: list[str] = Field(default_factory=lambda: ["Workshop"])
    records: list[dict[str, str]] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    retry: bool = False
    reminder: dict[str, str] = Field(default_factory=dict)
    report_kind: str | None = None
    note: str | None = None


class _SyntheticAlerts:
    async def list_alerts(self, user_id, *, statuses):
        return []


def scenarios() -> list[Scenario]:
    return [Scenario.model_validate_json(line) for line in _DATASET.read_text(encoding="utf-8").splitlines() if line]


def _expected_values(expected: dict[str, str], today: date) -> dict[str, str]:
    for key, value in expected.items():
        if value == "today":
            expected = expected | {key: today.isoformat()}
        elif value == "yesterday":
            expected = expected | {key: (today - timedelta(days=1)).isoformat()}
    return expected


def _matches_record(observed: dict, expected: dict) -> bool:
    numeric = {"amount_pkr", "hours_worked", "overtime_hours"}
    return all(
        observed.get(key) is not None and Decimal(observed[key]) == Decimal(value)
        if key in numeric
        else observed.get(key) == value
        for key, value in expected.items()
    )


async def evaluate(case: Scenario, settings: Settings, live: LLMClient | None) -> dict:
    user = Principal("synthetic-worker", "dev")
    repo = LocalDevRepository()
    lang = Language(case.locale[:2])
    script = Script.ROMAN if case.locale == "ur-roman" else Script.NATIVE
    await repo.upsert_profile(
        WorkerProfile(
            user_id=user.user_id,
            preferred_language=lang,
            preferred_script=script,
            language_confirmed=True,
            consents={"store_wage_records": True},
        ),
        expected_version=None,
    )
    for index, employer in enumerate(case.jobs, 1):
        job = EmploymentProfile(
            user_id=user.user_id, employment_id=f"job-test-{index:02d}", employer_name=employer, is_primary=index == 1
        )
        await repo.put_doc(user.user_id, "employment", job.employment_id, job.model_dump(mode="json"))

    model = live or FakeLLM(
        RoutingDecision(
            primary=IntentCandidate(intent=case.mock_intent, confidence=1, extracted=case.mock_slots),
            detected_language=lang,
            detected_script=script,
            routed_by="model",
        )
    )
    core = build_core(settings, repo, model, DefaultStateChangeApplier(repo))
    request = AgentMessageRequest(
        text=case.text,
        session_id="synthetic-session",
        source=InputSource.VOICE_TRANSCRIPT,
        client_language=lang,
        client_script=script,
    )
    count = 2 if case.retry else 1
    answers, usage = [], []
    started = perf_counter()
    for _ in range(count):
        ctx = RequestExecutionContext(uuid4().hex, user, settings)
        try:
            # The evaluation uses deterministic, synthetic storage even when the router is live.
            with patch("haqmera.automation.integrations.diary_store", return_value=_SyntheticAlerts()):
                answers.append(await core.handle_message(user, request, ctx))
        finally:
            ctx.finish_model_span()
        usage.append(ctx.snapshot())
    latency = (perf_counter() - started) * 1000
    answer = answers[0]
    result = answer.results[0]
    pending = answer.pending_confirmation
    checks = {
        "intent": bool(answer.execution.intents and answer.execution.intents[0] == case.expected_intent)
        # DAILY_WAGE_RECORD and ATTENDANCE_RECORD are both owned by the Personal Assistant and dispatched to the same
        # diary skill (agents.diary.uses_diary); the label is accepted only when the diary skill actually handled it.
        or (
            case.expected_intent == Intent.ATTENDANCE_RECORD
            and bool(answer.execution.intents)
            and answer.execution.intents[0] == Intent.DAILY_WAGE_RECORD
            and (
                (pending is not None and pending.change.kind == StateChangeKind.DIARY_RECORD_CREATE)
                or (pending is None and bool(case.missing) and set(case.missing) <= set(result.missing_information))
            )
        ),
        "status": answer.status == case.status,
        "one_call_per_turn": all(snapshot["model_calls"] == 1 for snapshot in usage),
        "locale": answer.language == lang and answer.script == script,
        "confirmation_gate": (pending is not None and pending.change.requires_confirmation)
        if case.status == ExecutionStatus.NEEDS_CONFIRMATION
        else pending is None,
    }
    if case.missing:
        checks["clarification"] = set(case.missing) <= set(result.missing_information)
    if case.retry:
        checks["retry"] = pending is not None and pending == answers[-1].pending_confirmation
    if case.records:
        checks["records"] = False
        if pending is not None and pending.change.kind == StateChangeKind.DIARY_RECORD_CREATE:
            records = DiaryProposal.model_validate(pending.change.payload).records
            checks["records"] = len(records) == len(case.records) and all(
                _matches_record(row.model_dump(mode="json"), _expected_values(expected, pakistan_today()))
                for row, expected in zip(records, case.records, strict=True)
            )
    if case.reminder:
        checks["reminder"] = (
            pending is not None
            and pending.change.kind == StateChangeKind.REMINDER_SET
            and pending.change.payload.items() >= case.reminder.items()
        )
    if case.report_kind:
        checks["report_action"] = (
            result.data.get("action") == "open_reports" and result.data.get("report_kind") == case.report_kind
        )
    costs = [entry["est_cost_usd"] for entry in usage]
    return {
        "id": case.id,
        "locale": case.locale,
        "passed": all(checks.values()),
        "checks": checks,
        "observed_intents": [intent.value for intent in answer.execution.intents],
        "status": answer.status.value,
        "error_code": result.error_code.value if result.error_code else None,
        "model_calls": sum(entry["model_calls"] for entry in usage),
        "latency_ms": latency,
        "estimated_cost_usd": None if None in costs else sum(costs),
    }


async def run(args: argparse.Namespace) -> int:
    options = {"model_max_retries": 0, "max_model_calls_per_request": 1, "otel_exporter": "none"}
    if args.mode == "mock":
        options["ai_provider"] = AIProvider.DISABLED
    elif args.project:
        options["google_cloud_project"] = args.project
    settings = Settings(**options)
    live = build_llm_client(settings, estimate_cost) if args.mode == "live" else None
    if args.mode == "live" and live is None:
        raise SystemExit("Live mode requires a configured Gemini provider.")
    try:
        rows = [await evaluate(case, settings, live) for case in scenarios()[: args.limit]]
    finally:
        if live is not None:
            await live.aclose()

    passed = sum(row["passed"] for row in rows)
    report = {
        "mode": args.mode,
        "router_model": settings.router_model if live is not None else None,
        "passed": passed,
        "failed": len(rows) - passed,
        "scenarios": rows,
    }
    args.output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    path = args.output_dir / f"diary-nl-{args.mode}-{stamp}.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"{passed}/{len(rows)} passed. {path}")
    return int(passed != len(rows))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument("--output-dir", type=Path, default=Path(gettempdir()) / "haqmera-phase3")
    parser.add_argument("--project", help="Vertex project when it is absent from the environment")
    parser.add_argument("--limit", type=int, default=None, help="Run a subset for a connectivity smoke test")
    args = parser.parse_args()
    if args.limit is not None and args.limit <= 0:
        parser.error("--limit must be positive")
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
