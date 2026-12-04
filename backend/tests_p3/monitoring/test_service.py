from datetime import date, timedelta
from decimal import Decimal

import pytest

from haqmera.monitoring import service
from haqmera.monitoring.service import run_monitoring
from haqmera.runtime.errors import Unavailable
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.diary import AlertKind, AlertStatus, DiaryRecord, EmploymentTerms, RecordStatus
from haqmera.schemas.domain import WageEntry

USER = "worker"
PRIMARY = "primary-job"
SECONDARY = "secondary-job"
START = date(2026, 11, 1)
TODAY = date(2026, 11, 3)


def _term(job_id):
    return EmploymentTerms(
        terms_id=f"terms-{job_id}",
        user_id=USER,
        employment_id=job_id,
        effective_from=START,
        arrangement="daily",
        rate_pkr=Decimal("1200"),
    )


def _wage(index, amount, job_id=None, *, user_id=USER):
    return WageEntry(
        entry_id=f"entry-{index}",
        user_id=user_id,
        employment_id=job_id,
        source_request_id=f"request-{index}",
        idempotency_key=f"key-{index}",
        work_date=START + timedelta(days=index % 3),
        amount_received_pkr=Decimal(amount),
    )


class InMemoryDiaryStore:
    def __init__(self, records=()):
        self.records = list(records)
        self.terms = {job: [_term(job)] for job in (PRIMARY, SECONDARY)}
        self.alerts = {}
        self.events = []
        self.record_queries = []

    async def list_terms(self, user_id, employment_id):
        assert user_id == USER
        return self.terms.get(employment_id, [])

    async def list_records(self, user_id, *, employment_id, start, end, limit):
        assert user_id == USER
        self.record_queries.append((employment_id, start, end, limit))
        return [
            record
            for record in self.records
            if record.user_id == user_id
            and record.employment_id == employment_id
            and record.status == RecordStatus.ACTIVE
            and start <= (record.work_date or record.payment_date) <= end
        ][:limit]

    async def upsert_alert(self, alert):
        key = (alert.user_id, alert.dedupe_key)
        old = self.alerts.get(key)
        if old is None:
            self.alerts[key] = alert
            return alert, True
        same_amount_and_period = (old.amount_pkr, old.period_start, old.period_end) == (
            alert.amount_pkr,
            alert.period_start,
            alert.period_end,
        )
        status = old.status if same_amount_and_period and old.status != AlertStatus.RESOLVED else AlertStatus.ACTIVE
        new = alert.model_copy(update={"status": status, "created_at": old.created_at, "alert_id": old.alert_id})
        self.alerts[key] = new
        return new, False

    async def list_alerts(self, user_id, *, statuses, limit):
        return [alert for (uid, _), alert in self.alerts.items() if uid == user_id and alert.status in statuses][:limit]

    async def set_alert_status(self, user_id, alert_id, status):
        key = next(key for key, alert in self.alerts.items() if key[0] == user_id and alert.alert_id == alert_id)
        updated = self.alerts[key].model_copy(update={"status": status})
        self.alerts[key] = updated
        return updated

    async def resolve_alert_if_unchanged(self, user_id, alert_id, expected_updated_at):
        alert = next(alert for alert in self.alerts.values() if (alert.user_id, alert.alert_id) == (user_id, alert_id))
        if alert.updated_at != expected_updated_at or alert.status == AlertStatus.RESOLVED:
            return False
        await self.set_alert_status(user_id, alert_id, AlertStatus.RESOLVED)
        return True

    async def record_monitoring(self, event):
        self.events.append(event)


class RepositoryFake:
    def __init__(self, wages=(), *, jobs=True):
        self.wages = list(wages)
        self.wage_queries = []
        self.jobs = (
            [
                EmploymentProfile(user_id=USER, employment_id=SECONDARY, is_primary=False),
                EmploymentProfile(user_id=USER, employment_id=PRIMARY, is_primary=True),
            ]
            if jobs
            else []
        )

    async def list_docs(self, user_id, collection, *, limit):
        assert user_id == USER and collection == "employment"
        return [job.model_dump(mode="json") for job in self.jobs][:limit]

    async def list_wage_entries(self, user_id, *, start, end, limit):
        assert user_id == USER
        self.wage_queries.append((start, end, limit))
        return [wage for wage in self.wages if start <= wage.work_date <= end][:limit]


