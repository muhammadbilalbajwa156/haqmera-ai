"""Durable Pakistan-time reminder scheduling. Occurrences are claimed by the scheduler's store."""

from __future__ import annotations

from calendar import monthrange
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from zoneinfo import ZoneInfo

from haqmera.automation.case_reminders import CASE_REMINDER_COPY, dispatch_case_reminder
from haqmera.core.interfaces import Principal, Repository
from haqmera.core.phase3 import DiaryStore
from haqmera.schemas.assistant import Weekday
from haqmera.schemas.diary import (
    AlertKind,
    AlertStatus,
    EmploymentTerms,
    Notification,
    RecordKind,
    Reminder,
    ReminderKind,
)
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID

KARACHI = ZoneInfo("Asia/Karachi")
_WEEKDAYS = tuple(Weekday)
_RECORD_KINDS = frozenset(set(RecordKind) - {RecordKind.NOTE})
_ALERTS_FOR_REMINDERS = {
    ReminderKind.MISSING_RECORDS: {AlertKind.MISSING_RECORDS},
    ReminderKind.SALARY_OVERDUE: {AlertKind.MISSING_SALARY},
    ReminderKind.PAYMENT_FOLLOWUP: {
        AlertKind.MISSING_SALARY,
        AlertKind.UNDERPAYMENT,
        AlertKind.CONSECUTIVE_UNDERPAYMENT,
        AlertKind.OUTSTANDING_CARRIED,
        AlertKind.REPEATED_PARTIAL,
    },
}


def _next_month(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1)


def _month_day(day: date, target: int) -> date:
    return day.replace(day=min(target, monthrange(day.year, day.month)[1]))


def _weekday_on_or_after(day: date, weekday: str) -> date:
    return day + timedelta(days=(_WEEKDAYS.index(Weekday(weekday)) - day.weekday()) % 7)


def next_occurrence(reminder: Reminder, after_utc: datetime) -> datetime:
    """Return the first occurrence strictly after the supplied instant, as an aware UTC timestamp."""
    if after_utc.tzinfo is None or reminder.local_time.tzinfo is not None:
        raise ValueError("an aware instant and a naive local time are required")
    local = after_utc.astimezone(KARACHI)
    day = local.date()
    if reminder.day_of_month is not None or reminder.kind == ReminderKind.MONTHLY_SUMMARY:
        target = reminder.day_of_month or 31
        candidate = _month_day(day, target)
        if datetime.combine(candidate, reminder.local_time, KARACHI) <= local:
            candidate = _month_day(_next_month(day), target)
    elif reminder.weekday is not None or reminder.kind == ReminderKind.WEEKLY_SUMMARY:
        candidate = _weekday_on_or_after(day, reminder.weekday or Weekday.SUNDAY)
        if datetime.combine(candidate, reminder.local_time, KARACHI) <= local:
            candidate += timedelta(days=7)
    else:
        candidate = day if local.time() < reminder.local_time else day + timedelta(days=1)
    return datetime.combine(candidate, reminder.local_time, KARACHI).astimezone(UTC)


def payday_on_or_after(terms: EmploymentTerms, day: date) -> date | None:
    day = max(day, terms.effective_from)
    if terms.payday_day_of_month is not None:
        target = terms.payday_day_of_month
        payday = _month_day(day, target)
        if payday < day:
            payday = _month_day(_next_month(day), target)
    elif terms.payday_weekday in _WEEKDAYS:
        payday = _weekday_on_or_after(day, terms.payday_weekday)
    else:
        return None
    return payday if terms.effective_to is None or payday < terms.effective_to else None


async def _has_records(store: DiaryStore, repo: Repository, reminder: Reminder, start: date, end: date) -> bool:
    records = await store.list_records(
        reminder.user_id,
        employment_id=reminder.employment_id,
        start=start,
        end=end,
        kinds=set(_RECORD_KINDS),
        limit=1,
    )
    if records:
        return True
    if reminder.employment_id is not None:
        wages = await repo.list_wage_entries(reminder.user_id, start=start, end=end, limit=100)
        return any(
            row.user_id == reminder.user_id and (row.employment_id or DEFAULT_EMPLOYMENT_ID) == reminder.employment_id
            for row in wages
        )
    return bool(await repo.list_wage_entries(reminder.user_id, start=start, end=end, limit=1))


