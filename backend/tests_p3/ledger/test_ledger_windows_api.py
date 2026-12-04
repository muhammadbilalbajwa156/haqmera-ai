from datetime import date
from decimal import Decimal

import pytest

from haqmera.assistant import greeting
from haqmera.monitoring import service as monitoring
from haqmera.schemas.domain import WageEntry
from tests_p3.api.support import JOB, PREFIX, UID, auth, grant, http_app
from tests_p3.api.test_audit_runtime import create_job, employment_consent


def _post(client, path, key, **body):
    response = client.post(f"{PREFIX}{path}", json=body, headers={**auth(), "Idempotency-Key": key})
    assert response.status_code in {200, 201}, response.text
    return response.json()["data"]


def _get(client, path, **params):
    response = client.get(f"{PREFIX}{path}", params=params, headers=auth())
    assert response.status_code == 200, response.text
    return response.json()["data"]


@pytest.mark.parametrize("reader", ["analysis", "investigate", "report", "greeting", "monitoring"])
def test_receipt_outside_work_window_is_visible_on_payment_date(reader, tmp_path, monkeypatch):
    receipt_day = "2026-10-31"
    work_day = "2026-08-01"
    period = {"start": receipt_day, "end": receipt_day}
    monkeypatch.setattr(greeting, "local_today", lambda: date.fromisoformat(receipt_day))
    monkeypatch.setattr(monitoring, "pakistan_today", lambda: date(2026, 11, 10))
    with http_app(tmp_path) as (client, repo):
        grant(client)
        _post(
            client,
            f"/employment/{JOB}/terms",
            "daily-terms",
            employment_id=JOB,
            effective_from=receipt_day,
            arrangement="daily",
            rate_pkr="100",
        )
        _post(client, "/diary/records", "attendance", kind="work_day", work_date=receipt_day)
        receipt = _post(
            client,
            "/diary/records",
            "salary-receipt",
            kind="payment",
            payment_type="salary",
            work_date=work_day,
            payment_date=receipt_day,
            amount_pkr="90",
        )
        if reader == "report":
            report = _post(client, "/reports/wages", "daily-report", kind="daily_statement", language="en", **period)
            assert receipt["record_id"] in report["record_ids"]
            return
        if reader == "greeting":
            profile = client.portal.call(repo.get_profile, UID)
            client.portal.call(
                lambda: repo.upsert_profile(
                    profile.model_copy(update={"onboarding_completed": True}), expected_version=profile.version
                )
            )
            greeting_data = _post(client, "/assistant/greeting", "greeting-request", event="manual_replay")
            facts = {fact["key"]: fact for fact in greeting_data["facts"]}
            assert Decimal(facts["today_total"]["value"]) == Decimal("90")
            assert facts["today_total"]["source_record_ids"] == [receipt["record_id"]]
            return
        if reader == "monitoring":
            alerts = _get(client, "/alerts")
            shortfall = next(
                alert for alert in alerts if alert["kind"] == "underpayment" and alert["period_start"] == receipt_day
            )
            assert Decimal(shortfall["amount_pkr"]) == Decimal("10")
            assert receipt["record_id"] in shortfall["record_ids"]
            return
        ledger = (
            _get(client, "/wages/analysis", **period)["totals"]
            if reader == "analysis"
            else _post(client, "/wages/investigate", "investigation", **period)["ledger"]
        )
        assert Decimal(ledger["received_pkr"]) == Decimal("90")
        assert Decimal(ledger["outstanding_pkr"]) == Decimal("10")
        assert ledger["findings"][0]["kind"] == "payment_coverage"
        assert receipt["record_id"] in ledger["record_ids"]
        assert Decimal(_get(client, "/wages/analysis", start=work_day, end=work_day)["totals"]["received_pkr"]) == 0


