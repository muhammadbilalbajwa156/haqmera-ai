"""Reconcile durable alerts against the current and previous Pakistan calendar months."""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from datetime import date, timedelta
from time import perf_counter
from typing import Literal
from uuid import uuid4

from haqmera.core.interfaces import Repository
from haqmera.core.phase3 import DiaryStore
from haqmera.ledger.engine import compute_ledger, proration_context_start
from haqmera.ledger.receipts import load_receipt_context
from haqmera.monitoring.detectors import detect
from haqmera.runtime.errors import Unavailable
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.common import pakistan_today, utcnow
from haqmera.schemas.diary import Alert, AlertKind, AlertStatus, DiaryRecord, MonitoringEvent

Trigger = Literal["record_created", "record_updated", "record_deleted", "wage_entry", "terms_changed", "scheduled"]
_PAGE_SIZE = 500
_ALERT_LIMIT = 3000
_LEGACY_PRIMARY = "primary-job"
_UNRESOLVED = {AlertStatus.ACTIVE, AlertStatus.READ, AlertStatus.DISMISSED}
_ALERT_METADATA = {"alert_id", "status", "created_at", "updated_at"}


async def _read_window[T](fetch: Callable[[date, date], Awaitable[list[T]]], start: date, end: date) -> list[T]:
    rows = await fetch(start, end)
    if len(rows) < _PAGE_SIZE:
        return rows
    if start == end:
        # A truncated snapshot could open a false alert or incorrectly resolve a real one.
        raise Unavailable()
    halfway = start + (end - start) // 2
    left = await _read_window(fetch, start, halfway)
    right = await _read_window(fetch, halfway + timedelta(days=1), end)
    return left + right


def _can_resolve(alert: Alert, start: date) -> bool:
    if alert.kind == AlertKind.OUTSTANDING_CARRIED:
        return True
    if alert.kind == AlertKind.MISSING_RECORDS and "payday" not in alert.params:
        return True
    return alert.period_start is not None and alert.period_start >= start


async def run_monitoring(
    store: DiaryStore,
    repo: Repository,
    user_id: str,
    *,
    trigger: Trigger,
    employment_ids: Iterable[str] | None = None,
    today: date | None = None,
) -> MonitoringEvent:
    started = perf_counter()
    today = today if today is not None else pakistan_today()
    start = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    context_start = proration_context_start(start)
    rows = await repo.list_docs(user_id, "employment", limit=20)
    jobs = sorted(
        (EmploymentProfile.model_validate(row) for row in rows if row.get("user_id") == user_id),
        key=lambda job: (job.created_at, job.employment_id),
    )
    primary = next((job.employment_id for job in jobs if job.is_primary), _LEGACY_PRIMARY)
    default_jobs = {primary, *(job.employment_id for job in jobs)}
    targets = sorted(default_jobs if employment_ids is None else set(employment_ids))
    event = MonitoringEvent(
        event_id=uuid4().hex, user_id=user_id, trigger=trigger, employment_ids=targets, model_calls=0
    )
    if targets:
        wages, unresolved = await asyncio.gather(
            _read_window(
                lambda low, high: repo.list_wage_entries(user_id, start=low, end=high, limit=_PAGE_SIZE),
                context_start,
                today,
            ),
            store.list_alerts(user_id, statuses=_UNRESOLVED, limit=_ALERT_LIMIT),
        )
        if len(unresolved) >= _ALERT_LIMIT:
            raise Unavailable()

        async def evaluate(job_id: str) -> list[Alert]:
            async def load_records(low: date, high: date) -> list[DiaryRecord]:
                return await store.list_records(user_id, employment_id=job_id, start=low, end=high, limit=_PAGE_SIZE)

            async def load_allocatable() -> list[DiaryRecord]:
                # The concrete adapter also reads payments by receipt date and overlapping coverage.
                fetch = getattr(store, "list_allocatable_records", None)
                if fetch is None:
                    return []
                return await _read_window(
                    lambda low, high: fetch(user_id, job_id, low, high, limit=_PAGE_SIZE),
                    context_start,
                    today,
                )

            terms, records, allocatable = await asyncio.gather(
                store.list_terms(user_id, job_id),
                _read_window(load_records, context_start, today),
                load_allocatable(),
            )
            records.extend(allocatable)
            receipt_rows = getattr(store, "list_receipt_records", None)
            records, entries = await load_receipt_context(
                repo,
                user_id,
                job_id,
                records,
                wages,
                context_start,
                today,
                today,
                limit=_ALERT_LIMIT,
                cash_records=(
                    (lambda day, limit: receipt_rows(user_id, job_id, day, limit=limit)) if receipt_rows else None
                ),
            )
            ledger = compute_ledger(
                user_id, job_id, start, today, terms=terms, records=records, wage_entries=entries, today=today
            )
            return detect(
                user_id, job_id, today=today, ledger=ledger, records=records, terms=terms, wage_entries=entries
            )

        batches = await asyncio.gather(*(evaluate(job_id) for job_id in targets))
        alerts = {alert.dedupe_key: alert for batch in batches for alert in batch}
        previous = {
            alert.dedupe_key: alert
            for alert in unresolved
            if alert.user_id == user_id and alert.employment_id in targets
        }
        timestamp = utcnow()
        for key, alert in alerts.items():
            old = previous.get(key)
            if old is not None and old.model_dump(exclude=_ALERT_METADATA) == alert.model_dump(exclude=_ALERT_METADATA):
                continue
            _, created = await store.upsert_alert(
                alert.model_copy(update={"created_at": timestamp, "updated_at": timestamp})
            )
            event.alerts_created += int(created)
            event.alerts_updated += int(not created)
        for key in previous.keys() - alerts.keys():
            old = previous[key]
            if _can_resolve(old, start):
                event.alerts_resolved += int(
                    await store.resolve_alert_if_unchanged(user_id, old.alert_id, old.updated_at)
                )

    event.duration_ms = (perf_counter() - started) * 1000
    await store.record_monitoring(event)
    return event
