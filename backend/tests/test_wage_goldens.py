"""Run every golden case against Agent A's deterministic tools when available."""

import pytest

from evaluations.data import NumberCase, WageCase, load_jsonl
from evaluations.run_wage_eval import check_number, check_wage


def test_wage_calculator_matches_goldens() -> None:
    calculator = pytest.importorskip(
        "haqmera.tools.wage_calculator", reason="Agent A wage calculator has not been integrated"
    )
    mismatches = {
        case.id: diff for case in load_jsonl("wage_golden.jsonl", WageCase) if (diff := check_wage(case, calculator))
    }
    assert not mismatches


def test_number_parser_matches_goldens() -> None:
    parser = pytest.importorskip("haqmera.tools.number_parser", reason="Agent A number parser has not been integrated")
    mismatches = [case.id for case in load_jsonl("numbers_golden.jsonl", NumberCase) if check_number(case, parser)]
    assert not mismatches


def test_audit_wage_summary_charges_one_daily_expectation_for_split_receipts(app_client):
    from haqmera.schemas.common import pakistan_today

    day = pakistan_today().isoformat()
    headers = app_client.headers()
    profile = app_client.http.patch(
        "/api/v1/profile", json={"employment": {"pay_basis": "daily", "agreed_rate_pkr": "1200"}}, headers=headers
    )
    assert profile.status_code == 200, profile.text
    for amount in ("700", "500"):
        receipt = app_client.http.post(
            "/api/v1/wages",
            json={"amount_received_pkr": amount, "work_date": day},
            headers={**headers, "Idempotency-Key": f"audit-receipt-{amount}"},
        )
        assert receipt.status_code == 200, receipt.text
    summary = app_client.http.get("/api/v1/wages/summary", headers=headers).json()["data"]
    assert summary["entry_count"] == 2
    assert summary["total_expected_pkr"] == "1200.00"
    assert summary["total_difference_pkr"] == "0.00"
    assert summary["underpaid_days"] == 0
