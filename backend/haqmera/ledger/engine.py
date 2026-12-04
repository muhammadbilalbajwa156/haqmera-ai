"""Calculate a contractual wage ledger for one employment and Pakistan date range."""

from calendar import monthrange
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

from haqmera.ledger.receipts import PAKISTAN, reconcile_receipts
from haqmera.ledger.receipts import cash_date as cash_date
from haqmera.schemas.diary import (
    CalculationStatus,
    DiaryRecord,
    EmploymentTerms,
    LedgerDay,
    LedgerFinding,
    LedgerResult,
    PayArrangement,
    PayCalculation,
    PaymentType,
    ReceiptAllocation,
    RecordKind,
    RecordStatus,
)
from haqmera.schemas.domain import WageEntry
from haqmera.tools.wage_calculator import round_money, wage_difference

ZERO = Decimal("0.00")
CENT = Decimal("0.01")
PERIOD_PAYMENTS = {PaymentType.SALARY, PaymentType.PARTIAL, PaymentType.BONUS}
PERIODIC_ARRANGEMENTS = {PayArrangement.WEEKLY, PayArrangement.MONTHLY}


def calendar_days(start: date, end: date) -> Iterator[date]:
    for offset in range((end - start).days + 1):
        yield start + timedelta(days=offset)


def as_of(day: date) -> datetime:
    return datetime.combine(day, time.min, PAKISTAN).astimezone(UTC)


def resolve_terms(terms: Iterable[EmploymentTerms], day: date) -> EmploymentTerms | None:
    return max(
        (
            term
            for term in terms
            if term.effective_from <= day and (term.effective_to is None or day < term.effective_to)
        ),
        key=lambda term: (term.effective_from, term.created_at, term.terms_id),
        default=None,
    )


def active_records(records: Iterable[DiaryRecord], user_id: str, employment_id: str) -> list[DiaryRecord]:
    latest: dict[str, DiaryRecord] = {}
    for record in records:
        if (record.user_id, record.employment_id) == (user_id, employment_id):
            previous = latest.get(record.record_id)
            if previous is None or (record.version, record.updated_at) > (previous.version, previous.updated_at):
                latest[record.record_id] = record
    return [record for _, record in sorted(latest.items()) if record.status == RecordStatus.ACTIVE]


def job_terms(terms: Iterable[EmploymentTerms], user_id: str, employment_id: str) -> list[EmploymentTerms]:
    return [term for term in terms if (term.user_id, term.employment_id) == (user_id, employment_id)]


def job_wages(wage_entries: Iterable[WageEntry], user_id: str, employment_id: str) -> list[WageEntry]:
    # The caller must route unassigned legacy wages to the verified primary job.
    entries = {
        entry.entry_id: entry
        for entry in wage_entries
        if entry.user_id == user_id and entry.employment_id in (None, employment_id)
    }
    return [entries[key] for key in sorted(entries)]


def balances(
    expected: Decimal | None, received: Decimal, advances: Decimal
) -> tuple[Decimal, Decimal | None, Decimal | None]:
    if expected is None:
        return ZERO, None, None
    applied = min(advances, max(expected - received, ZERO))
    return applied, max(expected - received - applied, ZERO), max(received - expected, ZERO)


@dataclass(slots=True)
class _Activity:
    attendance: bool | None = None
    hours: Decimal | None = None
    overtime_snapshot: Decimal | None = None
    overtime_entries: Decimal | None = None
    paid: Decimal = ZERO
    advanced: Decimal = ZERO
    linked_advance: Decimal = ZERO
    unlinked_advance: Decimal = ZERO
    authorized: Decimal = ZERO
    deducted: Decimal = ZERO
    unexplained: Decimal = ZERO
    record_ids: set[str] = field(default_factory=set)
    lines: list[str] = field(default_factory=list)

    @property
    def overtime(self) -> Decimal | None:
        if self.overtime_snapshot is None and self.overtime_entries is None:
            return None
        return max(self.overtime_snapshot or ZERO, self.overtime_entries or ZERO)

    def work(self, hours: Decimal | None) -> None:
        self.attendance = True
        if hours is not None:
            self.hours = max(self.hours or ZERO, hours)


