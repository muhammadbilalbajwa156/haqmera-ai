import asyncio
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from haqmera.api.phase3_common import job_ids
from haqmera.automation.reminders import payday_on_or_after
from haqmera.core.interfaces import Principal, Repository
from haqmera.ledger.engine import compute_ledger, pay_cycle_window
from haqmera.ledger.receipts import Receipt, reconcile_receipts
from haqmera.runtime.errors import Unavailable
from haqmera.schemas.diary import AlertStatus, DiaryRecord, EmploymentTerms, LedgerResult, RecordKind, RecordStatus
from haqmera.schemas.domain import WageEntry
from haqmera.storage.diary import DiaryRepository

_LIMIT = 250


@dataclass(slots=True)
class WageInputs:
    user_id: str
    job: str
    terms: list[EmploymentTerms]
    wages: list[WageEntry]
    records: list[DiaryRecord]

    def ledger(self, start: date, end: date, today: date) -> LedgerResult:
        return compute_ledger(
            self.user_id,
            self.job,
            start,
            end,
            terms=self.terms,
            records=self.records,
            wage_entries=self.wages,
            today=today,
        )


async def wage_terms(repo: Repository, principal: Principal, job: str) -> list[EmploymentTerms]:
    uid = principal.user_id
    return [
        term
        for term in await DiaryRepository(getattr(repo, "diary_backend", repo)).list_terms(uid, job)
        if (term.user_id, term.employment_id) == (uid, job)
    ]


def next_payday(terms: list[EmploymentTerms], today: date) -> date | None:
    return min((day for term in terms if (day := payday_on_or_after(term, today))), default=None)


async def wage_inputs(
    repo: Repository, principal: Principal, start: date, end: date, today: date, job_id: str | None
) -> WageInputs:
    uid = principal.user_id
    job, primary = await job_ids(repo, principal, job_id)
    store = DiaryRepository(getattr(repo, "diary_backend", repo))
    terms = await wage_terms(repo, principal, job)
    low, high = pay_cycle_window(start, end, terms, today)
    wages, dated, allocatable = await asyncio.gather(
        repo.list_wage_entries(uid, start=low, end=high, limit=_LIMIT + 1),
        store.list_records(uid, employment_id=job, start=low, end=high, limit=_LIMIT + 1),
        store.list_allocatable_records(uid, job, low, high, limit=_LIMIT + 1),
    )
    if max(len(wages), len(dated), len(allocatable)) > _LIMIT:
        raise Unavailable()
    return WageInputs(
        uid,
        job,
        terms,
        [item for item in wages if item.user_id == uid and (item.employment_id or primary) == job],
        list(
            {
                row.record_id: row
                for row in dated + allocatable
                if (row.user_id, row.employment_id) == (uid, job) and row.status == RecordStatus.ACTIVE
            }.values()
        ),
    )


async def last_payment(repo: Repository, principal: Principal, today: date) -> tuple[Receipt | None, bool]:
    """Return the latest receipt and whether its date has unresolved duplicates."""
    uid = principal.user_id
    job, primary = await job_ids(repo, principal, None)
    store = DiaryRepository(getattr(repo, "diary_backend", repo))
    # Try the current month first. Older receipts matter only if nothing has been paid this month.
    for start in (today.replace(day=1), None):
        wages, dated, paid = await asyncio.gather(
            repo.list_wage_entries(uid, start=start, end=today, limit=_LIMIT + 1),
            store.list_records(uid, employment_id=job, start=start, kinds={RecordKind.PAYMENT}, limit=_LIMIT + 1),
            store.list_allocatable_records(uid, job, start, today, limit=_LIMIT + 1, include_coverage=False)
            if start
            else asyncio.sleep(0, result=[]),
        )
        if max(len(wages), len(dated), len(paid)) > _LIMIT:
            raise Unavailable()
        owned_wages = [row for row in wages if row.user_id == uid and (row.employment_id or primary) == job]
        owned_records = {
            row.record_id: row
            for row in dated + paid
            if (row.user_id, row.employment_id) == (uid, job) and row.status == RecordStatus.ACTIVE
        }
        receipts, findings = reconcile_receipts(owned_wages, list(owned_records.values()), today)
        timestamps = {row.entry_id: row.created_at for row in owned_wages} | {
            key: row.created_at for key, row in owned_records.items()
        }
        latest = max(
            (row for row in receipts if start is None or row.paid_on >= start),
            key=lambda row: (row.paid_on, max(timestamps[key].timestamp() for key in row.record_ids), row.record_ids),
            default=None,
        )
        if latest is not None:
            return latest, any(item.date == latest.paid_on for item in findings)
    return None, False


async def briefing_facts(repo: Repository, principal: Principal, today: date) -> dict:
    """The read-only facts shared in a voice briefing. Use the greeting's receipt reconciliation and payday rules."""
    uid = principal.user_id
    start = today.replace(day=1)
    inputs, pending, alerts = await asyncio.gather(
        wage_inputs(repo, principal, start, today, today, None),
        repo.list_pending_confirmations(uid),
        DiaryRepository(getattr(repo, "diary_backend", repo)).list_alerts(uid, statuses={AlertStatus.ACTIVE}, limit=20),
    )
    receipts, findings = reconcile_receipts(inputs.wages, inputs.records, today)
    month = [item for item in receipts if start <= item.paid_on <= today]
    today_receipts = [item for item in month if item.paid_on == today]
    facts = {"scope": "primary_job", "pending_confirmations": sum(p.user_id == uid for p in pending)}
    if today_receipts and not any(item.date == today for item in findings):
        facts["today_total_pkr"] = str(sum((item.amount for item in today_receipts), Decimal(0)))
    if month and not any(start <= item.date <= today for item in findings):
        facts["month_total_pkr"] = str(sum((item.amount for item in month), Decimal(0)))
        facts["records_this_month"] = len(month)
    if any(start <= item.date <= today for item in findings):
        facts["receipts_need_review"] = True
    if (ledger := inputs.ledger(start, today, today)).outstanding_pkr is not None and ledger.record_ids:
        facts["month_outstanding_pkr"] = str(ledger.outstanding_pkr)
    if payday := next_payday(inputs.terms, today):
        facts["next_payday"] = payday.isoformat()
    if alert := next(
        (
            row
            for row in alerts
            if row.user_id == uid and row.employment_id == inputs.job and row.status == AlertStatus.ACTIVE
        ),
        None,
    ):
        facts["active_alert"] = alert.kind.value
    return facts
