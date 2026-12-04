from datetime import timedelta
from decimal import Decimal

import pytest

from evaluations.fakes import FakeLLM
from evaluations.phase3.run_diary_nl_eval import evaluate, scenarios
from haqmera.config import Settings
from haqmera.core.interfaces import Principal
from haqmera.core.orchestrator import build_core
from haqmera.runtime.context import RequestExecutionContext
from haqmera.runtime.errors import Unavailable
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.common import ErrorCode, ExecutionStatus, InputSource, Intent, pakistan_today
from haqmera.schemas.diary import EmploymentTerms, RecordKind
from haqmera.schemas.domain import WorkerProfile
from haqmera.schemas.envelope import (
    AgentConfirmRequest,
    AgentMessageRequest,
    IntentCandidate,
    RoutingDecision,
    StateChangeKind,
)
from haqmera.storage.diary import DiaryRepository, build_diary_store
from haqmera.storage.local import LocalDevRepository

WORKER = Principal("worker-p3", "dev")
SETTINGS = Settings(_env_file=None, ai_provider="disabled", environment="test", max_model_calls_per_request=1)


@pytest.fixture
async def setup_diary():
    repo = LocalDevRepository()
    store = build_diary_store(repo)
    profile = WorkerProfile(user_id=WORKER.user_id, consents={"store_wage_records": True})
    await repo.upsert_profile(profile, expected_version=None)
    job = EmploymentProfile(user_id=WORKER.user_id, employment_id="test-job-001", employer_name="Workshop")
    await repo.put_doc(WORKER.user_id, "employment", job.employment_id, job.model_dump(mode="json"))
    await store.add_terms(
        EmploymentTerms(
            user_id=WORKER.user_id,
            employment_id=job.employment_id,
            terms_id="test-term-001",
            effective_from=pakistan_today() - timedelta(days=2),
            arrangement="daily",
            rate_pkr=Decimal("1200"),
        )
    )
    return repo, store, job


def context(request_id):
    return RequestExecutionContext(request_id, WORKER, SETTINGS)


@pytest.mark.parametrize("fail_payment", [False, True])
async def test_compound_turn_reuses_confirmation_and_saves_both_records_or_reports_failure(
    setup_diary, fail_payment, monkeypatch
):
    repo, store, job = setup_diary
    if fail_payment:
        stage_record = DiaryRepository._stage_record

        async def fail_after_staging_payment(self, tx, record, **kwargs):
            result = await stage_record(self, tx, record, **kwargs)
            if record.kind == RecordKind.PAYMENT:
                raise Unavailable()
            return result

        monkeypatch.setattr(DiaryRepository, "_stage_record", fail_after_staging_payment)
    llm = FakeLLM(
        RoutingDecision(
            primary=IntentCandidate(
                intent=Intent.ATTENDANCE_RECORD,
                confidence=1,
                extracted={"diary_kind": "work_day_payment", "date": "آج", "hours": "دس", "amount": "بارہ سو"},
            ),
            routed_by="model",
        )
    )
    core = build_core(SETTINGS, repo, llm, DefaultStateChangeApplier(repo))
    request = AgentMessageRequest(
        session_id="synthetic-session",
        text="آج دس گھنٹے کام کیا اور بارہ سو ملے۔",
        source=InputSource.VOICE_TRANSCRIPT,
    )
    first = await core.handle_message(WORKER, request, context("first-request"))
    retry = await core.handle_message(WORKER, request, context("transport-retry"))
    assert first.pending_confirmation is not None
    assert first.pending_confirmation == retry.pending_confirmation
    assert first.pending_confirmation.change.kind == StateChangeKind.DIARY_RECORD_CREATE
    assert first.execution.model_calls == retry.execution.model_calls == 1
    assert len(llm.calls) == 2 and not await store.list_records(WORKER.user_id)

    approval = AgentConfirmRequest(
        session_id=request.session_id, confirmation_id=first.pending_confirmation.confirmation_id, approved=True
    )
    approved = await core.handle_confirm(WORKER, approval, context("approve"))
    assert approved.execution.model_calls == 0
    rows = await store.list_records(WORKER.user_id)
    if fail_payment:
        assert approved.status == ExecutionStatus.FAILED
        assert approved.results[0].error_code == ErrorCode.STORAGE_UNAVAILABLE
        assert approved.results[0].data == {} and not rows
    else:
        assert approved.status == ExecutionStatus.SUCCESS
        by_kind = {record.kind: record for record in rows}
        assert set(by_kind) == {RecordKind.WORK_DAY, RecordKind.PAYMENT}
        assert by_kind[RecordKind.WORK_DAY].hours_worked == Decimal(10)
        assert by_kind[RecordKind.PAYMENT].amount_pkr == Decimal("1200")
        assert {row.employment_id for row in rows} == {job.employment_id}
        assert {row.terms_id for row in rows} == {"test-term-001"}
    assert not await repo.list_wage_entries(WORKER.user_id)
    replay = await core.handle_confirm(WORKER, approval, context("duplicate-approve"))
    assert replay.results[0].error_code == ErrorCode.CONFLICT
    assert await store.list_records(WORKER.user_id) == rows