def _attendance(
    records: Sequence[DiaryRecord], entries: Sequence[WageEntry], start: date, end: date
) -> dict[date, _Activity]:
    activity = {day: _Activity() for day in calendar_days(start, end)}
    for record in records:
        day = cash_date(record) if record.kind == RecordKind.NOTE and record.work_date is None else record.work_date
        if day not in activity or record.kind in (RecordKind.PAYMENT, RecordKind.ADVANCE, RecordKind.DEDUCTION):
            continue
        item = activity[day]
        if record.kind in (RecordKind.WORK_DAY, RecordKind.OVERTIME):
            item.work(record.hours_worked)
            if record.kind == RecordKind.OVERTIME:
                item.overtime_entries = (item.overtime_entries or ZERO) + record.overtime_hours
            elif record.overtime_hours is not None:
                item.overtime_snapshot = max(item.overtime_snapshot or ZERO, record.overtime_hours)
        elif record.kind in (RecordKind.HOLIDAY, RecordKind.ABSENCE) and item.attendance is None:
            item.attendance = False
        item.record_ids.add(record.record_id)
        item.lines.append(f"{day}: {record.kind.value} [{record.record_id}]")
    for entry in entries:
        if entry.work_date in activity:
            item = activity[entry.work_date]
            item.work(entry.hours_worked)
            item.record_ids.add(entry.entry_id)
    return activity


def _portion(amount: Decimal, index: int, count: int) -> Decimal:
    # Split minor units, assigning indivisible cents to the earliest dates.
    cents, remainder = divmod(int(amount / CENT), count)
    return Decimal(cents + (index < remainder)) * CENT


def _payments(
    records: Sequence[DiaryRecord], entries: Sequence[WageEntry], activity: dict[date, _Activity], today: date
) -> tuple[list[LedgerFinding], list[ReceiptAllocation]]:
    receipts, findings = reconcile_receipts(entries, records, today)
    allocations = []
    for receipt in receipts:
        record = receipt.diary
        if receipt.legacy and record is not None and record.covers_from is None:
            record = None
        shares = list(_payment_shares(receipt.amount, receipt.paid_on, record, activity))
        if shares and not receipt.under_review:
            first = record.covers_from if record and record.payment_type in PERIOD_PAYMENTS else None
            last = record.covers_to if first else None
            allocations.append(
                ReceiptAllocation(
                    record_ids=list(receipt.record_ids),
                    evidence_ids=list(receipt.evidence_ids),
                    paid_on=receipt.paid_on,
                    earned_start=first or shares[0][0],
                    earned_end=last or shares[-1][0],
                    gross_pkr=receipt.gross_pkr,
                    cash_pkr=receipt.amount,
                    allocated_cash_pkr=sum((share for _, share, _ in shares), ZERO),
                )
            )
        for day, share, detail in shares:
            item = activity[day]
            item.record_ids.update(receipt.record_ids)
            ids = ", ".join(receipt.record_ids)
            if receipt.under_review:
                item.lines.append(f"{day}: potential duplicate held for review [{ids}]")
                continue
            item.paid += share
            item.lines.append(f"{day}: {detail} +{share:.2f} [{ids}]")
            if len(receipt.record_ids) > 1:
                item.lines.append(f"{day}: linked payment already included [{ids}]")
        if (
            record is not None
            and record.payment_type in PERIOD_PAYMENTS
            and record.covers_from is None
            and receipt.paid_on in activity
            and not receipt.under_review
        ):
            findings.append(
                LedgerFinding(
                    kind="payment_coverage",
                    date=receipt.paid_on,
                    record_ids=[record.record_id],
                    amount_pkr=receipt.amount,
                )
            )
    for record in records:
        if record.amount_pkr is None or cash_date(record) > today:
            continue
        amount = record.amount_pkr
        if record.kind == RecordKind.DEDUCTION and record.work_date in activity:
            item = activity[record.work_date]
            item.deducted += amount
            if record.deduction_authorized:
                item.authorized += amount
            if record.deduction_reason is None and not record.deduction_authorized:
                item.unexplained += amount
            item.record_ids.add(record.record_id)
            item.lines.append(f"{record.work_date}: withheld {amount:.2f} [{record.record_id}]")
        elif record.kind == RecordKind.ADVANCE:
            paid_on = cash_date(record)
            if paid_on in activity:
                activity[paid_on].advanced += amount
                activity[paid_on].record_ids.add(record.record_id)
                activity[paid_on].lines.append(f"{paid_on}: advance received +{amount:.2f} [{record.record_id}]")
            offset_on = record.work_date or paid_on
            if offset_on in activity:
                item = activity[offset_on]
                if record.work_date is None:
                    item.unlinked_advance += amount
                else:
                    item.linked_advance += amount
                    item.lines.append(f"{offset_on}: linked advance {amount:.2f} [{record.record_id}]")
                item.record_ids.add(record.record_id)
    ids = {record_id for item in activity.values() for record_id in item.record_ids}
    findings = sorted(
        (finding for finding in findings if ids.intersection(finding.record_ids)),
        key=lambda finding: (finding.date, finding.kind, finding.record_ids),
    )
    # A legacy credit can still be counted provisionally by the ledger when a possible
    # duplicate is held. Neither identity can substantiate a document comparison yet.
    review_ids = {
        identifier for finding in findings if finding.kind == "possible_duplicate" for identifier in finding.record_ids
    }
    return findings, sorted(
        (receipt for receipt in allocations if not review_ids.intersection(receipt.record_ids)),
        key=lambda receipt: (receipt.paid_on, receipt.record_ids),
    )


