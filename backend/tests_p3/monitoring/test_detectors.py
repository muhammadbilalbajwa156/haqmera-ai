from datetime import timedelta
from decimal import Decimal

import pytest

from evaluations.data import load_jsonl
from evaluations.phase3.run_ledger_eval import MonitoringScenario, check_monitoring
from haqmera.monitoring.detectors import detect
from haqmera.schemas.diary import AlertKind, AlertSeverity

CASES = list(load_jsonl("monitoring_golden.jsonl", MonitoringScenario))


def _detect(case):
    return detect(
        case.user_id,
        case.employment_id,
        today=case.today,
        ledger=case.ledger(),
        records=case.records,
        terms=case.terms,
        wage_entries=case.wage_entries,
    )


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_monitoring_goldens(case):
    assert not check_monitoring(case)


def test_streak_evidence_and_copy_payload_use_stable_ids_and_no_private_input():
    case = CASES[0]
    case = case.model_copy(
        update={"wage_entries": [entry.model_copy(update={"note": "private text"}) for entry in case.wage_entries]}
    )
    alerts = _detect(case)
    assert alerts == _detect(case)
    streak = next(alert for alert in alerts if alert.kind == AlertKind.CONSECUTIVE_UNDERPAYMENT)
    assert streak.amount_pkr == Decimal("1200.00")
    assert streak.dedupe_key == "consecutive_underpayment:job-primary:2026-11-01"
    assert streak.record_ids == ["wage-id-01", "wage-id-02", "wage-id-03"]
    assert streak.params["amount"] == "1,200.00"
    assert streak.params["count"] == "3"
    assert "private" not in streak.model_dump_json()
    assert streak.severity == AlertSeverity.IMPORTANT


def test_extending_underpaid_streak_keeps_the_same_alert_identity():
    case = CASES[0]
    original = next(row for row in _detect(case) if row.kind == AlertKind.CONSECUTIVE_UNDERPAYMENT)
    following_day = original.period_end + timedelta(days=1)
    new = case.wage_entries[-1].model_copy(update={"work_date": following_day, "entry_id": "wage-id-04"})
    case = case.model_copy(
        update={"wage_entries": [*case.wage_entries, new], "end": following_day, "today": following_day}
    )
    extended = next(row for row in _detect(case) if row.kind == AlertKind.CONSECUTIVE_UNDERPAYMENT)
    assert extended.period_end == following_day
    assert extended.amount_pkr > original.amount_pkr
    assert extended.alert_id == original.alert_id


def test_all_kinds_and_classifications_are_exercised_and_keys_unique():
    kinds = set()
    for case in CASES:
        alerts = _detect(case)
        assert len({alert.dedupe_key for alert in alerts}) == len(alerts)
        for alert in alerts:
            kinds.add(alert.kind)
            assert alert.message_key == alert.kind.value
            assert all(isinstance(value, str) for value in alert.params.values())
            if alert.kind == AlertKind.MISSING_RECORDS:
                assert alert.classification == "record_gap"
                assert alert.severity == AlertSeverity.INFO
            elif alert.kind == AlertKind.MISSING_SALARY:
                assert alert.classification == "record_gap"
            elif alert.kind in (AlertKind.UNEXPLAINED_DEDUCTION, AlertKind.REPEATED_PARTIAL):
                assert alert.classification == "information"
            elif alert.classification != "information":
                assert alert.classification == "contractual_shortfall"
    assert kinds == set(AlertKind)


def test_ledger_scope_mismatch_rejected():
    case = CASES[0]
    with pytest.raises(ValueError, match="belong"):
        detect(
            "another-worker",
            case.employment_id,
            today=case.today,
            ledger=case.ledger(),
            terms=case.terms,
            records=case.records,
            wage_entries=case.wage_entries,
        )


def test_audit_closed_week_with_partial_payment_has_material_shortfall():
    from datetime import date, timedelta

    start = date(2026, 11, 2)
    end = start + timedelta(days=6)
    case = MonitoringScenario.model_validate(
        {
            "id": "audit-closed-week",
            "user_id": "worker",
            "employment_id": "job-weekly",
            "start": start,
            "end": end,
            "today": end + timedelta(days=2),
            "terms": [
                {
                    "terms_id": "terms-01",
                    "user_id": "worker",
                    "employment_id": "job-weekly",
                    "effective_from": start,
                    "arrangement": "weekly",
                    "rate_pkr": "6000",
                    "working_days_per_week": 6,
                    "weekly_holidays": ["sunday"],
                    "payday_weekday": "sunday",
                    "grace_days": 1,
                }
            ],
            "records": [
                {
                    "record_id": f"record-{i}",
                    "idempotency_key": str(i),
                    "user_id": "worker",
                    "employment_id": "job-weekly",
                    "kind": "work_day",
                    "work_date": start + timedelta(days=i),
                }
                for i in range(6)
            ]
            + [
                {
                    "record_id": "record-payment",
                    "idempotency_key": "partial-1",
                    "user_id": "worker",
                    "employment_id": "job-weekly",
                    "kind": "payment",
                    "payment_type": "partial",
                    "payment_date": end,
                    "amount_pkr": "1000",
                }
            ],
            "wage_entries": [],
            "expected": [],
        }
    )
    assert case.ledger().outstanding_pkr == Decimal("5000")
    alerts = _detect(case)
    shortfall = next((alert for alert in alerts if alert.kind == AlertKind.UNDERPAYMENT), None)
    assert shortfall is not None
    assert (shortfall.period_start, shortfall.period_end, shortfall.amount_pkr) == (start, end, Decimal("5000"))
    assert shortfall.classification == "contractual_shortfall"
    assert "record-payment" in shortfall.record_ids
