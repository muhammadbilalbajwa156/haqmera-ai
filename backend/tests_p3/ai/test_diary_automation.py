import asyncio
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from sys import modules
from types import ModuleType

import pytest

from haqmera.assistant.greeting import GreetingService
from haqmera.automation.copy3 import render_alert, render_notification
from haqmera.automation.evidence_ai import extract_payment
from haqmera.automation.reminders import ensure_default_reminders, next_occurrence, run_due_reminders
from haqmera.core.interfaces import ModelUsage, Principal, StructuredOutput
from haqmera.core.localization import LOCALE_KEYS
from haqmera.models.errors import InvalidModelOutput
from haqmera.runtime.context import RequestExecutionContext
from haqmera.runtime.errors import BudgetExceeded
from haqmera.schemas.assistant import EmploymentProfile, GreetingRequest
from haqmera.schemas.common import ApiResponse, Language, pakistan_today
from haqmera.schemas.diary import (
    Alert,
    AlertKind,
    DiaryRecord,
    EmploymentTerms,
    ExtractedPayment,
    LedgerResult,
    Notification,
    Reminder,
    ReminderKind,
)
from haqmera.schemas.domain import WorkerProfile
from haqmera.schemas.envelope import ExecutionBudget
from haqmera.schemas.registry import ModelTier
from haqmera.storage.local import LocalDevRepository

NOW = datetime(2026, 11, 30, 15, 0, tzinfo=UTC)
USER = Principal("worker-test", "dev")
JOB_ID = "job-reminder-01"


def reminder(kind=ReminderKind.DAILY_RECORD, **overrides):
    params = {"user_id": USER.user_id, "reminder_id": "reminder-test", "kind": kind, "next_run_at": NOW}
    return Reminder(**(params | overrides))


class MemoryScheduler:
    def __init__(self):
        self.rows = {}
        self.records = []
        self.alerts = []
        self.notifications = {}
        self.terms = []

    async def list_due_reminders(self, now, *, limit):
        return [row.model_copy() for row in self.rows.values() if row.enabled and row.next_run_at <= now][:limit]

    async def claim_reminder_run(self, reminder, key, next_run_at):
        current = self.rows[reminder.reminder_id]
        if current.last_delivery_key == key:
            return False
        self.rows[reminder.reminder_id] = current.model_copy(
            update={"last_delivery_key": key, "next_run_at": next_run_at}
        )
        return True

    async def add_notification(self, notification):
        if notification.delivery_key in self.notifications:
            return False
        self.notifications[notification.delivery_key] = notification
        return True

    async def claim_and_notify(self, reminder, key, next_run_at, notification):
        if not await self.claim_reminder_run(reminder, key, next_run_at):
            return False
        return await self.add_notification(notification)

    async def list_records(self, user_id, **filters):
        return [
            row
            for row in self.records
            if row.user_id == user_id
            and (filters.get("employment_id") is None or row.employment_id == filters["employment_id"])
            and filters["start"] <= row.work_date <= filters["end"]
        ]

    async def list_alerts(self, user_id, *, statuses):
        return [alert for alert in self.alerts if alert.user_id == user_id and alert.status in statuses]

    async def list_reminders(self, user_id):
        return [row for row in self.rows.values() if row.user_id == user_id]

    async def put_reminder(self, reminder):
        self.rows[reminder.reminder_id] = reminder
        return reminder

    async def create_reminder_if_absent(self, reminder):
        if reminder.reminder_id in self.rows:
            return False
        self.rows[reminder.reminder_id] = reminder
        return True

    async def list_terms(self, user_id, employment_id):
        return [term for term in self.terms if (term.user_id, term.employment_id) == (user_id, employment_id)]


