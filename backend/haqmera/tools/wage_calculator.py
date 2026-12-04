"""Contract wage calculations. All arithmetic is local and uses Decimal."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from haqmera.schemas.domain import EmploymentInfo, PayBasis, WageComparison, WageEntry, WageEntryDraft, WageSummary

_ZERO = Decimal(0)
_CENT = Decimal("0.01")


def round_money(amount: Decimal) -> Decimal:
    return amount.quantize(_CENT, rounding=ROUND_HALF_UP)


def split_hours(hours: Decimal | None, standard: Decimal | None) -> tuple[Decimal | None, Decimal | None]:
    if hours is None or standard is None:
        return None, None
    if not (_ZERO <= hours <= 24 and _ZERO < standard <= 24):
        raise ValueError("Hours must be within a single day")
    return min(hours, standard), max(_ZERO, hours - standard)


@dataclass(frozen=True, slots=True)
class ExpectedWage:
    amount: Decimal | None
    regular_hours: Decimal | None
    overtime_hours: Decimal | None
    basis: str
    missing_information: tuple[str, ...] = ()


def expected_wage(
    employment: EmploymentInfo, hours_worked: Decimal | None = None, *, working_days: int | None = None
) -> ExpectedWage:
    rate, basis = employment.agreed_rate_pkr, employment.pay_basis
    standard, multiplier = employment.standard_hours_per_day, employment.overtime_multiplier
    regular, overtime = split_hours(hours_worked, standard)

    if basis == PayBasis.PIECE_RATE:
        return ExpectedWage(None, regular, overtime, "piece rate unsupported", ("piece_rate_unsupported",))
    missing = []
    if basis is None:
        missing.append("pay_basis")
    if rate is None:
        missing.append("agreed_rate_pkr")
    if basis == PayBasis.MONTHLY and (
        not isinstance(working_days, int) or isinstance(working_days, bool) or not 1 <= working_days <= 31
    ):
        missing.append("working_days")
    if basis == PayBasis.HOURLY and hours_worked is None:
        missing.append("hours_worked")
    if overtime and multiplier is None:
        missing.append("overtime_multiplier")
    if missing:
        return ExpectedWage(None, regular, overtime, "contract information missing", tuple(missing))

    assert rate is not None
    if basis == PayBasis.HOURLY:
        assert hours_worked is not None
        amount, hourly = (regular if regular is not None else hours_worked) * rate, rate
        formula = f"hourly rate {rate} \u00d7 {'regular hours' if regular is not None else 'hours worked'}"
    else:
        if basis == PayBasis.MONTHLY:
            assert working_days is not None
            amount = rate / working_days
            formula = f"monthly rate {rate} ÷ {working_days} working days"
        else:
            amount, formula = rate, f"daily rate {rate}"
        hourly = amount / standard if overtime and standard else _ZERO

    if overtime and multiplier is not None:
        amount += overtime * hourly * multiplier
        formula += f" + {overtime} overtime hours \u00d7 hourly rate \u00d7 {multiplier}"
    return ExpectedWage(round_money(amount), regular, overtime, formula)


def wage_difference(received: Decimal, expected: Decimal | None) -> Decimal | None:
    return round_money(received - expected) if expected is not None else None


def _compare(day: date, received: Decimal, expected: ExpectedWage) -> WageComparison:
    difference = wage_difference(received, expected.amount)
    return WageComparison(
        work_date=day,
        amount_received_pkr=round_money(received),
        expected_amount_pkr=expected.amount,
        difference_pkr=difference,
        regular_hours=expected.regular_hours,
        overtime_hours=expected.overtime_hours,
        basis=expected.basis,
        underpaid=difference < 0 if difference is not None else None,
    )


def compare_wage(
    entry: WageEntryDraft, employment: EmploymentInfo, *, working_days: int | None = None
) -> WageComparison:
    return _compare(
        entry.work_date,
        entry.amount_received_pkr,
        expected_wage(employment, entry.hours_worked, working_days=working_days),
    )


@dataclass(frozen=True, slots=True)
class WageDayComparison:
    comparison: WageComparison
    missing_information: tuple[str, ...]
    source_record_ids: tuple[str, ...]


def compare_wage_days(
    entries: Iterable[WageEntry],
    employment: EmploymentInfo,
    *,
    employment_by_job: Mapping[str, EmploymentInfo] | None = None,
    working_days: int | None = None,
) -> list[WageDayComparison]:
    groups: dict[tuple[str | None, date], list[WageEntry]] = defaultdict(list)
    for entry in entries:
        groups[entry.employment_id, entry.work_date].append(entry)
    result = []
    for (job_id, day), group in sorted(groups.items(), key=lambda pair: (pair[0][1], pair[0][0] or "")):
        hours = max((entry.hours_worked for entry in group if entry.hours_worked is not None), default=None)
        terms = employment_by_job.get(job_id, employment) if employment_by_job is not None and job_id else employment
        expected = expected_wage(terms, hours, working_days=working_days)
        received = sum((entry.amount_received_pkr for entry in group), _ZERO)
        result.append(
            WageDayComparison(
                comparison=_compare(day, received, expected),
                missing_information=expected.missing_information,
                source_record_ids=tuple(sorted({entry.entry_id for entry in group})),
            )
        )
    return result


def summarize_wages(
    user_id: str,
    entries: Iterable[WageEntryDraft],
    employment: EmploymentInfo,
    *,
    employment_by_job: Mapping[str, EmploymentInfo] | None = None,
    working_days: int | None = None,
    start: date | None = None,
    end: date | None = None,
) -> WageSummary:
    in_range = (
        entry
        for entry in entries
        if (start is None or start <= entry.work_date) and (end is None or entry.work_date <= end)
    )
    receipts, drafts = [], []
    for entry in in_range:
        if isinstance(entry, WageEntry):
            receipts.append(entry)
        else:
            drafts.append(entry)
    grouped = compare_wage_days(receipts, employment, employment_by_job=employment_by_job, working_days=working_days)
    # Drafts are independent, unconfirmed estimates without a job or receipt identity.
    draft_estimates = [
        (entry, expected_wage(employment, entry.hours_worked, working_days=working_days)) for entry in drafts
    ]
    draft_comparisons = [
        _compare(entry.work_date, entry.amount_received_pkr, estimate) for entry, estimate in draft_estimates
    ]
    comparisons = [*(item.comparison for item in grouped), *draft_comparisons]
    missing = {field for item in grouped for field in item.missing_information}
    missing.update(field for _, estimate in draft_estimates for field in estimate.missing_information)
    total_received = round_money(sum((item.amount_received_pkr for item in comparisons), _ZERO))
    total_expected = (
        round_money(sum((item.expected_amount_pkr or _ZERO for item in comparisons), _ZERO))
        if all(item.expected_amount_pkr is not None for item in comparisons)
        else None
    )
    dates = [item.work_date for item in comparisons]
    return WageSummary(
        user_id=user_id,
        period_start=start or min(dates, default=None),
        period_end=end or max(dates, default=None),
        entry_count=len(receipts) + len(drafts),
        total_received_pkr=total_received,
        total_expected_pkr=total_expected,
        total_difference_pkr=wage_difference(total_received, total_expected),
        underpaid_days=sum(item.comparison.underpaid is True for item in grouped)
        + len({item.work_date for item in draft_comparisons if item.underpaid}),
        comparisons=comparisons,
        missing_information=sorted(missing),
    )
