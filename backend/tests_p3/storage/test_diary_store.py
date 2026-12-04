import asyncio
import os
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from google.cloud.firestore_v1 import AsyncClient

from haqmera.assistant.greeting import GreetingService
from haqmera.assistant.onboarding import OnboardingService
from haqmera.automation.reminders import ensure_default_reminders, run_due_reminders
from haqmera.core.interfaces import Principal
from haqmera.monitoring.service import run_monitoring
from haqmera.runtime.errors import IdempotencyConflict, Unavailable
from haqmera.schemas.assistant import EmploymentProfile, GreetingRequest, OnboardingConfirmRequest, OnboardingState
from haqmera.schemas.diary import (
    Alert,
    AlertKind,
    AlertSeverity,
    AlertStatus,
    DiaryRecord,
    DiaryRecordPatch,
    EmploymentTerms,
    Evidence,
    Notification,
    PayArrangement,
    RecordKind,
    RecordStatus,
    Reminder,
    ReminderKind,
)
from haqmera.storage import diary as diary_storage
from haqmera.storage.diary import DiaryRepository, VersionConflict, build_diary_store
from haqmera.storage.firestore import FirestoreRepository
from haqmera.storage.local import LocalDevRepository

DAY = date(2026, 11, 1)
NOW = datetime(2026, 11, 2, 15, tzinfo=UTC)


@pytest.fixture(params=["local", "firestore"])
async def store(request):
    if request.param == "firestore":
        if not os.getenv("FIRESTORE_EMULATOR_HOST"):
            pytest.skip("FIRESTORE_EMULATOR_HOST is unset")
        repo = FirestoreRepository(AsyncClient(project=f"demo-p3-{uuid4().hex[:12]}"))
    else:
        repo = LocalDevRepository()
    return build_diary_store(repo)


def payment(*, record_id="record-123", user_id="worker-123", **kwargs):
    return DiaryRecord.model_validate(
        {
            "record_id": record_id,
            "user_id": user_id,
            "employment_id": "job-12345",
            "idempotency_key": record_id,
            "kind": RecordKind.PAYMENT,
            "amount_pkr": "100.00",
            "payment_date": DAY,
            **kwargs,
        }
    )


def work_day(**kwargs):
    return payment(
        record_id="work-day-123", kind=RecordKind.WORK_DAY, work_date=DAY, amount_pkr=None, payment_date=None, **kwargs
    )


async def test_create_records_rolls_back_a_conflicting_payment_and_replays_existing_records(store):
    work, draft = work_day(), payment(work_date=DAY)
    existing, _ = await store.create_record(draft)
    conflicting = draft.model_copy(update={"amount_pkr": Decimal("90")})
    with pytest.raises(IdempotencyConflict):
        await store.create_records([work, conflicting])
    assert await store.get_record(work.user_id, work.record_id) is None
    assert await store.list_records(work.user_id) == [existing]
    with pytest.raises(IdempotencyConflict):
        await store.create_records([work, work.model_copy(update={"note": "conflict in the same batch"})])
    assert await store.get_record(work.user_id, work.record_id) is None

    saved_work, saved_payment, repeated_work = await store.create_records([work, draft, work])
    assert saved_work[1] and saved_payment == (existing, False) and repeated_work == (saved_work[0], False)


async def test_create_records_rolls_back_staged_records_and_evidence_then_retries(store, monkeypatch):
    evidence = Evidence(
        evidence_id="evidence-123",
        user_id="worker-123",
        kind="salary_receipt",
        storage_path="private-receipt",
        content_type="image/png",
        size_bytes=100,
        sha256="a" * 64,
    )
    await store.put_evidence(evidence)
    work, draft = work_day(evidence_ids=[evidence.evidence_id]), payment(evidence_ids=[evidence.evidence_id])
    encode_document = diary_storage._encode_document

    def fail_on_payment(uid, collection, value):
        if collection == "diary" and value.kind == RecordKind.PAYMENT:
            raise Unavailable()
        return encode_document(uid, collection, value)

    with monkeypatch.context() as patch:
        patch.setattr(diary_storage, "_encode_document", fail_on_payment)
        with pytest.raises(Unavailable):
            await store.create_records([work, draft])
    assert await store.list_records(work.user_id) == []
    assert await store.repo.list_docs(work.user_id, "sync") == []
    assert await store.get_evidence(work.user_id, evidence.evidence_id) == evidence

    results = await store.create_records([work, draft])
    assert [created for _, created in results] == [True, True]
    assert await store.create_records([work, draft]) == [(row, False) for row, _ in results]
    updated = await store.get_evidence(work.user_id, evidence.evidence_id)
    assert updated.linked_record_ids == [work.record_id, draft.record_id]