def test_reminders_use_karachi_time_and_clamp_month_end():
    end_of_feb = datetime(2027, 2, 28, 15, 0, tzinfo=UTC)
    assert next_occurrence(reminder(), NOW - timedelta(seconds=1)) == NOW
    assert next_occurrence(reminder(), NOW) == NOW + timedelta(days=1)
    weekly = reminder(ReminderKind.WEEKLY_SUMMARY, weekday="monday", local_time=time(20))
    assert next_occurrence(weekly, NOW) == NOW + timedelta(days=7)
    monthly = reminder(ReminderKind.MONTHLY_SUMMARY, day_of_month=31)
    assert next_occurrence(monthly, datetime(2027, 2, 1, tzinfo=UTC)) == end_of_feb
    assert next_occurrence(monthly, end_of_feb) == datetime(2027, 3, 31, 15, 0, tzinfo=UTC)


async def test_scheduler_deduplicates_a_local_occurrence_under_concurrency():
    store = MemoryScheduler()
    row = reminder()
    await store.put_reminder(row)
    repo = LocalDevRepository()
    results = await asyncio.gather(*(run_due_reminders(store, repo, NOW) for _ in range(2)))
    assert sum(result["notified"] for result in results) == 1
    assert set(store.notifications) == {"reminder-test:2026-11-30"}
    assert store.rows[row.reminder_id].next_run_at == NOW + timedelta(days=1)
    assert (await run_due_reminders(store, repo, NOW))["notified"] == 0


async def test_defaults_preserve_disabled_reminder_and_daily_skips_existing_record():
    store = MemoryScheduler()
    await ensure_default_reminders(store, USER.user_id, NOW - timedelta(seconds=1))
    daily = next(row for row in store.rows.values() if row.kind == ReminderKind.DAILY_RECORD)
    assert daily.next_run_at == NOW
    store.records.append(
        DiaryRecord(
            user_id=USER.user_id,
            employment_id=JOB_ID,
            record_id="record-for-today",
            kind="work_day",
            work_date=min(pakistan_today(), NOW.date()),
            idempotency_key="record-key",
        )
    )
    outcome = await run_due_reminders(store, LocalDevRepository(), NOW)
    assert outcome["notified"] == 1 and outcome["skipped"] == 1  # monthly only
    current = store.rows[daily.reminder_id].model_copy(update={"enabled": False})
    await store.put_reminder(current)
    await ensure_default_reminders(store, USER.user_id, NOW)
    assert len(store.rows) == 2 and store.rows[daily.reminder_id] == current


def make_alert(kind, **overrides):
    data = dict(
        user_id=USER.user_id,
        employment_id=JOB_ID,
        alert_id=f"alert-{kind.value}",
        dedupe_key=f"test:{kind.value}",
        kind=kind,
        severity="warning",
        message_key=kind.value,
    )
    return Alert(**(data | overrides))


@pytest.mark.parametrize("locale", LOCALE_KEYS)
def test_alert_and_notification_copy_covers_all_kinds(locale):
    for kind in AlertKind:
        alert = make_alert(kind)
        rendered = render_alert(alert, locale)
        assert rendered.title and rendered.message and rendered.actions
        notice = Notification(
            user_id=USER.user_id,
            notification_id="test-view-id",
            source="alert",
            source_id=alert.alert_id,
            delivery_key="test-key",
            message_key=kind.value,
        )
        assert render_notification(notice, locale).keys() == {"title", "body"}
    for kind in ReminderKind:
        notice = Notification(
            user_id=USER.user_id,
            notification_id="test-view-id",
            source="reminder",
            source_id="reminder-id",
            delivery_key="test-key",
            message_key=kind.value,
        )
        assert all(render_notification(notice, locale).values())


