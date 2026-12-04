"""Calendar series built from the same day lines as the contractual ledger."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, timedelta

from haqmera.ledger.engine import (
    ZERO,
    active_records,
    compute_ledger,
    day_shortfalls,
    job_terms,
    job_wages,
    period_balances,
    period_expected,
)
from haqmera.schemas.diary import (
    DiaryRecord,
    EmploymentTerms,
    Granularity,
    LedgerDay,
    SeriesPoint,
    WageAnalysis,
)
from haqmera.schemas.domain import WageEntry


def _bucket(day: date, granularity: Granularity) -> date:
    if granularity == Granularity.WEEK:
        return day - timedelta(days=day.weekday())
    if granularity == Granularity.MONTH:
        return day.replace(day=1)
    return day


def analyse(
    user_id: str,
    employment_id: str,
    start: date,
    end: date,
    granularity: Granularity,
    *,
    terms: Iterable[EmploymentTerms],
    records: Iterable[DiaryRecord],
    wage_entries: Iterable[WageEntry],
    today: date,
) -> WageAnalysis:
    records = active_records(records, user_id, employment_id)
    terms = job_terms(terms, user_id, employment_id)
    wage_entries = job_wages(wage_entries, user_id, employment_id)
    ledger = compute_ledger(
        user_id, employment_id, start, end, terms=terms, records=records, wage_entries=wage_entries, today=today
    )
    series = []
    if ledger.record_ids:
        groups: dict[date, list[LedgerDay]] = defaultdict(list)
        for day in ledger.days:
            groups[_bucket(day.work_date, granularity)].append(day)
        duplicates = {
            identifier
            for finding in ledger.findings
            if finding.kind == "possible_duplicate"
            for identifier in finding.record_ids
        }
        underpaid = {} if duplicates else day_shortfalls(ledger.days, records, terms, wage_entries, today=today)
        for period, days in groups.items():
            expected = period_expected(days, ambiguous=any(duplicates.intersection(day.record_ids) for day in days))
            received = sum((day.received_pkr for day in days), ZERO)
            series.append(
                SeriesPoint(
                    period_start=period,
                    expected_pkr=expected,
                    received_pkr=received,
                    outstanding_pkr=period_balances(days, expected, received)[2],
                    days_worked=sum(day.worked is True for day in days),
                    hours_worked=sum((day.hours or ZERO for day in days), ZERO),
                    overtime_hours=sum((day.overtime_hours or ZERO for day in days), ZERO),
                    underpaid_days=sum(day.work_date in underpaid for day in days),
                )
            )
    return WageAnalysis(
        user_id=user_id,
        employment_id=employment_id,
        start=start,
        end=end,
        granularity=granularity,
        status=ledger.status,
        missing_inputs=ledger.missing_inputs,
        totals=ledger,
        series=series,
        has_records=bool(ledger.record_ids),
    )