def _payment_shares(
    amount: Decimal,
    paid_on: date,
    record: DiaryRecord | None,
    activity: dict[date, _Activity],
) -> Iterator[tuple[date, Decimal, str]]:
    if record and record.payment_type in PERIOD_PAYMENTS and record.covers_from and record.covers_to:
        first, last = record.covers_from, record.covers_to
        count = (last - first).days + 1
        for day in activity:
            if first <= day <= last:
                yield day, _portion(amount, (day - first).days, count), f"{record.payment_type} {amount:.2f} ÷ {count}"
        return
    day = record.work_date or paid_on if record and record.payment_type not in PERIOD_PAYMENTS else paid_on
    if day in activity:
        yield day, amount, "wage payment" if record is None else (record.payment_type or PaymentType.WAGE).value


def pay_period_start(day: date, arrangement: PayArrangement) -> date:
    if arrangement == PayArrangement.WEEKLY:
        return day - timedelta(days=day.weekday())
    if arrangement == PayArrangement.MONTHLY:
        return day.replace(day=1)
    return day


def proration_context_start(start: date) -> date:
    return min(start.replace(day=1), pay_period_start(start, PayArrangement.WEEKLY))


def pay_cycle_window(start: date, end: date, terms: Sequence[EmploymentTerms], today: date) -> tuple[date, date]:
    """Return the read window for the pay cycles intersecting the displayed dates."""
    first, last = start, end
    for term in terms:
        if term.arrangement not in PERIODIC_ARRANGEMENTS:
            continue
        low = max(start, term.effective_from)
        high = min(end, term.effective_to - timedelta(days=1)) if term.effective_to else end
        if low > high:
            continue
        first = min(first, pay_period_start(low, term.arrangement))
        cycle_end = (
            high + timedelta(days=6 - high.weekday())
            if term.arrangement == PayArrangement.WEEKLY
            else high.replace(day=monthrange(high.year, high.month)[1])
        )
        last = max(last, cycle_end)
    return first, min(last, today)


def _work_indices(
    activity: dict[date, _Activity], terms: Sequence[EmploymentTerms]
) -> Iterator[tuple[date, _Activity, EmploymentTerms | None, int]]:
    counters: dict[tuple[str, date], int] = defaultdict(int)
    for day, item in activity.items():
        term = resolve_terms(terms, day)
        if term is not None and item.attendance and term.arrangement in PERIODIC_ARRANGEMENTS:
            key = (term.terms_id, pay_period_start(day, term.arrangement))
            index = counters[key]
            counters[key] += 1
        else:
            index = 0
        yield day, item, term, index