async def test_greeting_uses_complete_ledger_consecutive_alert_and_payday_sources(monkeypatch):
    repo = LocalDevRepository()
    store = MemoryScheduler()
    monkeypatch.setattr("haqmera.assistant.greeting.diary_store", lambda _: store)
    today = pakistan_today()
    store.terms = [
        EmploymentTerms(
            user_id=USER.user_id,
            employment_id=JOB_ID,
            terms_id="terms-source-id",
            effective_from=today.replace(day=1),
            arrangement="daily",
            rate_pkr=Decimal("1200"),
            payday_day_of_month=31,
        )
    ]
    store.records = [
        DiaryRecord(
            user_id=USER.user_id,
            employment_id=JOB_ID,
            record_id="worked-record",
            kind="work_day",
            work_date=today,
            idempotency_key="worked-record",
        ),
        DiaryRecord(
            user_id=USER.user_id,
            employment_id=JOB_ID,
            record_id="paid-record",
            kind="payment",
            work_date=today,
            payment_date=today,
            amount_pkr=Decimal("800"),
            idempotency_key="paid-record",
        ),
    ]
    store.alerts = [
        make_alert(AlertKind.REPEATED_PARTIAL, severity="important"),
        make_alert(AlertKind.CONSECUTIVE_UNDERPAYMENT, record_ids=["paid-source"]),
    ]
    await repo.upsert_profile(
        WorkerProfile(user_id=USER.user_id, onboarding_completed=True, consents={"store_wage_records": True}),
        expected_version=None,
    )
    job = EmploymentProfile(user_id=USER.user_id, employment_id=JOB_ID, employer_name="Workshop")
    await repo.put_doc(USER.user_id, "employment", JOB_ID, job.model_dump(mode="json"))
    engine = ModuleType("haqmera.ledger.engine")

    def ledger(owner, employment, start, end, **inputs):
        assert (owner, employment, start, end) == (USER.user_id, JOB_ID, today.replace(day=1), today)
        assert inputs["wage_entries"] == [] and inputs["records"] == store.records
        return LedgerResult(
            user_id=owner,
            employment_id=employment,
            period_start=start,
            period_end=end,
            status="complete",
            outstanding_pkr=Decimal("1200"),
            record_ids=["worked-record"],
        )

    engine.compute_ledger = ledger
    monkeypatch.setitem(modules, "haqmera.ledger.engine", engine)
    answer = await GreetingService(repo).greet(USER, GreetingRequest(event="manual_replay"))
    payload = ApiResponse(ok=True, data=answer, request_id="test").model_dump(mode="json")["data"]
    facts = {fact["key"]: fact for fact in payload["facts"]}
    assert facts["today_total"]["source_record_ids"] == ["paid-record"]
    assert facts["month_total"]["value"] == "800"
    assert facts["month_outstanding"]["source_record_ids"] == ["worked-record"]
    assert facts["active_alert"]["source_record_ids"] == ["paid-source"]
    assert facts["next_payday"]["source_record_ids"] == ["terms-source-id"]
    assert "مسلسل کم از کم تین" in answer.text and "1,200" in answer.text
    assert answer.model_calls == 0
    assert len(store.rows) == 2


class FakeGenAI:
    def __init__(self, payment):
        self.calls = []
        self.payment = payment

    async def generate_structured(self, **params):
        self.calls.append(params)
        return StructuredOutput(self.payment, ModelUsage("mock", None, None, None, 0, None))


def evidence_budget(model_calls):
    return RequestExecutionContext(
        "test-evidence",
        USER,
        budget=ExecutionBudget(max_model_calls=model_calls, max_tool_calls=0, timeout_seconds=5, cost_limit_usd=1),
    )


async def test_evidence_passes_bytes_to_lightweight_tier_and_honors_budget():
    candidate = ExtractedPayment(amount_pkr=Decimal("1250.50"), payment_date=pakistan_today())
    provider = FakeGenAI(candidate)
    ctx = evidence_budget(1)
    result, calls = await extract_payment(provider, b"synthetic", "image/png", Language.URDU, ctx)
    assert result == candidate and calls == ctx.snapshot()["model_calls"] == 1
    call = provider.calls[0]
    assert call["tier"] == ModelTier.LIGHTWEIGHT and call["response_model"] is ExtractedPayment
    assert call["untrusted_input"][-1].inline_data.data == b"synthetic"
    assert call["untrusted_input"][-1].inline_data.mime_type == "image/png"
    with pytest.raises(BudgetExceeded):
        await extract_payment(provider, b"synthetic", "image/png", Language.ENGLISH, evidence_budget(0))
    assert len(provider.calls) == 1


async def test_evidence_rejects_untrusted_future_payment_date():
    provider = FakeGenAI(ExtractedPayment(payment_date=pakistan_today() + timedelta(days=1)))
    with pytest.raises(InvalidModelOutput):
        await extract_payment(provider, b"synthetic", "image/png", Language.ENGLISH)