async def test_twenty_concurrent_creates_create_one_record(store):
    draft = payment()
    results = await asyncio.gather(*(store.create_record(draft) for _ in range(20)))
    assert sum(created for _, created in results) == 1
    assert all(record == results[0][0] for record, _ in results)
    assert await store.list_records(draft.user_id, start=DAY, end=DAY) == [results[0][0]]
    assert await store.list_records("someone-else", start=DAY, end=DAY) == []


async def test_record_revisions_suffix_and_idempotent_original_payload(store):
    draft = payment()
    original, _ = await store.create_record(draft)
    _, created = await store.create_record(draft.model_copy(update={"amount_pkr": Decimal("100.0")}))
    assert not created
    with pytest.raises(IdempotencyConflict):
        await store.create_record(draft.model_copy(update={"amount_pkr": Decimal("123")}))
    with pytest.raises(IdempotencyConflict):
        await store.create_record(draft.model_copy(update={"idempotency_key": "other", "amount_pkr": Decimal("99")}))
    outcomes = await asyncio.gather(
        *(
            store.update_record(draft.user_id, draft.record_id, DiaryRecordPatch(base_version=1, note=f"entry {index}"))
            for index in range(2)
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(item, VersionConflict) for item in outcomes) == 1
    updated = await store.get_record(draft.user_id, draft.record_id)
    assert updated.version == 2
    assert Decimal(updated.history[-1].previous["amount_pkr"]) == original.amount_pkr
    assert await store.create_record(draft) == (updated, False)
    deleted = await store.delete_record(draft.user_id, draft.record_id, 2, "corrected")
    assert deleted.status == RecordStatus.DELETED
    assert deleted.history[-1].reason == "corrected"
    assert await store.list_records(draft.user_id) == []
    assert await store.list_records(draft.user_id, include_deleted=True) == [deleted]


async def test_record_date_windows_apply_work_date_before_fallback(store):
    orphan = payment(record_id="record-234")
    earlier = payment(record_id="record-345", work_date=DAY - timedelta(days=1))
    later = payment(record_id="record-456", payment_date=DAY + timedelta(days=1))
    other_job = payment(record_id="record-567", employment_id="other-123")
    note = payment(record_id="record-678", kind="note", amount_pkr=None, payment_date=None)
    for record in (earlier, later, orphan, other_job, note):
        await store.create_record(record)
    window = await store.list_records(
        orphan.user_id, employment_id=orphan.employment_id, kinds={RecordKind.PAYMENT}, start=DAY, end=DAY, limit=1
    )
    assert [row.record_id for row in window] == [orphan.record_id]
    assert len(await store.list_records(orphan.user_id, end=DAY)) == 3
    assert len(await store.list_records(orphan.user_id)) == 5
    assert not await store.list_records(orphan.user_id, kinds=set())


async def test_terms_chain_is_closed_and_referenced_by_corrected_date(store):
    record = payment()
    term = EmploymentTerms(
        terms_id="terms-old",
        user_id=record.user_id,
        employment_id=record.employment_id,
        effective_from=DAY,
        arrangement=PayArrangement.DAILY,
        rate_pkr=Decimal("100"),
    )
    newer = term.model_copy(
        update={
            "terms_id": "terms-new",
            "effective_from": DAY + timedelta(days=1),
            "rate_pkr": Decimal("125"),
        }
    )
    await store.add_terms(term)
    await store.add_terms(newer)
    old, current = await store.list_terms(record.user_id, record.employment_id)
    assert old.effective_to == newer.effective_from
    assert current == newer
    created, _ = await store.create_record(record)
    assert created.terms_id == term.terms_id
    updated = await store.update_record(
        record.user_id, record.record_id, DiaryRecordPatch(base_version=1, payment_date=newer.effective_from)
    )
    assert updated.terms_id == newer.terms_id
    assert updated.history[-1].previous["terms_id"] == term.terms_id


async def test_alert_dedupe_refresh_preserves_dismissed_until_facts_change(store):
    alert = Alert(
        alert_id="alert-1234",
        user_id="worker-123",
        dedupe_key="test-123",
        kind=AlertKind.UNDERPAYMENT,
        severity=AlertSeverity.WARNING,
        message_key="underpayment",
        amount_pkr=Decimal("10"),
        period_start=DAY,
    )
    assert (await store.upsert_alert(alert))[1]
    await store.set_alert_status(alert.user_id, alert.alert_id, AlertStatus.DISMISSED)
    duplicate, created = await store.upsert_alert(alert.model_copy(update={"alert_id": "alert-5678"}))
    assert not created
    assert (duplicate.alert_id, duplicate.status) == (alert.alert_id, AlertStatus.DISMISSED)
    assert await store.list_alerts("worker-456") == []
    assert await store.list_alerts(alert.user_id, statuses={AlertStatus.ACTIVE}) == []
    changed, created = await store.upsert_alert(alert.model_copy(update={"amount_pkr": Decimal("11")}))
    assert (created, changed.status) == (False, AlertStatus.ACTIVE)
    assert len(await store.list_alerts(alert.user_id, statuses={AlertStatus.ACTIVE})) == 1


async def test_schedule_selection_and_claim_and_notification_are_idempotent(store):
    due = Reminder(reminder_id="reminder-01", user_id="worker-123", kind=ReminderKind.DAILY_RECORD, next_run_at=NOW)
    await store.put_reminder(due)
    await store.put_reminder(due.model_copy(update={"reminder_id": "reminder-02", "enabled": False}))
    await store.put_reminder(due.model_copy(update={"user_id": "worker-456", "next_run_at": NOW + timedelta(days=1)}))
    assert await store.list_due_reminders(NOW) == [due]
    tomorrow = NOW + timedelta(days=1)
    claims = await asyncio.gather(*(store.claim_reminder_run(due, "occurrence", tomorrow) for _ in range(6)))
    assert claims.count(True) == 1
    assert await store.list_due_reminders(NOW) == []
    notification = Notification(
        notification_id="notif-1234",
        user_id=due.user_id,
        source="reminder",
        source_id=due.reminder_id,
        delivery_key="occurrence",
        message_key="daily_record",
        created_at=NOW,
    )
    assert await store.add_notification(notification)
    assert not await store.add_notification(notification.model_copy(update={"notification_id": "notif-4567"}))
    assert await store.list_notifications(due.user_id, unread_only=True) == [notification]
    assert await store.list_notifications("worker-456", unread_only=True) == []


async def test_scheduler_rolls_back_schedule_when_notification_write_fails_then_retries_once(store, monkeypatch):
    due = Reminder(reminder_id="reminder-01", user_id="worker-123", kind=ReminderKind.DAILY_RECORD, next_run_at=NOW)
    await store.put_reminder(due)
    encode_document = diary_storage._encode_document

    def fail_on_notification(uid, collection, value):
        if collection == "notifications":
            raise Unavailable()
        return encode_document(uid, collection, value)

    with monkeypatch.context() as patch:
        patch.setattr(diary_storage, "_encode_document", fail_on_notification)
        assert await run_due_reminders(store, store.repo, NOW) == {
            "due": 1,
            "claimed": 0,
            "notified": 0,
            "skipped": 0,
            "failed": 1,
        }
    assert await store.get_reminder(due.user_id, due.reminder_id) == due
    assert await store.list_notifications(due.user_id) == []

    runs = await asyncio.gather(*(run_due_reminders(store, store.repo, NOW) for _ in range(4)))
    assert sum(run["notified"] for run in runs) == 1
    assert sum(run["failed"] for run in runs) == 0
    (notification,) = await store.list_notifications(due.user_id)
    updated = await store.get_reminder(due.user_id, due.reminder_id)
    assert updated.last_delivery_key == notification.delivery_key == "reminder-01:2026-11-02"
    assert updated.next_run_at == NOW + timedelta(days=1)
    assert not await store.claim_and_notify(due, notification.delivery_key, updated.next_run_at, notification)


async def test_scheduler_retry_after_lost_commit_response_does_not_redeliver(store, monkeypatch):
    due = Reminder(reminder_id="reminder-01", user_id="worker-123", kind=ReminderKind.DAILY_RECORD, next_run_at=NOW)
    await store.put_reminder(due)
    claim_and_notify = store.claim_and_notify

    async def lose_commit_response(*args):
        assert await claim_and_notify(*args)
        raise Unavailable()

    with monkeypatch.context() as patch:
        patch.setattr(store, "claim_and_notify", lose_commit_response)
        assert (await run_due_reminders(store, store.repo, NOW))["failed"] == 1
    assert (await run_due_reminders(store, store.repo, NOW))["due"] == 0
    assert len(await store.list_notifications(due.user_id)) == 1
    assert (await store.get_reminder(due.user_id, due.reminder_id)).next_run_at == NOW + timedelta(days=1)


async def test_default_reminder_initialization_preserves_edit_after_listing(store, monkeypatch):
    uid = "worker-123"
    edited = Reminder(
        reminder_id="default-daily_record",
        user_id=uid,
        kind=ReminderKind.DAILY_RECORD,
        enabled=False,
        local_time=time(9, 30),
        next_run_at=NOW + timedelta(days=1),
    )
    list_reminders = store.list_reminders

    async def list_then_edit(user_id):
        snapshot = await list_reminders(user_id)
        await store.put_reminder(edited)
        return snapshot

    with monkeypatch.context() as patch:
        patch.setattr(store, "list_reminders", list_then_edit)
        await ensure_default_reminders(store, uid, NOW)
    assert await store.get_reminder(uid, edited.reminder_id) == edited
    assert {row.kind for row in await store.list_reminders(uid)} == {
        ReminderKind.DAILY_RECORD,
        ReminderKind.MONTHLY_SUMMARY,
    }


@pytest.mark.parametrize("interrupt_defaults", [False, True])
async def test_onboarding_creates_defaults_and_greeting_recovers_missing_defaults(
    store, interrupt_defaults, monkeypatch
):
    principal = Principal("worker-123", "dev")
    state = OnboardingState(user_id=principal.user_id, status="awaiting_confirmation", current_step="review")
    await store.repo.put_doc(principal.user_id, "onboarding", "current", state.model_dump(mode="json"))
    confirmation = OnboardingConfirmRequest(
        approved=True,
        consents={
            "store_profile_details": True,
            "store_employment_details": True,
            "store_wage_records": True,
        },
    )
    encode_document = diary_storage._encode_document

    def fail_on_monthly_default(uid, collection, value):
        if collection == "reminders" and value.kind == ReminderKind.MONTHLY_SUMMARY:
            raise Unavailable()
        return encode_document(uid, collection, value)

    service = OnboardingService(store.repo, None)
    with monkeypatch.context() as patch:
        if interrupt_defaults:
            patch.setattr(diary_storage, "_encode_document", fail_on_monthly_default)
        await service.confirm(principal, confirmation)
    profile = await store.repo.get_profile(principal.user_id)
    assert profile.onboarding_completed
    rows = {row.kind: row for row in await store.list_reminders(principal.user_id)}
    assert len(rows) == (1 if interrupt_defaults else 2)
    daily = rows[ReminderKind.DAILY_RECORD]
    edited = daily.model_copy(update={"enabled": False, "local_time": time(18, 30)})
    await store.put_reminder(edited)
    await service.confirm(principal, confirmation)
    await GreetingService(store.repo).greet(principal, GreetingRequest(event="manual_replay"))
    rows = {row.kind: row for row in await store.list_reminders(principal.user_id)}
    assert len(rows) == 2 and rows[ReminderKind.DAILY_RECORD] == edited
    assert rows[ReminderKind.MONTHLY_SUMMARY].local_time == time(20)


async def test_onboarding_and_greeting_respect_wage_consent_for_reminder_defaults(store):
    principal = Principal("worker-123", "dev")
    state = OnboardingState(user_id=principal.user_id, status="awaiting_confirmation", current_step="review")
    await store.repo.put_doc(principal.user_id, "onboarding", "current", state.model_dump(mode="json"))
    confirmation = OnboardingConfirmRequest(
        approved=True, consents={"store_profile_details": True, "store_employment_details": True}
    )
    await OnboardingService(store.repo, None).confirm(principal, confirmation)
    await GreetingService(store.repo).greet(principal, GreetingRequest(event="manual_replay"))
    assert await store.list_reminders(principal.user_id) == []


async def test_monitoring_does_not_resolve_alert_changed_by_interleaved_run(store, monkeypatch):
    work, draft = work_day(), payment(work_date=DAY, amount_pkr="900")
    job = EmploymentProfile(user_id=work.user_id, employment_id=work.employment_id, is_primary=True)
    await store.repo.put_doc(work.user_id, "employment", job.employment_id, job.model_dump(mode="json"))
    await store.add_terms(
        EmploymentTerms(
            terms_id="terms-123",
            user_id=work.user_id,
            employment_id=work.employment_id,
            effective_from=DAY,
            arrangement=PayArrangement.DAILY,
            rate_pkr=Decimal("1200"),
        )
    )
    await store.create_records([work, draft])

    async def monitor():
        return await run_monitoring(store, store.repo, work.user_id, trigger="record_updated", today=DAY)

    assert (await monitor()).alerts_created == 1
    (original,) = await store.list_alerts(work.user_id)
    await store.update_record(
        work.user_id, draft.record_id, DiaryRecordPatch(base_version=1, amount_pkr=Decimal("1200"))
    )
    old_run_ready = asyncio.Event()
    release_old_run = asyncio.Event()
    resolve = store.resolve_alert_if_unchanged

    async def pause_before_resolving(user_id, alert_id, expected_updated_at):
        assert expected_updated_at == original.updated_at
        old_run_ready.set()
        await release_old_run.wait()
        return await resolve(user_id, alert_id, expected_updated_at)

    monkeypatch.setattr(store, "resolve_alert_if_unchanged", pause_before_resolving)
    async with asyncio.timeout(30), asyncio.TaskGroup() as tasks:
        old_run = tasks.create_task(monitor())
        await old_run_ready.wait()
        await store.update_record(
            work.user_id, draft.record_id, DiaryRecordPatch(base_version=2, amount_pkr=Decimal("1000"))
        )
        assert (await monitor()).alerts_updated == 1
        release_old_run.set()
    assert old_run.result().alerts_resolved == 0
    current = await store.get_alert(work.user_id, original.alert_id)
    assert current.status == AlertStatus.ACTIVE and current.amount_pkr == Decimal("200")
    assert current.updated_at > original.updated_at


async def test_ledger_reads_payments_by_covered_period_outside_work_date_window(store):
    record = payment(payment_date=DAY + timedelta(days=10), covers_from=DAY, covers_to=DAY + timedelta(days=1))
    await store.create_record(record)
    concrete: DiaryRepository = store
    assert not await store.list_records(record.user_id, start=DAY, end=DAY)
    assert [
        row.record_id
        for row in await concrete.list_allocatable_records(record.user_id, record.employment_id, DAY, DAY, limit=2)
    ] == [record.record_id]


async def test_ledger_reads_payments_by_receipt_date_outside_work_date_window(store):
    record = payment(work_date=DAY - timedelta(days=10), payment_type="salary")
    await store.create_record(record)
    assert not await store.list_records(record.user_id, start=DAY, end=DAY)
    assert [
        row.record_id
        for row in await store.list_allocatable_records(record.user_id, record.employment_id, DAY, DAY, limit=2)
    ] == [record.record_id]
    await store.delete_record(record.user_id, record.record_id, 1, reason=None)
    assert not await store.list_allocatable_records(record.user_id, record.employment_id, DAY, DAY, limit=2)


async def test_diary_cursor_covers_equal_timestamps_and_both_date_sources(store):
    from haqmera.storage.diary import record_position

    order = ("record-001", "record-002", "record-003", "record-004")
    dated = payment(record_id=order[2], created_at=NOW, work_date=DAY)
    undated = payment(record_id=order[1], created_at=NOW)
    note = payment(record_id=order[0], created_at=NOW, kind="note", amount_pkr=None, payment_date=None)
    next_day = payment(record_id=order[3], created_at=NOW, payment_date=DAY + timedelta(days=1))
    for record in (dated, undated, note, next_day):
        await store.create_record(record)
    result = await store.list_records_page(dated.user_id, limit=1)
    assert [row.record_id for row in result] == [order[0]]
    after_note = await store.list_records_page(dated.user_id, limit=2, after=record_position(result[0]))
    assert [row.record_id for row in after_note] == list(order[1:3])
    last = await store.list_records_page(dated.user_id, limit=2, after=record_position(after_note[-1]))
    assert [row.record_id for row in last] == [order[3]]


async def test_reminder_rescheduled_on_delivered_day_advances_without_redelivery(store):
    due = Reminder(reminder_id="remind-test-22", user_id="worker-123", kind=ReminderKind.DAILY_RECORD, next_run_at=NOW)
    await store.put_reminder(due)
    tomorrow = NOW + timedelta(days=1)
    assert await store.claim_reminder_run(due, "occurrence-key", tomorrow)
    current = await store.get_reminder(due.user_id, due.reminder_id)
    later_same_day = current.model_copy(update={"next_run_at": NOW + timedelta(hours=1)})
    await store.put_reminder(later_same_day)
    assert not await store.claim_reminder_run(later_same_day, "occurrence-key", tomorrow)
    assert (await store.get_reminder(due.user_id, due.reminder_id)).next_run_at == tomorrow


async def test_diary_factory_uses_backend_under_core_telemetry_adapter():
    from haqmera.api.services import _CoreRepository

    store = build_diary_store(_CoreRepository(LocalDevRepository()))
    record = payment()
    _, created = await store.create_record(record)
    assert created
    assert len(await store.list_records(record.user_id)) == 1


async def test_revision_cap_keeps_original_and_latest_corrections():
    store = build_diary_store(LocalDevRepository())
    original, _ = await store.create_record(payment(note="original note"))
    for version in range(1, 54):
        current = await store.update_record(
            original.user_id, original.record_id, DiaryRecordPatch(base_version=version, note=f"revision {version}")
        )
    assert current.version == 54
    assert len(current.history) == 50
    assert current.history[0].change == "created"
    assert current.history[1].previous["note"] == "original note"
    assert current.history[-1].version == 54


async def test_correction_requeues_monitoring_even_when_old_snapshot_has_a_lease(store):
    from haqmera.schemas.common import utcnow

    original, _ = await store.create_record(work_day())
    uid, job = original.user_id, original.employment_id
    next_day = utcnow() + timedelta(days=1)
    old_lease = await store.claim_monitoring(uid, job, next_day)
    assert old_lease
    await store.update_record(uid, original.record_id, DiaryRecordPatch(base_version=1, hours_worked="8"))
    now = utcnow()
    await store.finish_monitoring(uid, job, old_lease, next_day)
    assert (uid, job) in await store.list_due_monitoring(now, limit=10)
    new_lease = await store.claim_monitoring(uid, job, now)
    assert new_lease and new_lease != old_lease


async def test_due_diary_notifications_honor_quiet_mode_and_consent_at_delivery(store):
    from haqmera.schemas.assistant import Preferences
    from haqmera.schemas.domain import WorkerProfile

    uid = "worker-quiet"
    guarded = DiaryRepository(store.repo, enforce_wage_consent=True)
    due = Reminder(reminder_id="quiet-reminder", user_id=uid, kind=ReminderKind.DAILY_RECORD, next_run_at=NOW)
    await store.put_reminder(due)
    profile = WorkerProfile(user_id=uid, consents={"store_wage_records": True})
    await store.repo.upsert_profile(profile, expected_version=None)
    await store.repo.put_doc(uid, "preferences", "current", Preferences(quiet_mode=True).model_dump(mode="json"))
    assert (await run_due_reminders(guarded, store.repo, NOW))["notified"] == 0

    following = NOW + timedelta(days=1)
    await store.repo.put_doc(uid, "preferences", "current", Preferences(quiet_mode=False).model_dump(mode="json"))
    current = await store.repo.get_profile(uid)
    await store.repo.upsert_profile(
        current.model_copy(update={"consents": {"store_wage_records": False}}), expected_version=current.version
    )
    assert (await run_due_reminders(guarded, store.repo, following))["notified"] == 0
    assert await store.list_notifications(uid) == []

    current = await store.repo.get_profile(uid)
    await store.repo.upsert_profile(profile, expected_version=current.version)
    assert (await run_due_reminders(guarded, store.repo, following + timedelta(days=1)))["notified"] == 1


async def test_report_pagination_keeps_ties_and_cursors_owner_scoped(store):
    from haqmera.runtime.errors import NotFound
    from haqmera.schemas.diary import ReportMeta

    def report(uid, identifier):
        return ReportMeta(
            report_id=identifier,
            user_id=uid,
            kind="daily_statement",
            employment_id="primary-job",
            start=DAY,
            end=DAY,
            language="en",
            pages=1,
            size_bytes=100,
            sha256="a" * 64,
            storage_path=identifier,
            created_at=NOW,
        )

    uid = "worker-123"
    older = await store.register_report(report(uid, "report-first"), "a")
    newest = await store.register_report(report(uid, "report-last"), "b")
    foreign = await store.register_report(report("other-worker", "report-foreign"), "c")
    assert await store.list_reports(uid, limit=1) == [newest]
    assert await store.list_reports(uid, limit=1, after=newest.report_id) == [older]
    assert await store.list_reports(uid, limit=1, after=older.report_id) == []
    with pytest.raises(NotFound):
        await store.list_reports(uid, limit=1, after=foreign.report_id)