def _expected(
    day: date,
    item: _Activity,
    term: EmploymentTerms | None,
    index: int,
    regular_hours: Decimal | None,
) -> tuple[Decimal | None, PayCalculation | None, str, set[str]]:
    if not item.attendance:
        return ZERO, None, "no recorded work", set()
    if term is None:
        return None, None, "missing terms", {f"terms:{day}"}
    missing: set[str] = set()
    rate = term.rate_pkr
    standard = term.standard_hours_per_day
    multiplier = term.overtime_multiplier
    divisor = None
    unrounded_regular = rate
    formula = f"daily rate {rate:.2f}"
    if item.overtime is not None and item.overtime > (item.hours if item.hours is not None else 24):
        missing.add("overtime_exceeds_total")
    match term.arrangement:
        case PayArrangement.HOURLY:
            if regular_hours is None:
                missing.add("hours_worked")
            else:
                unrounded_regular = rate * regular_hours
                formula = f"hourly rate {rate:.2f} × {regular_hours} hours"
        case PayArrangement.WEEKLY | PayArrangement.MONTHLY:
            weekly = term.arrangement == PayArrangement.WEEKLY
            divisor = term.working_days_per_week if weekly else term.working_days_per_month
            if divisor is None:
                missing.add("working_days_per_week" if weekly else "working_days_per_month")
            else:
                unrounded_regular = rate / divisor
                formula = f"{term.arrangement} rate {rate:.2f} ÷ {divisor} days"
        case PayArrangement.PIECE_RATE:
            missing.add("piece_rate_unsupported")

    unrounded_overtime = ZERO
    if item.overtime:
        if multiplier is None or term.overtime_rule_source != "worker_contract":
            missing.add("overtime_multiplier")
        if term.arrangement != PayArrangement.HOURLY and standard is None:
            missing.add("standard_hours_per_day")
        if not missing:
            assert multiplier is not None
            if term.arrangement == PayArrangement.HOURLY:
                hourly, basis = rate, f"{rate:.2f} per hour"
            else:
                assert standard is not None
                hourly = unrounded_regular / standard
                basis = f"({unrounded_regular} per day ÷ {standard} standard hours)"
            unrounded_overtime = item.overtime * hourly * multiplier
            formula += f" + {item.overtime} overtime hours × {basis} × {multiplier}"
    if missing:
        return None, None, f"missing {', '.join(sorted(missing))}", missing
    regular = _portion(rate, index % divisor, divisor) if divisor else round_money(unrounded_regular)
    expected = (
        regular + round_money(unrounded_overtime) if divisor else round_money(unrounded_regular + unrounded_overtime)
    )
    calculation = PayCalculation(
        arrangement=term.arrangement,
        rate_pkr=rate,
        regular_pkr=regular,
        divisor=divisor,
        standard_hours=standard,
        overtime_multiplier=multiplier,
        overtime_pkr=expected - regular,
    )
    return expected, calculation, formula, missing


def period_balances(
    days: Sequence[LedgerDay], expected: Decimal | None, received: Decimal
) -> tuple[Decimal, Decimal, Decimal | None, Decimal | None]:
    if expected is None:
        return ZERO, ZERO, None, None
    authorized = min(sum((day.authorized_deduction_pkr for day in days), ZERO), max(expected - received, ZERO))
    eligible = sum((day.advance_offset_pkr + day.unlinked_advance_pkr for day in days), ZERO)
    applied, outstanding, _ = balances(expected, received + authorized, eligible)
    return authorized, applied, outstanding, max(received - expected, ZERO)


def period_expected(days: Sequence[LedgerDay], *, ambiguous: bool = False) -> Decimal | None:
    if ambiguous or any(day.expected_pkr is None for day in days):
        return None
    if missing_attendance(days):
        return None
    return sum((day.expected_pkr or ZERO for day in days), ZERO)


def missing_attendance(days: Sequence[LedgerDay]) -> bool:
    return not any(day.worked for day in days) and any(
        day.received_pkr or day.deducted_pkr or day.advance_received_pkr for day in days
    )


