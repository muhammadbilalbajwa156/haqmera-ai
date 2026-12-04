"""Measure Phase 3 workflows locally with deterministic fixtures and no external services."""

import argparse
import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from haqmera.reports.pdf import render_report
from haqmera.schemas.common import Language, pakistan_today, utcnow
from haqmera.schemas.diary import (
    DiaryRecord,
    DiaryRecordInput,
    EmploymentTerms,
    Granularity,
    PayArrangement,
    RecordKind,
    ReportKind,
    SyncOperation,
)
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.local import LocalDevRepository
from haqmera.sync.service import sync_records

_UID = "benchmark-worker"
_JOB = "benchmark-job"
_OUTPUT = Path("backend/evaluations/results")


async def _timed(operation: Callable[[], Awaitable[None]], iterations: int) -> dict:
    durations = []
    for _ in range(iterations):
        start = perf_counter()
        await operation()
        durations.append((perf_counter() - start) * 1000)
    return {
        "iterations": iterations,
        "median_ms": round(median(durations), 3),
        "min_ms": round(min(durations), 3),
        "max_ms": round(max(durations), 3),
    }


def _record(day: date) -> DiaryRecord:
    key = uuid4().hex
    return DiaryRecord(
        record_id=key,
        user_id=_UID,
        employment_id=_JOB,
        idempotency_key=key,
        kind=RecordKind.WORK_DAY,
        work_date=day,
        hours_worked=Decimal("8"),
    )


async def measure() -> dict:
    from haqmera.ledger.analytics import analyse
    from haqmera.ledger.engine import compute_ledger

    today = pakistan_today()
    start = today - timedelta(days=364)
    month = today.replace(day=1)
    store = DiaryRepository(LocalDevRepository())
    term = EmploymentTerms(
        terms_id="benchmark-term",
        user_id=_UID,
        employment_id=_JOB,
        effective_from=start,
        arrangement=PayArrangement.DAILY,
        rate_pkr=Decimal("1200"),
    )
    await store.add_terms(term)
    for index in range(365):
        day = start + timedelta(days=index)
        if day.weekday() < 6:
            await store.create_record(_record(day))

    async def create() -> None:
        _, created = await store.create_record(_record(today))
        assert created

    async def ledger():
        records = await store.list_records(_UID, employment_id=_JOB, start=month, end=today)
        return compute_ledger(
            _UID,
            _JOB,
            month,
            today,
            terms=[term],
            records=records,
            wage_entries=[],
            today=today,
        )

    async def year() -> None:
        records = await store.list_records(_UID, employment_id=_JOB, start=start, end=today)
        result = analyse(
            _UID,
            _JOB,
            start,
            today,
            Granularity.MONTH,
            terms=[term],
            records=records,
            wage_entries=[],
            today=today,
        )
        assert result.has_records

    statement = await ledger()
    report_records = await store.list_records(_UID, employment_id=_JOB, start=month, end=today)

    async def pdf() -> None:
        data = render_report(
            ReportKind.MONTHLY_EARNINGS,
            Language.URDU,
            None,
            (month, today),
            statement,
            report_records,
            [],
        )
        assert data.startswith(b"%PDF-")

    async def resolve(_requested: str | None) -> str:
        return _JOB

    async def sync() -> None:
        operations = [
            SyncOperation(
                op="create",
                record_id=key,
                idempotency_key=key,
                record=DiaryRecordInput(kind=RecordKind.NOTE, work_date=today),
            )
            for key in (uuid4().hex for _ in range(100))
        ]
        result = await sync_records(store, _UID, operations, resolve_employment=resolve)
        assert all(item.result == "applied" for item in result.results)

    measurements = {}
    for name, operation, iterations in (
        ("diary_create", create, 20),
        ("ledger_month", ledger, 10),
        ("analysis_year", year, 10),
        ("pdf_render_urdu", pdf, 5),
        ("sync_100_creates", sync, 5),
    ):
        measurements[name] = await _timed(operation, iterations)
    return {
        "measured_at_utc": utcnow().isoformat(),
        "environment": "local-dev repository, synthetic inputs, real ledger and renderer",
        "coverage": "Store and domain-service operations; no HTTP, network, model calls or monitoring hook.",
        "measurements": measurements,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=_OUTPUT)
    result = asyncio.run(measure())
    destination = parser.parse_args().output_dir
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f"bench-phase3-{utcnow():%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