class DiaryStoreWithCoverage(InMemoryDiaryStore):
    async def list_allocatable_records(self, user_id, employment_id, start, end, *, limit):
        return [
            record
            for record in self.records
            if record.user_id == user_id
            and record.employment_id == employment_id
            and record.covers_from is not None
            and record.covers_to is not None
            and record.covers_from <= end
            and record.covers_to >= start
        ][:limit]


async def test_monitoring_routes_legacy_wages_to_primary_and_retries_idempotently():
    store = InMemoryDiaryStore()
    repo = RepositoryFake(
        [
            _wage(0, "900"),
            _wage(1, "800"),
            _wage(2, "700"),
            _wage(3, "1200", SECONDARY),
            _wage(4, "100", user_id="other-worker"),
        ]
    )
    event = await run_monitoring(store, repo, USER, trigger="scheduled", today=TODAY)
    assert event.employment_ids == [PRIMARY, SECONDARY]
    assert event.model_calls == 0 and event.alerts_created == 4
    assert event.duration_ms is not None and event.duration_ms >= 0
    assert {alert.employment_id for alert in store.alerts.values()} == {PRIMARY}
    assert {alert.kind for alert in store.alerts.values()} == {
        AlertKind.UNDERPAYMENT,
        AlertKind.CONSECUTIVE_UNDERPAYMENT,
    }
    streak = next(alert for alert in store.alerts.values() if alert.kind == AlertKind.CONSECUTIVE_UNDERPAYMENT)
    assert streak.amount_pkr == Decimal("1200.00")
    await store.set_alert_status(USER, streak.alert_id, AlertStatus.DISMISSED)

    replay = await run_monitoring(store, repo, USER, trigger="scheduled", today=TODAY)
    assert replay.model_calls == replay.alerts_created == replay.alerts_updated == replay.alerts_resolved == 0
    assert len(store.alerts) == 4
    assert store.alerts[(USER, streak.dedupe_key)].status == AlertStatus.DISMISSED
    assert store.events == [event, replay]
    context_start = date(2026, 9, 28)
    assert all(query[:2] == (context_start, TODAY) for query in repo.wage_queries)
    assert all(query[1:3] == (context_start, TODAY) for query in store.record_queries)


async def test_targeted_event_updates_and_resolves_only_target_job():
    store = InMemoryDiaryStore()
    repo = RepositoryFake([_wage(0, "900"), _wage(3, "800", SECONDARY)])
    await run_monitoring(store, repo, USER, trigger="scheduled", today=TODAY)
    first, second = sorted(store.alerts.values(), key=lambda alert: alert.employment_id)
    await store.set_alert_status(USER, first.alert_id, AlertStatus.READ)
    repo.wages = [_wage(0, "1100"), _wage(3, "1200", SECONDARY)]
    event = await run_monitoring(
        store, repo, USER, trigger="record_updated", employment_ids=[PRIMARY, PRIMARY], today=TODAY
    )
    assert event.employment_ids == [PRIMARY]
    assert (event.alerts_created, event.alerts_updated, event.alerts_resolved) == (0, 1, 0)
    assert store.alerts[(USER, first.dedupe_key)].amount_pkr == Decimal("100")
    assert store.alerts[(USER, first.dedupe_key)].status == AlertStatus.ACTIVE
    assert store.alerts[(USER, second.dedupe_key)].status == AlertStatus.ACTIVE

    repo.wages[0] = _wage(0, "1200")
    event = await run_monitoring(store, repo, USER, trigger="record_updated", employment_ids=[PRIMARY], today=TODAY)
    assert event.alerts_resolved == 1
    assert store.alerts[(USER, first.dedupe_key)].status == AlertStatus.RESOLVED
    assert store.alerts[(USER, second.dedupe_key)].status == AlertStatus.ACTIVE

    repo.wages[0] = _wage(0, "1000")
    event = await run_monitoring(store, repo, USER, trigger="record_updated", employment_ids=[PRIMARY], today=TODAY)
    assert (event.alerts_created, event.alerts_updated) == (0, 1)
    assert store.alerts[(USER, first.dedupe_key)].status == AlertStatus.ACTIVE


