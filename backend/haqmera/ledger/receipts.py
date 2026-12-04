"""Cross-source receipt identity and receipt-date cash."""

import asyncio
from collections import defaultdict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date
from decimal import Decimal
from itertools import batched
from zoneinfo import ZoneInfo

from haqmera.core.interfaces import Repository
from haqmera.runtime.errors import Unavailable
from haqmera.schemas.diary import DiaryRecord, LedgerFinding, PaymentType, RecordKind
from haqmera.schemas.domain import WageEntry
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID

PAKISTAN = ZoneInfo("Asia/Karachi")


def cash_date(record: DiaryRecord) -> date:
    created = record.created_at
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    return record.payment_date or record.work_date or created.astimezone(PAKISTAN).date()


async def load_receipt_context(
    repo: Repository,
    user_id: str,
    employment_id: str,
    records: Sequence[DiaryRecord],
    wages: Sequence[WageEntry],
    start: date,
    end: date,
    today: date,
    *,
    limit: int,
    cash_records: Callable[[date, int], Awaitable[list[DiaryRecord]]] | None = None,
) -> tuple[list[DiaryRecord], list[WageEntry]]:
    """Read both sources on matching receipt dates outside the earned-period window."""
    dates = {
        day
        for record in records
        if record.kind == RecordKind.PAYMENT
        and not record.separate_receipt
        and (day := cash_date(record)) <= today
        and not start <= day <= end
    }
    if len(dates) > 366:
        raise Unavailable()
    scoped_wages = {
        row.entry_id: row
        for row in wages
        if row.user_id == user_id and (row.employment_id or DEFAULT_EMPLOYMENT_ID) == employment_id
    }
    scoped_records = {row.record_id: row for row in records}
    remaining = limit
    for batch in batched(sorted(dates), 8):
        wage_reads = [repo.list_wage_entries(user_id, start=day, end=day, limit=remaining + 1) for day in batch]
        diary_reads = [cash_records(day, remaining + 1) for day in batch] if cash_records is not None else []
        pages = await asyncio.gather(*wage_reads, *diary_reads)
        remaining -= sum(map(len, pages))
        if remaining < 0:
            raise Unavailable()
        for row in (row for page in pages for row in page):
            if row.user_id != user_id or (row.employment_id or DEFAULT_EMPLOYMENT_ID) != employment_id:
                continue
            if isinstance(row, WageEntry):
                scoped_wages[row.entry_id] = row
            else:
                scoped_records[row.record_id] = row
    return list(scoped_records.values()), list(scoped_wages.values())


@dataclass(frozen=True, slots=True)
class Receipt:
    paid_on: date
    amount: Decimal
    record_ids: tuple[str, ...]
    diary: DiaryRecord | None = None
    legacy: bool = False
    under_review: bool = False
    gross_pkr: Decimal | None = None
    evidence_ids: tuple[str, ...] = ()


def reconcile_receipts(
    entries: Sequence[WageEntry], records: Sequence[DiaryRecord], today: date
) -> tuple[list[Receipt], list[LedgerFinding]]:
    """Inputs must already be scoped to one owner and job, with only active diary records."""
    entries = [entry for entry in entries if entry.work_date <= today]
    by_id = {entry.entry_id: entry for entry in entries}
    by_values: dict[tuple[date, Decimal], list[WageEntry]] = defaultdict(list)
    for entry in entries:
        by_values[entry.work_date, entry.amount_received_pkr].append(entry)
    linked: dict[str, list[DiaryRecord]] = defaultdict(list)
    receipts = []
    findings = []
    for record in records:
        if record.kind != RecordKind.PAYMENT or (paid_on := cash_date(record)) > today:
            continue
        amount = record.cash_received_pkr if record.cash_received_pkr is not None else record.amount_pkr
        assert amount is not None
        candidates = by_values.get((paid_on, amount), [])
        link = record.linked_wage_entry_id
        review_ids = set()
        if not record.separate_receipt:
            matches = [
                entry
                for entry in candidates
                if (entry.entry_id == link if link else entry.idempotency_key == record.idempotency_key)
            ]
            if len(matches) == 1:
                linked[matches[0].entry_id].append(record)
                continue
            review_ids = {entry.entry_id for entry in candidates}
            if link in by_id:
                review_ids.add(link)
            if review_ids or link:
                findings.append(
                    LedgerFinding(
                        kind="possible_duplicate",
                        date=paid_on,
                        record_ids=sorted({record.record_id, *review_ids}),
                        amount_pkr=amount,
                    )
                )
        receipts.append(
            Receipt(
                paid_on,
                amount,
                (record.record_id,),
                record,
                under_review=bool(review_ids or (link and not record.separate_receipt)),
                gross_pkr=record.amount_pkr if record.cash_received_pkr is not None else None,
                evidence_ids=tuple(sorted(set(record.evidence_ids))),
            )
        )
    for entry in entries:
        copies = linked[entry.entry_id]
        # Where available, the diary copy carries the worker's explicit earned-period allocation.
        diary = min(copies, key=lambda row: (row.covers_from is None, row.record_id), default=None)
        ids = tuple(sorted({entry.entry_id, *(row.record_id for row in copies)}))
        allocations = {
            (row.covers_from, row.covers_to)
            for row in copies
            if row.covers_from is not None
            and row.payment_type in {PaymentType.SALARY, PaymentType.PARTIAL, PaymentType.BONUS}
        }
        if len(allocations) > 1:
            findings.append(
                LedgerFinding(
                    kind="possible_duplicate",
                    date=entry.work_date,
                    record_ids=list(ids),
                    amount_pkr=entry.amount_received_pkr,
                )
            )
            receipts.extend(
                Receipt(entry.work_date, entry.amount_received_pkr, ids, row, under_review=True) for row in copies
            )
            continue
        gross = {row.amount_pkr for row in copies if row.cash_received_pkr is not None}
        evidence_ids = {identifier for row in copies for identifier in row.evidence_ids}
        receipts.append(
            Receipt(
                entry.work_date,
                entry.amount_received_pkr,
                ids,
                diary,
                legacy=True,
                gross_pkr=next(iter(gross)) if len(gross) == 1 else None,
                evidence_ids=tuple(sorted(evidence_ids)),
            )
        )
    return receipts, findings
