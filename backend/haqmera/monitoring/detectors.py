"""Find wage discrepancies using confirmed records and worker-supplied terms."""

from calendar import monthrange
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from itertools import groupby
from typing import Literal

from haqmera.ledger.engine import (
    ZERO,
    active_records,
    as_of,
    calendar_days,
    cash_date,
    compute_ledger,
    day_shortfalls,
    job_terms,
    job_wages,
    pay_period_start,
    resolve_terms,
)
from haqmera.ledger.receipts import Receipt, reconcile_receipts
from haqmera.schemas.assistant import Weekday
from haqmera.schemas.diary import (
    Alert,
    AlertKind,
    AlertSeverity,
    DiaryRecord,
    EmploymentTerms,
    LedgerDay,
    LedgerResult,
    PayArrangement,
    PaymentType,
    RecordKind,
)
from haqmera.schemas.domain import WageEntry

WEEKDAYS = tuple(Weekday)
_ONE_DAY = timedelta(days=1)
Classification = Literal["contractual_shortfall", "record_gap", "information"]


def _alert(
    ledger: LedgerResult,
    kind: AlertKind,
    start: date,
    end: date,
    today: date,
    *,
    amount: Decimal | None = None,
    evidence: Iterable[str] = (),
    classification: Classification = "contractual_shortfall",
    severity: AlertSeverity = AlertSeverity.WARNING,
    params: dict[str, str] | None = None,
    occurrence: date | None = None,
) -> Alert:
    period = start.isoformat() if start == end or kind == AlertKind.CONSECUTIVE_UNDERPAYMENT else f"{start}..{end}"
    key = f"{kind.value}:{ledger.employment_id}:{period}"
    if occurrence is not None:
        key += f":{occurrence}"
    identifier = sha256(f"{ledger.user_id}\0{key}".encode()).hexdigest()[:32]
    values = {"start": start.isoformat(), "end": end.isoformat(), "date": start.isoformat()}
    if amount is not None:
        values["amount"] = f"{amount:,.2f}"
    values.update(params or {})
    return Alert(
        alert_id=identifier,
        user_id=ledger.user_id,
        employment_id=ledger.employment_id,
        dedupe_key=key,
        kind=kind,
        severity=severity,
        classification=classification,
        period_start=start,
        period_end=end,
        amount_pkr=amount,
        record_ids=sorted(set(evidence))[:200],
        message_key=kind.value,
        params=values,
        created_at=as_of(today),
        updated_at=as_of(today),
    )


def _monthly(day: date) -> tuple[date, date]:
    return day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1])


def _weekly(day: date) -> tuple[date, date]:
    monday = pay_period_start(day, PayArrangement.WEEKLY)
    return monday, monday + timedelta(days=6)


def _period(day: date, term: EmploymentTerms | None) -> tuple[date, date]:
    return _weekly(day) if term and term.arrangement == PayArrangement.WEEKLY else _monthly(day)


def _payday(day: date, term: EmploymentTerms) -> bool:
    if term.arrangement == PayArrangement.MONTHLY and term.payday_day_of_month is not None:
        return day.day == min(term.payday_day_of_month, monthrange(day.year, day.month)[1])
    return term.arrangement == PayArrangement.WEEKLY and WEEKDAYS[day.weekday()] == term.payday_weekday


def _active_dates(records: list[DiaryRecord], entries: list[WageEntry], today: date) -> set[date]:
    days = {entry.work_date for entry in entries if entry.work_date <= today}
    for record in records:
        paid_on = cash_date(record)
        if paid_on <= today:
            days.add(record.work_date or paid_on)
            if record.kind in (RecordKind.PAYMENT, RecordKind.ADVANCE):
                days.add(paid_on)
    return days


def _gaps(days: Iterable[date], recorded: set[date], terms_by_day: dict[date, EmploymentTerms | None]) -> list[date]:
    return [
        day
        for day in days
        if day not in recorded
        and (term := terms_by_day.get(day)) is not None
        and WEEKDAYS[day.weekday()] not in term.weekly_holidays
    ]


def _covers(record: DiaryRecord, start: date, end: date, today: date) -> bool:
    if record.kind != RecordKind.PAYMENT or record.payment_type == PaymentType.BONUS or cash_date(record) > today:
        return False
    if record.payment_type in (PaymentType.SALARY, PaymentType.PARTIAL) and record.covers_from and record.covers_to:
        return record.covers_from <= end and record.covers_to >= start
    if record.payment_type not in (PaymentType.SALARY, PaymentType.PARTIAL):
        return start <= (record.work_date or cash_date(record)) <= end
    return start <= cash_date(record) <= end


