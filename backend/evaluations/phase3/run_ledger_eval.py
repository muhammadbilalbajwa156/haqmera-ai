"""Check the ledger and monitoring against hand-calculated JSONL fixtures."""

import argparse
from datetime import date
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from pydantic import Field

from evaluations.data import RESULTS, load_jsonl
from evaluations.reporting import timing_summary, write_reports
from haqmera.ledger.engine import compute_ledger
from haqmera.monitoring.detectors import detect
from haqmera.schemas.common import StrictModel
from haqmera.schemas.diary import AlertKind, CalculationStatus, DiaryRecord, EmploymentTerms, LedgerResult
from haqmera.schemas.domain import WageEntry


class Scenario(StrictModel):
    id: str
    user_id: str
    employment_id: str
    start: date
    end: date
    today: date
    terms: list[EmploymentTerms]
    records: list[DiaryRecord]
    wage_entries: list[WageEntry]

    def ledger(self) -> LedgerResult:
        return compute_ledger(
            self.user_id,
            self.employment_id,
            self.start,
            self.end,
            terms=self.terms,
            records=self.records,
            wage_entries=self.wage_entries,
            today=self.today,
        )


class ExpectedDay(StrictModel):
    date: date
    expected_pkr: Decimal | None
    received_pkr: Decimal
    worked: bool | None


class ExpectedLedger(StrictModel):
    status: CalculationStatus
    expected_pkr: Decimal | None
    received_pkr: Decimal
    outstanding_pkr: Decimal | None
    overpaid_pkr: Decimal | None
    advances_pkr: Decimal = Decimal(0)
    advances_applied_pkr: Decimal = Decimal(0)
    deductions_pkr: Decimal = Decimal(0)
    unexplained_deductions_pkr: Decimal = Decimal(0)
    days_worked: int = 0
    hours_worked: Decimal = Decimal(0)
    overtime_hours: Decimal = Decimal(0)
    missing_inputs: list[str] = Field(default_factory=list)
    days: list[ExpectedDay] = Field(default_factory=list)
    record_ids: list[str] | None = None


class LedgerScenario(Scenario):
    expected: ExpectedLedger


class ExpectedAlert(StrictModel):
    kind: AlertKind
    amount_pkr: Decimal | None
    period_start: date | None = None
    period_end: date | None = None


class MonitoringScenario(Scenario):
    expected: list[ExpectedAlert]


def check_ledger(case: LedgerScenario) -> list[str]:
    ledger = case.ledger()
    expected = case.expected
    totals = expected.model_dump(exclude={"days", "record_ids"})
    mismatches = [field for field, value in totals.items() if getattr(ledger, field) != value]
    if expected.record_ids is not None and ledger.record_ids != sorted(expected.record_ids):
        mismatches.append("record_ids")
    by_date = {day.work_date: day for day in ledger.days}
    for item in expected.days:
        day = by_date.get(item.date)
        if day is None or (day.expected_pkr, day.received_pkr, day.worked) != (
            item.expected_pkr,
            item.received_pkr,
            item.worked,
        ):
            mismatches.append(f"day {item.date}")
    return mismatches


def check_monitoring(case: MonitoringScenario) -> list[str]:
    actual = detect(
        case.user_id,
        case.employment_id,
        today=case.today,
        ledger=case.ledger(),
        records=case.records,
        terms=case.terms,
        wage_entries=case.wage_entries,
    )
    mismatches = []
    for expected in sorted(case.expected, key=lambda item: item.period_start is None):
        for alert in actual:
            if (
                alert.kind == expected.kind
                and alert.amount_pkr == expected.amount_pkr
                and (expected.period_start is None or alert.period_start == expected.period_start)
                and (expected.period_end is None or alert.period_end == expected.period_end)
            ):
                actual.remove(alert)
                break
        else:
            mismatches.append(f"missing {expected.kind.value} ({expected.amount_pkr})")
    mismatches.extend(f"unexpected {alert.kind.value} ({alert.amount_pkr}) on {alert.period_start}" for alert in actual)
    return mismatches


def run(output: Path) -> int:
    groups = {
        "ledger": [
            (case.id, lambda case=case: check_ledger(case))
            for case in load_jsonl("ledger_golden.jsonl", LedgerScenario)
        ],
        "monitoring": [
            (case.id, lambda case=case: check_monitoring(case))
            for case in load_jsonl("monitoring_golden.jsonl", MonitoringScenario)
        ],
    }
    report = {}
    markdown = [
        "# Deterministic HaqDiary evaluation",
        "",
        "| Suite | Passed | Failed | Local p50 ms | Local p95 ms |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    all_failures = []
    for name, cases in groups.items():
        if not cases or len({case_id for case_id, _ in cases}) != len(cases):
            raise ValueError(f"{name} requires nonempty fixtures with unique IDs")
        timings, failures = [], []
        for case_id, check in cases:
            started = perf_counter()
            mismatches = check()
            timings.append((perf_counter() - started) * 1000)
            if mismatches:
                failures.append({"id": case_id, "mismatches": mismatches})
        passed = len(cases) - len(failures)
        timing = timing_summary(timings)
        report[name] = {"passed": passed, "failed": len(failures), "failures": failures, **timing}
        markdown.append(f"| {name} | {passed} | {len(failures)} | {timing['p50_ms']:.4f} | {timing['p95_ms']:.4f} |")
        all_failures.extend(failures)
    if all_failures:
        markdown.extend(["", "## Mismatches", ""])
        markdown.extend(f"- {row['id']} ({', '.join(row['mismatches'])})" for row in all_failures)
    for path in write_reports(output, "ledger-eval", report, "\n".join(markdown)):
        print(path)
    return int(bool(all_failures))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=RESULTS)
    raise SystemExit(run(parser.parse_args().output))


if __name__ == "__main__":
    main()