async def test_explicit_diary_cannot_write_without_approval_or_after_consent_revocation(setup_diary):
    repo, store, job = setup_diary
    applier = DefaultStateChangeApplier(repo)
    core = build_core(SETTINGS, repo, None, applier)
    request = AgentMessageRequest(
        session_id="synthetic-session",
        action=Intent.ATTENDANCE_RECORD,
        action_payload={
            "kind": "work_day",
            "work_date": pakistan_today().isoformat(),
            "employment_id": job.employment_id,
            "user_id": "other",
            "approved": True,
        },
    )
    result = await core.handle_message(WORKER, request, context("draft"))
    pending = result.pending_confirmation
    assert pending is not None and result.execution.model_calls == 0
    denied = await applier.apply(
        WORKER, pending.change.model_copy(update={"requires_confirmation": False}), request_id="direct"
    )
    assert denied.error_code == ErrorCode.FORBIDDEN
    profile = await repo.get_profile(WORKER.user_id)
    await repo.upsert_profile(profile.model_copy(update={"consents": {}}), expected_version=profile.version)
    denied = await core.handle_confirm(
        WORKER,
        AgentConfirmRequest(session_id=request.session_id, confirmation_id=pending.confirmation_id, approved=True),
        context("approve"),
    )
    assert denied.results[0].error_code == ErrorCode.CONSENT_REQUIRED
    assert not await store.list_records(WORKER.user_id)


async def test_explicit_reminder_and_report_stay_model_free(setup_diary):
    repo, store, _ = setup_diary
    core = build_core(SETTINGS, repo, None, DefaultStateChangeApplier(repo))
    request = AgentMessageRequest(
        session_id="synthetic-session",
        action=Intent.REMINDER_SETUP,
        action_payload={"kind": "daily_record", "local_time": "20:00"},
    )
    proposed = await core.handle_message(WORKER, request, context("remind"))
    assert proposed.pending_confirmation is not None and proposed.execution.model_calls == 0
    confirmed = await core.handle_confirm(
        WORKER,
        AgentConfirmRequest(
            session_id=request.session_id, approved=True, confirmation_id=proposed.pending_confirmation.confirmation_id
        ),
        context("approve"),
    )
    assert confirmed.status == ExecutionStatus.SUCCESS
    (confirmed_reminder,) = await store.list_reminders(WORKER.user_id)
    assert confirmed_reminder.next_run_at.hour == 15
    result = await core.handle_message(
        WORKER,
        AgentMessageRequest(
            session_id=request.session_id,
            action=Intent.REPORT_REQUEST,
            action_payload={"kind": "attendance", "start": "today", "end": "today"},
        ),
        context("report"),
    )
    assert result.status == ExecutionStatus.SUCCESS and result.execution.model_calls == 0
    assert result.results[0].data["report_request"]["kind"] == "attendance"


@pytest.mark.parametrize("case", scenarios(), ids=lambda case: case.id)
async def test_diary_scenario(case):
    result = await evaluate(case, SETTINGS, None)
    assert result["passed"], result
