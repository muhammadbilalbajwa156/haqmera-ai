"""Machine-readable snapshot of a worker's contractual ledger."""

import csv
from io import StringIO
from typing import Literal

from haqmera.schemas.diary import Alert, LedgerResult, ReportKind


def report_format(storage_path: str) -> Literal["pdf", "csv"]:
    return "csv" if storage_path.endswith("-csv") else "pdf"


def _safe_cell(text: str) -> str:
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


def render_csv(kind: ReportKind, ledger: LedgerResult, worker_name: str | None, alerts: list[Alert]) -> bytes:
    buffer = StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(
        (
            "row_type",
            "report_kind",
            "employment_id",
            "start",
            "end",
            "days_worked",
            "hours_worked",
            "overtime_hours",
            "expected_pkr",
            "received_pkr",
            "outstanding_pkr",
            "advances_received_pkr",
            "deductions_pkr",
            "worker_record_ids",
            "missing_inputs",
            "worker_name",
            "finding_kind",
            "finding_amount_pkr",
        )
    )
    job = _safe_cell(ledger.employment_id)
    writer.writerow(
        (
            "period",
            kind,
            job,
            ledger.period_start,
            ledger.period_end,
            ledger.days_worked,
            ledger.hours_worked,
            ledger.overtime_hours,
            ledger.expected_pkr,
            ledger.received_pkr,
            ledger.outstanding_pkr,
            ledger.advances_pkr,
            ledger.deductions_pkr,
            _safe_cell(" ".join(ledger.record_ids)),
            " ".join(ledger.missing_inputs),
            _safe_cell(worker_name or ""),
            None,
            None,
        )
    )
    for day in ledger.days:
        writer.writerow(
            (
                "day",
                kind,
                job,
                day.work_date,
                day.work_date,
                int(day.worked) if day.worked is not None else None,
                day.hours,
                day.overtime_hours,
                day.expected_pkr,
                day.received_pkr,
                None,
                day.advance_received_pkr,
                day.deducted_pkr,
                _safe_cell(" ".join(day.record_ids)),
                None,
                None,
                None,
                None,
            )
        )
    for finding in ledger.findings:
        writer.writerow(
            (
                "finding",
                kind,
                job,
                finding.date,
                finding.date,
                *([None] * 8),
                _safe_cell(" ".join(finding.record_ids)),
                None,
                None,
                finding.kind,
                finding.amount_pkr,
            )
        )
    for alert in alerts:
        writer.writerow(
            (
                "finding",
                kind,
                job,
                alert.period_start,
                alert.period_end,
                *([None] * 8),
                _safe_cell(" ".join(alert.record_ids)),
                None,
                None,
                alert.kind,
                alert.amount_pkr,
            )
        )
    return buffer.getvalue().encode("utf-8-sig")
