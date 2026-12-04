"""Local Phase 3 HTTP fixtures and protocol-faithful service fakes."""

import sys
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from types import ModuleType

from fastapi.testclient import TestClient

from haqmera.config import Settings
from haqmera.main import create_app
from haqmera.schemas.common import pakistan_today
from haqmera.schemas.diary import (
    Alert,
    AlertKind,
    AlertSeverity,
    CalculationStatus,
    ExtractedPayment,
    LedgerDay,
    LedgerResult,
    RecordKind,
    WageAnalysis,
)
from haqmera.security.dev_tokens import mint_token
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.objects import LocalObjectStore

DEV_KEY = "phase-three-test-signing-key"
TODAY = pakistan_today().isoformat()
UID = "test-worker-one"
OTHER = "test-worker-two"
JOB = "primary-job"
PREFIX = "/api/v1"
KEY = {"Idempotency-Key": "test-write-01"}


def auth(uid=UID, *, signing_key=DEV_KEY):
    return {"Authorization": f"Bearer {mint_token(uid, signing_key)}"}


def grant(client, uid=UID):
    response = client.patch(
        f"{PREFIX}/profile/consents",
        json={"consents": {"store_wage_records": True, "store_profile_details": True}},
        headers=auth(uid),
    )
    assert response.status_code == 200


def _module(monkeypatch, name, **functions):
    module = ModuleType(name)
    vars(module).update(functions)
    monkeypatch.setitem(sys.modules, name, module)


def fakes(monkeypatch):
    calls = {"monitoring": [], "extraction": [], "scheduled": []}

    def compute(user_id, employment_id, start, end, *, terms, records, wage_entries, today):
        total = sum((record.amount_pkr for record in records if record.kind == RecordKind.PAYMENT), Decimal(0))
        total += sum((entry.amount_received_pkr for entry in wage_entries), Decimal(0))
        return LedgerResult(
            user_id=user_id,
            employment_id=employment_id,
            period_start=start,
            period_end=end,
            status=CalculationStatus.INCOMPLETE,
            missing_inputs=["contractual_terms"],
            received_pkr=total,
            days=[
                LedgerDay(work_date=start, worked=True, received_pkr=total),
            ],
            record_ids=[record.record_id for record in records] + [entry.entry_id for entry in wage_entries],
            breakdown=[f"{today.isoformat()}: received {total:.2f}"],
        )

    def analyse(user_id, employment_id, start, end, granularity, **inputs):
        ledger = compute(user_id, employment_id, start, end, **inputs)
        return WageAnalysis(
            user_id=user_id,
            employment_id=employment_id,
            start=start,
            end=end,
            granularity=granularity,
            status=ledger.status,
            totals=ledger,
            series=[],
            has_records=bool(ledger.record_ids),
        )

    def detect(user_id, employment_id, *, today, ledger, records, terms, wage_entries):
        return [
            Alert(
                alert_id="finding-01",
                user_id=user_id,
                employment_id=employment_id,
                kind=AlertKind.UNDERPAYMENT,
                severity=AlertSeverity.INFO,
                dedupe_key="finding-01",
                message_key="underpayment",
            )
        ]

    async def run_monitoring(store, repo, user_id, *, trigger, employment_ids=None, today=None):
        calls["monitoring"].append((user_id, trigger, employment_ids))

    def next_occurrence(reminder, after_utc):
        return after_utc + timedelta(days=1)

    async def run_due_reminders(store, repo, now_utc, *, limit=200):
        due = await store.list_due_reminders(now_utc, limit=limit)
        calls["scheduled"].extend(due)
        return {"due": len(due)}

    async def extract_payment(llm, data, content_type, language, ctx=None):
        calls["extraction"].append((data, content_type, language))
        ctx.charge_model_call()
        return ExtractedPayment(amount_pkr=Decimal("125"), description="Untrusted attachment"), 1

    _module(monkeypatch, "haqmera.ledger.engine", compute_ledger=compute)
    _module(monkeypatch, "haqmera.ledger.analytics", analyse=analyse)
    _module(monkeypatch, "haqmera.monitoring.detectors", detect=detect)
    _module(monkeypatch, "haqmera.monitoring.service", run_monitoring=run_monitoring)
    _module(
        monkeypatch,
        "haqmera.automation.reminders",
        next_occurrence=next_occurrence,
        run_due_reminders=run_due_reminders,
    )
    _module(monkeypatch, "haqmera.automation.evidence_ai", extract_payment=extract_payment)
    return calls


@contextmanager
def http_app(tmp_path, **settings):
    options = dict(environment="test", ai_provider="disabled", dev_auth_secret=DEV_KEY, otel_exporter="none")
    repo = LocalDevRepository()
    app = create_app(Settings(**{**options, **settings}), repo=repo)
    app.state.services.objects = LocalObjectStore(tmp_path / "objects")
    with TestClient(app) as client:
        yield client, repo