def _payday_alerts(
    ledger: LedgerResult,
    records: list[DiaryRecord],
    entries: list[WageEntry],
    terms_by_day: dict[date, EmploymentTerms | None],
    terms: list[EmploymentTerms],
    today: date,
) -> list[Alert]:
    paydays = {}
    for payday, term in terms_by_day.items():
        if term is not None and _payday(payday, term):
            paydays[_period(payday, term)] = (payday, term)

    alerts = []
    attendance = {day.work_date for day in ledger.days if day.worked is not None}
    for (start, end), (payday, term) in paydays.items():
        if (today - payday).days <= term.grace_days:
            continue
        first = max(start, term.effective_from)
        last = min(end, today, term.effective_to - _ONE_DAY if term.effective_to else today)
        if start < ledger.period_start and term.effective_from < ledger.period_start:
            continue  # A leading partial period cannot prove payment or attendance is missing.
        worked = [day for day in ledger.days if first <= day.work_date <= last and day.worked]
        expected_days = (
            term.working_days_per_week if term.arrangement == PayArrangement.WEEKLY else term.working_days_per_month
        )
        full_work_count = expected_days is not None and len(worked) >= expected_days
        posted = any(first <= entry.work_date <= last for entry in entries) or any(
            _covers(record, first, last, today) for record in records
        )
        closed = end <= ledger.period_end and end < today
        missing = _gaps(calendar_days(first, last), attendance, terms_by_day)
        if not worked or (closed and posted and missing and not full_work_count):
            if missing:
                alerts.append(
                    _alert(
                        ledger,
                        AlertKind.MISSING_RECORDS,
                        start,
                        end,
                        today,
                        classification="record_gap",
                        severity=AlertSeverity.INFO,
                        occurrence=payday,
                        params={"count": str(len(missing)), "payday": payday.isoformat()},
                    )
                )
        elif not posted:
            alerts.append(
                _alert(
                    ledger,
                    AlertKind.MISSING_SALARY,
                    start,
                    end,
                    today,
                    classification="record_gap",
                    evidence=(record_id for day in worked for record_id in day.record_ids),
                    params={"payday": payday.isoformat(), "grace_days": str(term.grace_days)},
                )
            )
        elif closed:
            earned = compute_ledger(
                ledger.user_id,
                ledger.employment_id,
                start,
                end,
                terms=terms,
                records=records,
                wage_entries=entries,
                today=today,
            )
            if earned.outstanding_pkr is not None and earned.outstanding_pkr > ZERO:
                alerts.append(
                    _alert(
                        ledger,
                        AlertKind.UNDERPAYMENT,
                        start,
                        end,
                        today,
                        amount=earned.outstanding_pkr,
                        evidence=earned.record_ids,
                        params={"payday": payday.isoformat(), "grace_days": str(term.grace_days)},
                    )
                )
    return alerts


def _shortfall_alerts(
    ledger: LedgerResult,
    shortfalls: dict[date, Decimal],
    today: date,
) -> list[Alert]:
    alerts = []
    for day in ledger.days:
        day_date = day.work_date
        if day_date not in shortfalls:
            continue
        amount = shortfalls[day_date]
        alerts.append(
            _alert(ledger, AlertKind.UNDERPAYMENT, day_date, day_date, today, amount=amount, evidence=day.record_ids)
        )
        overtime_due = day.calculation.overtime_pkr if day.calculation else ZERO
        if overtime_due > ZERO:
            alerts.append(
                _alert(
                    ledger,
                    AlertKind.OVERTIME_DISCREPANCY,
                    day_date,
                    day_date,
                    today,
                    amount=min(amount, overtime_due),
                    evidence=day.record_ids,
                    params={"hours": format(day.overtime_hours, "f")},
                )
            )

    worked = (day for day in ledger.days if day.worked)
    for underpaid, run in groupby(worked, key=lambda day: day.work_date in shortfalls):
        if underpaid:
            streak = list(run)
            if len(streak) >= 3:
                alerts.append(_streak_alert(ledger, streak, shortfalls, today))
    return alerts


def _streak_alert(ledger: LedgerResult, streak: list[LedgerDay], shortfalls: dict[date, Decimal], today: date) -> Alert:
    return _alert(
        ledger,
        AlertKind.CONSECUTIVE_UNDERPAYMENT,
        streak[0].work_date,
        streak[-1].work_date,
        today,
        amount=sum((shortfalls[day.work_date] for day in streak), ZERO),
        evidence=(record_id for day in streak for record_id in day.record_ids),
        severity=AlertSeverity.IMPORTANT,
        params={"days": str(len(streak)), "count": str(len(streak))},
    )