async def _relevant(store: DiaryStore, repo: Repository, reminder: Reminder, day: date, today: date) -> bool:
    kind = reminder.kind
    if kind == ReminderKind.DAILY_RECORD:
        return day == today and not await _has_records(store, repo, reminder, day, day)
    if kind == ReminderKind.WEEKLY_SUMMARY:
        return await _has_records(store, repo, reminder, day - timedelta(days=6), day)
    if kind == ReminderKind.MONTHLY_SUMMARY:
        return await _has_records(store, repo, reminder, day.replace(day=1), day)
    if kind == ReminderKind.SALARY_UPCOMING:
        from haqmera.assistant.employment import list_employment

        jobs = await list_employment(repo, Principal(reminder.user_id, "scheduler"))
        for job in jobs:
            if job.user_id != reminder.user_id or job.status != "active":
                continue
            if reminder.employment_id is not None and job.employment_id != reminder.employment_id:
                continue
            terms = await store.list_terms(reminder.user_id, job.employment_id)
            if any(
                today <= payday <= today + timedelta(days=1)
                for term in terms
                if (payday := payday_on_or_after(term, today)) is not None
            ):
                return True
        return False
    alerts = await store.list_alerts(reminder.user_id, statuses={AlertStatus.ACTIVE, AlertStatus.READ})
    return any(
        alert.user_id == reminder.user_id
        and alert.kind in _ALERTS_FOR_REMINDERS[kind]
        and (reminder.employment_id is None or alert.employment_id == reminder.employment_id)
        for alert in alerts
    )


async def run_due_reminders(
    store: DiaryStore, repo: Repository, now_utc: datetime, *, limit: int = 200
) -> dict[str, int]:
    if now_utc.tzinfo is None:
        raise ValueError("an aware scheduler instant is required")
    counts = {"due": 0, "claimed": 0, "notified": 0, "skipped": 0, "failed": 0}
    today = now_utc.astimezone(KARACHI).date()
    for reminder in await store.list_due_reminders(now_utc, limit=limit):
        counts["due"] += 1
        if not reminder.enabled or reminder.next_run_at > now_utc:
            counts["skipped"] += 1
            continue
        try:
            occurrence = reminder.next_run_at.astimezone(KARACHI).date()
            key = f"{reminder.reminder_id}:{occurrence.isoformat()}"
            next_run_at = next_occurrence(reminder, now_utc)
            if reminder.kind in CASE_REMINDER_COPY:
                outcome = await dispatch_case_reminder(repo, reminder, now_utc, next_run_at)
                counts["claimed"] += int(outcome in {"notified", "retired"})
                counts["notified" if outcome == "notified" else "skipped"] += 1
                continue
            if not await _relevant(store, repo, reminder, occurrence, today):
                counts["claimed"] += int(await store.claim_reminder_run(reminder, key, next_run_at))
                counts["skipped"] += 1
                continue
            if await store.claim_and_notify(
                reminder,
                key,
                next_run_at,
                Notification(
                    notification_id=sha256(f"{reminder.user_id}:{key}".encode()).hexdigest(),
                    user_id=reminder.user_id,
                    source="reminder",
                    source_id=reminder.reminder_id,
                    delivery_key=key,
                    message_key=reminder.kind.value,
                    created_at=now_utc,
                ),
            ):
                counts["claimed"] += 1
                counts["notified"] += 1
            else:
                counts["skipped"] += 1
        except Exception:
            # Each reminder is independent. Scheduler counters carry no worker data or raw errors.
            counts["failed"] += 1
    return counts


async def ensure_default_reminders(store: DiaryStore, user_id: str, now_utc: datetime) -> None:
    """Initialize defaults once, preserving custom and disabled settings on later visits."""
    existing = {reminder.kind for reminder in await store.list_reminders(user_id)}
    for kind in (ReminderKind.DAILY_RECORD, ReminderKind.MONTHLY_SUMMARY):
        if kind in existing:
            continue
        reminder = Reminder(
            reminder_id=f"default-{kind.value}",
            user_id=user_id,
            kind=kind,
            local_time=time(20),
            next_run_at=now_utc,
            created_at=now_utc,
            updated_at=now_utc,
        )
        reminder.next_run_at = next_occurrence(reminder, now_utc)
        await store.create_reminder_if_absent(reminder)