async def test_record_update_reconciles_salary_covering_previous_month():
    store = InMemoryDiaryStore()
    repo = RepositoryFake([_wage(2, "900").model_copy(update={"work_date": date(2026, 10, 31)})])
    store.terms[PRIMARY][0].effective_from = date(2026, 10, 31)
    await run_monitoring(store, repo, USER, trigger="scheduled", today=TODAY)
    store.records.append(
        DiaryRecord(
            user_id=USER,
            employment_id=PRIMARY,
            record_id="payment-1",
            idempotency_key="payment-1",
            kind="payment",
            payment_type="salary",
            amount_pkr=Decimal("300"),
            payment_date=START,
            covers_from=date(2026, 10, 31),
            covers_to=date(2026, 10, 31),
        )
    )
    event = await run_monitoring(store, repo, USER, trigger="record_created", today=TODAY)
    assert event.alerts_resolved == 2
    assert all(alert.status == AlertStatus.RESOLVED for alert in store.alerts.values())


async def test_empty_targets_produce_zero_model_audit():
    store = InMemoryDiaryStore()
    repo = RepositoryFake(jobs=False)
    event = await run_monitoring(store, repo, USER, trigger="scheduled", employment_ids=[], today=TODAY)
    assert event.model_calls == 0 and event.employment_ids == []
    assert store.events == [event] and not repo.wage_queries and not store.record_queries


async def test_legacy_primary_job_without_employment_documents():
    store = InMemoryDiaryStore()
    repo = RepositoryFake([_wage(0, "900")], jobs=False)
    event = await run_monitoring(store, repo, USER, trigger="wage_entry", today=TODAY)
    assert event.employment_ids == [PRIMARY]
    assert event.alerts_created == 1
    (alert,) = store.alerts.values()
    assert alert.employment_id == PRIMARY and alert.amount_pkr == Decimal("300.00")


async def test_coverage_adapter_loads_payments_with_older_work_date():
    old_date = date(2026, 9, 30)
    store = DiaryStoreWithCoverage(
        [
            DiaryRecord(
                user_id=USER,
                employment_id=PRIMARY,
                record_id="payment-2",
                idempotency_key="payment-2",
                kind="payment",
                payment_type="partial",
                amount_pkr=Decimal("300"),
                work_date=old_date,
                payment_date=TODAY,
                covers_from=START,
                covers_to=START,
            ),
        ]
    )
    repo = RepositoryFake([_wage(0, "900")])
    event = await run_monitoring(store, repo, USER, trigger="record_created", today=TODAY)
    assert event.alerts_created == 0 and not store.alerts


async def test_saturated_date_range_splits_and_never_reconciles_truncated_day(monkeypatch):
    monkeypatch.setattr(service, "_PAGE_SIZE", 3)
    store = InMemoryDiaryStore()
    repo = RepositoryFake([_wage(0, "1200"), _wage(1, "1200"), _wage(2, "1200")])
    event = await run_monitoring(store, repo, USER, trigger="scheduled", today=TODAY)
    assert event.alerts_created == 0 and len(repo.wage_queries) > 1
    repo.wages = [_wage(i, "1200") for i in (0, 3, 6)]
    with pytest.raises(Unavailable):
        await run_monitoring(store, repo, USER, trigger="scheduled", today=TODAY)
    assert store.events == [event]
    assert not store.alerts


async def test_aging_out_does_not_resolve_an_unchecked_historical_underpayment():
    store = InMemoryDiaryStore()
    repo = RepositoryFake([_wage(0, "900")])
    await run_monitoring(store, repo, USER, trigger="wage_entry", today=TODAY)
    (old,) = store.alerts.values()
    await run_monitoring(store, repo, USER, trigger="scheduled", today=date(2027, 1, 2))
    assert store.alerts[(USER, old.dedupe_key)].status == AlertStatus.ACTIVE