def _payment_alerts(
    ledger: LedgerResult,
    records: list[DiaryRecord],
    entries: list[WageEntry],
    terms: list[EmploymentTerms],
    today: date,
) -> list[Alert]:
    alerts = []
    partials: dict[tuple[date, date], list[Receipt]] = defaultdict(list)
    deductions: dict[date, list[DiaryRecord]] = defaultdict(list)
    receipts, _ = reconcile_receipts(entries, records, today)
    for receipt in receipts:
        record = receipt.diary
        if not receipt.under_review and record is not None and record.payment_type == PaymentType.PARTIAL:
            anchor = record.covers_from or receipt.paid_on
            start, end = _period(anchor, resolve_terms(terms, anchor))
            if start <= ledger.period_end and end >= ledger.period_start:
                partials[start, end].append(receipt)
    for record in records:
        if (
            cash_date(record) <= today
            and record.kind == RecordKind.DEDUCTION
            and record.deduction_reason is None
            and not record.deduction_authorized
            and record.work_date is not None
        ):
            if ledger.period_start <= record.work_date <= ledger.period_end:
                deductions[record.work_date].append(record)
    for (start, end), batch in partials.items():
        if len(batch) >= 2:
            alerts.append(
                _alert(
                    ledger,
                    AlertKind.REPEATED_PARTIAL,
                    start,
                    end,
                    today,
                    amount=sum((receipt.amount for receipt in batch), ZERO),
                    evidence=(identifier for receipt in batch for identifier in receipt.record_ids),
                    classification="information",
                    params={"count": str(len(batch))},
                )
            )
    for day, batch in deductions.items():
        alerts.append(
            _alert(
                ledger,
                AlertKind.UNEXPLAINED_DEDUCTION,
                day,
                day,
                today,
                amount=sum((record.amount_pkr or ZERO for record in batch), ZERO),
                evidence=(record.record_id for record in batch),
                classification="information",
            )
        )
    return alerts


def detect(
    user_id: str,
    employment_id: str,
    *,
    today: date,
    ledger: LedgerResult,
    records: Iterable[DiaryRecord],
    terms: Iterable[EmploymentTerms],
    wage_entries: Iterable[WageEntry],
) -> list[Alert]:
    if (ledger.user_id, ledger.employment_id) != (user_id, employment_id):
        raise ValueError("monitoring ledger must belong to the requested user and employment")
    records = active_records(records, user_id, employment_id)
    terms = job_terms(terms, user_id, employment_id)
    entries = job_wages(wage_entries, user_id, employment_id)
    terms_by_day = {
        day: resolve_terms(terms, day) for day in calendar_days(ledger.period_start, min(ledger.period_end, today))
    }

    shortfalls = (
        {}
        if any(item.kind == "possible_duplicate" for item in ledger.findings)
        else day_shortfalls(ledger.days, records, terms, entries, today=today)
    )
    alerts = _shortfall_alerts(ledger, shortfalls, today)
    alerts.extend(_payment_alerts(ledger, records, entries, terms, today))
    recorded = _active_dates(records, entries, today)
    alerts.extend(_payday_alerts(ledger, records, entries, terms_by_day, terms, today))
    recent = _gaps(calendar_days(today - timedelta(days=7), today - _ONE_DAY), recorded, terms_by_day)
    if len(recent) >= 3:
        alerts.append(
            _alert(
                ledger,
                AlertKind.MISSING_RECORDS,
                recent[0],
                recent[-1],
                today,
                classification="record_gap",
                severity=AlertSeverity.INFO,
                params={"count": str(len(recent))},
            )
        )

    start, end = _monthly(today.replace(day=1) - _ONE_DAY)
    if ledger.period_start <= start and end <= ledger.period_end:
        previous = compute_ledger(
            user_id, employment_id, start, end, terms=terms, records=records, wage_entries=entries, today=today
        )
        if previous.outstanding_pkr is not None and previous.outstanding_pkr > ZERO:
            alerts.append(
                _alert(
                    ledger,
                    AlertKind.OUTSTANDING_CARRIED,
                    start,
                    end,
                    today,
                    amount=previous.outstanding_pkr,
                    evidence=previous.record_ids,
                )
            )
    return sorted(alerts, key=lambda item: item.dedupe_key)