@pytest.mark.parametrize(
    ("arrangement", "divisor", "dates"),
    [
        ("weekly", "working_days_per_week", ["2026-10-26", "2026-10-31", "2026-11-01"]),
        ("monthly", "working_days_per_month", ["2026-11-01", "2026-11-05", "2026-11-06"]),
    ],
)
def test_ledger_subwindows_preserve_pay_cycle_rounding(arrangement, divisor, dates, tmp_path):
    first, second, last = dates
    with http_app(tmp_path) as (client, _):
        grant(client)
        _post(
            client,
            f"/employment/{JOB}/terms",
            "period-terms",
            employment_id=JOB,
            effective_from=first,
            arrangement=arrangement,
            rate_pkr="100",
            **{divisor: 3},
        )
        # Attendance preceding the requested window can come from either source.
        wage_day = first if arrangement == "weekly" else second
        _post(client, "/wages", "legacy-attendance", work_date=wage_day, amount_received_pkr="1")
        for day in dates:
            if day != wage_day:
                _post(client, "/diary/records", f"attendance-{day}", kind="work_day", work_date=day)

        full = _get(client, "/wages/analysis", start=first, end=last)["totals"]
        by_day = {line["work_date"]: line for line in full["days"]}
        assert Decimal(full["expected_pkr"]) == Decimal("100")
        assert [Decimal(by_day[day]["expected_pkr"]) for day in dates] == [
            Decimal("33.34"),
            Decimal("33.33"),
            Decimal("33.33"),
        ]
        for day in (second, last):
            narrow = _get(client, "/wages/analysis", start=day, end=day)["totals"]
            assert narrow["days"] == [by_day[day]]
        investigated = _post(client, "/wages/investigate", "narrow-investigation", start=last, end=last)["ledger"]
        assert investigated["days"] == [by_day[last]]


def test_legacy_summary_uses_each_job_rate_for_split_receipts(tmp_path):
    day = "2026-11-02"
    with http_app(tmp_path) as (client, _):
        employment_consent(client)
        primary = create_job(client, occupation="Cook", wage_period="daily", wage_amount_pkr="1200")
        secondary = create_job(client, occupation="Driver", wage_period="daily", wage_amount_pkr="800")
        for job, amounts in ((primary, ("700", "500")), (secondary, ("400", "300"))):
            assert (
                client.patch(f"{PREFIX}/employment/{job}", headers=auth(), json={"is_primary": True}).status_code == 200
            )
            for index, amount in enumerate(amounts):
                entry = _post(client, "/wages", f"wage-{job}-{index}", work_date=day, amount_received_pkr=amount)
                assert entry["employment_id"] == job

        summary = _get(client, "/wages/summary", start=day, end=day)
        assert summary["entry_count"] == 4
        assert Decimal(summary["total_received_pkr"]) == Decimal("1900")
        assert Decimal(summary["total_expected_pkr"]) == Decimal("2000")
        assert Decimal(summary["total_difference_pkr"]) == Decimal("-100")
        assert summary["underpaid_days"] == 1
        assert {
            Decimal(line["amount_received_pkr"]): Decimal(line["expected_amount_pkr"])
            for line in summary["comparisons"]
        } == {Decimal("1200"): Decimal("1200"), Decimal("700"): Decimal("800")}
        assert client.delete(f"{PREFIX}/employment/{primary}", headers=auth()).status_code == 200
        assert _get(client, "/wages/summary", start=day, end=day) == summary


def test_legacy_summary_retains_profile_terms_for_unassigned_receipts(tmp_path):
    day = "2026-11-02"
    with http_app(tmp_path) as (client, repo):
        employment_consent(client)
        create_job(client, occupation="Cook", wage_period="daily", wage_amount_pkr="1200")
        entry = WageEntry(
            entry_id="unassigned-wage",
            user_id=UID,
            source_request_id="legacy-request",
            idempotency_key="unassigned-wage",
            work_date=date.fromisoformat(day),
            amount_received_pkr=Decimal("1000"),
        )
        client.portal.call(repo.create_wage_entry, entry)
        summary = _get(client, "/wages/summary", start=day, end=day)
        assert summary["entry_count"] == 1
        assert Decimal(summary["total_expected_pkr"]) == Decimal("1200")
        assert Decimal(summary["total_difference_pkr"]) == Decimal("-200")
