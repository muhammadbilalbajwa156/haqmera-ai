"""Pakistan number, date and Decimal contract arithmetic regression coverage."""

from datetime import date
from decimal import Decimal

import pytest

from haqmera.schemas.domain import EmploymentInfo, PayBasis, WageEntryDraft
from haqmera.tools.number_parser import (
    find_amount,
    find_date_phrases,
    find_hours,
    parse_amount,
    parse_date,
    parse_number,
)
from haqmera.tools.wage_calculator import compare_wage, expected_wage, round_money, split_hours, summarize_wages

TODAY = date(2026, 11, 28)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("800", "800"),
        ("٨٠٠", "800"),
        ("۸۰۰", "800"),
        ("۸٠٠", "800"),
        ("Rs. 1,200", "1200"),
        ("1,200 PKR", "1200"),
        ("1,20,000", "120000"),
        ("۱٬۲۰۰٫۵۰", "1200.50"),
        ("٨٠٠٫٥٠", "800.5"),
        ("1.2k", "1200"),
        ("1.25K", "1250"),
        ("آٹھ سو روپے", "800"),
        ("تین ہزار دو سو پچاس روپے", "3250"),
        ("ایک لاکھ بیس ہزار پانچ سو", "120500"),
        ("1 لاکھ 25 ہزار", "125000"),
        ("چَوّن روپے", "54"),
        ("ڈھائی ہزار", "2500"),
        ("ڈیڑھ سو", "150"),
        ("سوا سو", "125"),
        ("سوا دو ہزار", "2250"),
        ("ساڑھے تین سو", "350"),
        ("پونے تین سو", "275"),
        ("baara sau rupay", "1200"),
        ("barah so", "1200"),
        ("dedh hazar", "1500"),
        ("dhai lakh", "250000"),
        ("sawa hazar", "1250"),
        ("paune hazar", "750"),
        ("Rs 1,350/-", "1350"),
        ("sawa do hazar", "2250"),
        ("paune teen sau", "275"),
        ("ek lakh do hazar", "102000"),
        ("eight hundred rupees", "800"),
        ("Rs. ٠٠٧", "7"),
        ("₨250.25", "250.25"),
        (Decimal("2.1"), "2.1"),
        (12, "12"),
        (12.25, "12.25"),
        ("-500", "-500"),
        ("12,00", None),
        ("1,,200", None),
        ("800 or 900", None),
        ("800 900", None),
        ("no money", None),
        ("1e3", None),
        ("USD 800", None),
        ("Rs. dollars", None),
        ("", None),
        ("ہزار لاکھ", None),
        ("sawa paune do", None),
        ("do teen sau", None),
        ("two hundred three hundred", None),
        (None, None),
        (True, None),
        (float("inf"), None),
        (Decimal("NaN"), None),
        ("9" * 101, None),
    ],
)
def test_amount_examples(raw, expected):
    parsed = parse_amount(raw)
    assert parsed == (Decimal(expected) if expected is not None else None)
    assert parsed is None or type(parsed) is Decimal


@pytest.mark.parametrize(
    ("raw", "direction", "expected"),
    [
        ("aaj", None, date(2026, 11, 28)),
        ("آج", None, date(2026, 11, 28)),
        ("today", "future", date(2026, 11, 28)),
        ("kal", None, None),
        ("کل", None, None),
        ("kal", "past", date(2026, 11, 27)),
        ("کل", "future", date(2026, 11, 29)),
        ("parson", "past", date(2026, 11, 26)),
        ("پرسوں", "future", date(2026, 11, 30)),
        ("parson", None, None),
        ("گزشتہ کل", "future", date(2026, 11, 27)),
        ("ane wala kal", "past", date(2026, 11, 29)),
        ("yesterday", None, date(2026, 11, 27)),
        ("tomorrow", None, date(2026, 11, 29)),
        ("2026-11-01", None, date(2026, 11, 1)),
        ("۰۱/۱۱/۲۰۲۶", None, date(2026, 11, 1)),
        ("01-11-2026", None, date(2026, 11, 1)),
        ("31/11/2026", None, None),
        ("2026-02-29", None, None),
        ("2024-02-29", None, date(2024, 2, 29)),
        ("11/01/26", None, None),
        ("last week", None, None),
        (None, None, None),
    ],
)
def test_date_examples(raw, direction, expected):
    assert parse_date(raw, today=TODAY, direction=direction) == expected


def test_extract_amount_hours_and_dates_without_using_another_number():
    assert find_amount("آج ٨ گھنٹے اور آٹھ سو روپے ملے") == Decimal(800)
    assert find_amount("worked ten hours and got Rs. 1,200") == Decimal(1200)
    assert find_amount("Rs. 500 plus Rs. 800") is None
    assert find_amount("paid 12,00 rupees") is None
    assert find_hours("worked ten hours and got Rs. 1,200") == Decimal(10)
    assert find_hours("نو گھنٹے") == Decimal(9)
    assert find_hours("worked 4 hours and 3 hours") is None
    assert find_date_phrases("got paid 01/11/2026 and گزشتہ کل") == {"01/11/2026", "گزشتہ کل"}
    assert parse_number("sawa do") == Decimal("2.25")