def compute_ledger(
    user_id: str,
    employment_id: str,
    start: date,
    end: date,
    *,
    terms: Iterable[EmploymentTerms],
    records: Iterable[DiaryRecord],
    wage_entries: Iterable[WageEntry],
    today: date,
) -> LedgerResult:
    if start > end:
        raise ValueError("ledger start must be on or before end")
    terms = job_terms(terms, user_id, employment_id)
    records = active_records(records, user_id, employment_id)
    entries = job_wages(wage_entries, user_id, employment_id)
    history = _attendance(records, entries, proration_context_start(start), min(end, today))
    activity = {day: item for day, item in history.items() if day >= start}
    findings, receipt_allocations = _payments(records, entries, activity, today)
    indexed = {day: (term, index) for day, _, term, index in _work_indices(history, terms) if day >= start}

    days, breakdown, missing = [], [], set()
    for day in calendar_days(start, end):
        item = activity[day] if day in activity else _Activity()
        term, index = indexed.get(day, (None, 0))
        regular_hours = item.hours
        if item.hours is not None and item.overtime is not None:
            regular_hours = item.hours - item.overtime if item.overtime <= item.hours else None
        expected, calculation, formula, gaps = _expected(day, item, term, index, regular_hours)
        received = round_money(item.paid)
        gap = max((expected or ZERO) - received, ZERO)
        authorized = min(item.authorized, gap)
        days.append(
            LedgerDay(
                work_date=day,
                worked=item.attendance,
                hours=item.hours,
                regular_hours=regular_hours,
                overtime_hours=item.overtime,
                expected_pkr=expected,
                received_pkr=received,
                deducted_pkr=round_money(item.deducted),
                authorized_deduction_pkr=authorized,
                advance_received_pkr=item.advanced,
                advance_offset_pkr=min(item.linked_advance, gap - authorized),
                unlinked_advance_pkr=item.unlinked_advance,
                difference_pkr=wage_difference(received, expected),
                terms_id=term.terms_id if term else None,
                record_ids=sorted(item.record_ids),
                calculation=calculation,
            )
        )
        missing.update(gaps)
        breakdown.extend(item.lines)
        if item.record_ids:
            expected_text = f" = {expected:.2f}" if expected is not None else ""
            breakdown.append(f"{day}: expected {formula}{expected_text}; cash received {received:.2f}")

    ambiguous = any(finding.kind == "possible_duplicate" for finding in findings)
    if ambiguous:
        missing.add("possible_duplicate")
    received = sum((day.received_pkr for day in days), ZERO)
    if missing_attendance(days):
        missing.add("attendance")
    expected_total = period_expected(days, ambiguous=ambiguous)
    advances = round_money(sum((item.advanced for item in activity.values()), ZERO))
    authorized, applied, outstanding, overpaid = period_balances(days, expected_total, received)
    if expected_total is not None:
        breakdown.append(
            f"Outstanding: max({expected_total:.2f} − {received:.2f} − {authorized:.2f} − {applied:.2f}, 0)"
            f" = {outstanding:.2f}"
        )
    return LedgerResult(
        user_id=user_id,
        employment_id=employment_id,
        period_start=start,
        period_end=end,
        status=CalculationStatus.INCOMPLETE if missing else CalculationStatus.COMPLETE,
        missing_inputs=sorted(missing),
        days=days,
        expected_pkr=expected_total,
        received_pkr=received,
        advances_pkr=advances,
        deductions_pkr=sum((day.deducted_pkr for day in days), ZERO),
        authorized_deductions_applied_pkr=authorized,
        unexplained_deductions_pkr=round_money(sum((item.unexplained for item in activity.values()), ZERO)),
        advances_applied_pkr=applied,
        outstanding_pkr=outstanding,
        overpaid_pkr=overpaid,
        days_worked=sum(day.worked is True for day in days),
        hours_worked=sum((day.hours or ZERO for day in days), ZERO),
        overtime_hours=sum((day.overtime_hours or ZERO for day in days), ZERO),
        record_ids=sorted({record_id for day in days for record_id in day.record_ids}),
        breakdown=breakdown,
        findings=findings,
        receipt_allocations=receipt_allocations,
        computed_at=as_of(today),
    )


def day_shortfalls(
    days: Sequence[LedgerDay],
    records: Sequence[DiaryRecord],
    terms: Sequence[EmploymentTerms],
    entries: Sequence[WageEntry],
    *,
    today: date,
) -> dict[date, Decimal]:
    """Find day-specific shortfalls after authorized deductions and advance offsets."""
    if not days:
        return {}
    date_payments = {entry.work_date for entry in entries}
    periodic = {term.terms_id for term in terms if term.arrangement in PERIODIC_ARRANGEMENTS}
    for record in records:
        if (
            record.kind == RecordKind.PAYMENT
            and record.payment_type not in PERIOD_PAYMENTS
            and cash_date(record) <= today
        ):
            date_payments.add(record.work_date or cash_date(record))

    advances = sum((day.unlinked_advance_pkr for day in days), ZERO)
    shortfalls = {}
    for day in days:
        if (
            not day.worked
            or day.expected_pkr is None
            or (day.terms_id in periodic and day.work_date not in date_payments)
        ):
            continue
        gap = max(day.expected_pkr - day.received_pkr - day.authorized_deduction_pkr - day.advance_offset_pkr, ZERO)
        applied = min(advances, gap)
        advances -= applied
        if gap > applied:
            shortfalls[day.work_date] = gap - applied
    return shortfalls
