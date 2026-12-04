from datetime import date

import pytest
from fpdf import FPDF

from haqmera.ledger.engine import compute_ledger
from haqmera.reports.pdf import render_report
from haqmera.schemas.diary import DiaryRecord, EmploymentTerms, ReportKind


@pytest.mark.parametrize(
    ("locale", "daily_label", "missing_label"),
    [
        ("ur", "طے شدہ یومیہ اجرت", "ملازمت کی طے شدہ شرائط"),
        ("ur-roman", "Tay shuda rozana ujrat", "Mulazmat ki tay shuda sharaait"),
        ("pa", "طے ہوئی دیہاڑی", "کم دیاں طے ہوئیاں شرطاں"),
        ("en", "Agreed daily rate", "Agreed employment terms"),
    ],
)
def test_audit_pdf_localizes_formulas_and_missing_inputs(monkeypatch, locale, daily_label, missing_label):
    first, second = date(2026, 11, 1), date(2026, 11, 2)
    term = EmploymentTerms(
        terms_id="terms-01",
        user_id="worker",
        employment_id="job-test",
        effective_from=second,
        arrangement="daily",
        rate_pkr=1200,
    )
    records = [
        DiaryRecord(
            record_id=f"record-{i}",
            idempotency_key=str(i),
            user_id="worker",
            employment_id="job-test",
            kind="work_day",
            work_date=day,
        )
        for i, day in enumerate((first, second))
    ]
    ledger = compute_ledger(
        "worker", "job-test", first, second, terms=[term], records=records, wage_entries=[], today=second
    )
    rendered = []
    original = FPDF.multi_cell

    def capture(self, *args, **kwargs):
        rendered.append(args[2] if len(args) > 2 else kwargs.get("text", ""))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FPDF, "multi_cell", capture)
    pdf = render_report(ReportKind.OUTSTANDING, locale, None, (first, second), ledger, records, [])
    assert pdf.startswith(b"%PDF-")
    assert any(daily_label in line and "1,200.00" in line for line in rendered)
    assert any(missing_label in line and first.isoformat() in line for line in rendered)
    assert not any("expected daily rate" in line or "terms:2026-11-01" in line for line in rendered)
    assert set(ledger.record_ids) <= set(rendered)


def test_worker_name_with_unsupported_glyph_does_not_reach_pdf_logs(caplog, monkeypatch):
    day = date(2026, 11, 1)
    ledger = compute_ledger("worker", "job-test", day, day, terms=[], records=[], wage_entries=[], today=day)
    original = FPDF.multi_cell
    lines = []

    def capture(self, *args, **kwargs):
        lines.append(args[2] if len(args) > 2 else kwargs.get("text", ""))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(FPDF, "multi_cell", capture)
    data = render_report(ReportKind.DAILY_STATEMENT, "en", "Sara 🐜", (day, day), ledger, [], [])
    assert data.startswith(b"%PDF-")
    assert any("Sara ?" in line for line in lines)
    assert "Sara" not in caplog.text and "🐜" not in caplog.text
