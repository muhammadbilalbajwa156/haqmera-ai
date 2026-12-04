"""Workers describe when they started in everyday words; the start-date parser accepts them."""

from datetime import date

import pytest

from haqmera.assistant.parsing import parse_start_date

TODAY = date(2026, 12, 4)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("پچھلے مہینے کی پہلی تاریخ سے", "2026-11-01"),
        ("pichle mahine se", "2026-11-01"),
        ("last month", "2026-11-01"),
        ("اس مہینے", "2026-12-01"),
        ("پچھلے سال", "2025-01-01"),
        ("ایس ورھے", "2026-01-01"),
        ("جنوری سے", "2026-01-01"),
        ("پچھلے سال مارچ میں", "2025-03-01"),
        ("دو سال پہلے", "2024-12-01"),
        ("جنوری 2025 میں", "2025-01-01"),
    ],
)
def test_everyday_start_date_answers(text, expected):
    parsed, error = parse_start_date(None, text, TODAY)
    assert error is None
    assert parsed == {"date": expected, "approximate": True}


def test_a_month_later_this_year_means_last_year():
    parsed, error = parse_start_date(None, "دسمبر", date(2026, 6, 10))
    assert error is None and parsed["date"] == "2025-12-01"


def test_unrelated_text_is_still_not_understood():
    assert parse_start_date(None, "پتہ نہیں", TODAY) == (None, "not_understood")