@pytest.mark.parametrize(
    ("basis", "rate", "hours", "standard", "multiplier", "days", "amount"),
    [
        (PayBasis.DAILY, "1000", None, None, None, None, "1000.00"),
        (PayBasis.DAILY, "1000", "10", "8", "1.5", None, "1375.00"),
        (PayBasis.DAILY, "1000", "8", "8", None, None, "1000.00"),
        (PayBasis.DAILY, "1000", "10", "8", None, None, None),
        (PayBasis.HOURLY, "115.50", "7.25", None, None, None, "837.38"),
        (PayBasis.HOURLY, "100", "10.125", "8", "2", None, "1225.00"),
        (PayBasis.HOURLY, "100", None, None, None, None, None),
        (PayBasis.MONTHLY, "25000", None, None, None, 22, "1136.36"),
        (PayBasis.MONTHLY, "25000", "10", "8", "2", 25, "1500.00"),
        (PayBasis.MONTHLY, "25000", None, None, None, None, None),
        (PayBasis.MONTHLY, "25000", None, None, None, 0, None),
        (PayBasis.MONTHLY, "25000", None, None, None, 32, None),
        (PayBasis.PIECE_RATE, "100", None, None, None, None, None),
        (None, "100", None, None, None, None, None),
        (PayBasis.DAILY, None, None, None, None, None, None),
    ],
)
def test_wage_bases(basis, rate, hours, standard, multiplier, days, amount):
    result = expected_wage(
        EmploymentInfo(
            pay_basis=basis, agreed_rate_pkr=rate, standard_hours_per_day=standard, overtime_multiplier=multiplier
        ),
        Decimal(hours) if hours is not None else None,
        working_days=days,
    )
    assert result.amount == (Decimal(amount) if amount is not None else None)
    if result.amount is None:
        assert result.missing_information
    else:
        assert result.amount.as_tuple().exponent == -2


def test_rounding_and_math_know_worker_multiplier_only():
    employment = EmploymentInfo(pay_basis=PayBasis.HOURLY, agreed_rate_pkr=125, standard_hours_per_day=8)
    entry = WageEntryDraft(work_date=TODAY, amount_received_pkr=1100, hours_worked=9)
    unknown = compare_wage(entry, employment)
    assert (unknown.regular_hours, unknown.overtime_hours) == (Decimal(8), Decimal(1))
    assert (unknown.expected_amount_pkr, unknown.difference_pkr, unknown.underpaid) == (None, None, None)
    employment.overtime_multiplier = Decimal("1.25")
    known = compare_wage(entry, employment)
    assert known.expected_amount_pkr == Decimal("1156.25")
    assert known.difference_pkr == Decimal("-56.25") and known.underpaid is True
    assert round_money(Decimal("0.005")) == Decimal("0.01")
    assert round_money(Decimal("-0.005")) == Decimal("-0.01")
    assert split_hours(Decimal(6), Decimal(8)) == (Decimal(6), Decimal(0))
    with pytest.raises(ValueError, match="Hours"):
        split_hours(Decimal(25), Decimal(8))


def test_summary_window_missing_values_and_unique_underpaid_days():
    employment = EmploymentInfo(pay_basis=PayBasis.DAILY, agreed_rate_pkr=100)
    entries = [
        WageEntryDraft(work_date=TODAY, amount_received_pkr=80),
        WageEntryDraft(work_date=TODAY, amount_received_pkr=90),
        WageEntryDraft(work_date=date(2026, 11, 25), amount_received_pkr=103),
    ]
    summary = summarize_wages("worker", iter(entries), employment, start=TODAY)
    assert summary.entry_count == 2 and summary.underpaid_days == 1
    assert summary.total_received_pkr == 170 and summary.total_expected_pkr == 200
    assert summary.total_difference_pkr == -30
    assert summary.period_start == summary.period_end == TODAY
    assert summary.missing_information == []
    unknown = summarize_wages("worker", entries, EmploymentInfo(pay_basis=PayBasis.MONTHLY, agreed_rate_pkr=100))
    assert unknown.total_expected_pkr is None and unknown.total_difference_pkr is None
    assert unknown.missing_information == ["working_days"]
    empty = summarize_wages("worker", (), employment)
    assert empty.entry_count == 0 and empty.period_start is None and empty.total_received_pkr == 0


@pytest.mark.parametrize(
    ("text", "amount"),
    [
        ("کل مینوں اک ہزار روپے ملے", Decimal(1000)),
        ("اج تن ہزار روپے ملے", Decimal(3000)),
        ("ویہہ ہزار روپے ملے", Decimal(20000)),
        ("ik hazar rupay mile", Decimal(1000)),
        ("کل مجھے ایک ہزار روپے ملے", Decimal(1000)),
    ],
)
def test_punjabi_number_words_in_typed_wages(text: str, amount: Decimal) -> None:
    """Live E2E 2026-12-02: Punjabi 'اک ہزار' was not understood in a typed wage."""
    from haqmera.tools.number_parser import find_sole_amount

    assert find_sole_amount(text) == amount
