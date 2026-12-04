from datetime import date
from decimal import Decimal

from tests_p3.api.support import PREFIX, auth, grant, http_app


def test_audit_real_receipts_require_explicit_cross_source_reconciliation(tmp_path):
    day = date(2026, 11, 2).isoformat()
    period = {"start": day, "end": day}
    with http_app(tmp_path) as (client, _):
        grant(client)
        legacy = client.post(
            f"{PREFIX}/wages",
            json={"work_date": day, "amount_received_pkr": "800"},
            headers={**auth(), "Idempotency-Key": "fl-legacy-01"},
        )
        assert legacy.status_code == 200
        entry_id = legacy.json()["data"]["entry_id"]
        created = client.post(
            f"{PREFIX}/diary/records",
            json={"kind": "payment", "work_date": day, "amount_pkr": "800"},
            headers={**auth(), "Idempotency-Key": "fl-diary-01"},
        )
        assert created.status_code == 201
        record_id = created.json()["data"]["record_id"]
        analysed = client.get(f"{PREFIX}/wages/analysis", params=period, headers=auth())
        assert analysed.status_code == 200
        totals = analysed.json()["data"]["totals"]
        assert Decimal(totals["received_pkr"]) == Decimal("800")
        assert totals["outstanding_pkr"] is None
        assert [f["kind"] for f in totals["findings"]] == ["possible_duplicate"]
        assert set(totals["findings"][0]["record_ids"]) == {record_id, entry_id}

        target = f"{PREFIX}/diary/records/{record_id}"
        link = client.patch(target, json={"linked_wage_entry_id": entry_id}, headers={**auth(), "If-Match": '"1"'})
        assert link.status_code == 200
        totals = client.get(f"{PREFIX}/wages/analysis", params=period, headers=auth()).json()["data"]["totals"]
        assert Decimal(totals["received_pkr"]) == Decimal("800")
        assert totals["findings"] == []

        separate = client.patch(
            target,
            json={"linked_wage_entry_id": None, "separate_receipt": True},
            headers={**auth(), "If-Match": '"2"'},
        )
        assert separate.status_code == 200
        totals = client.get(f"{PREFIX}/wages/analysis", params=period, headers=auth()).json()["data"]["totals"]
        assert Decimal(totals["received_pkr"]) == Decimal("1600")
        assert totals["findings"] == []


def test_linked_advance_http_cash_and_offset_windows(tmp_path):
    cash_day, work_day = "2026-10-31", "2026-11-01"
    with http_app(tmp_path) as (client, _):
        grant(client)
        terms = client.post(
            f"{PREFIX}/employment/primary-job/terms",
            json={
                "employment_id": "primary-job",
                "effective_from": work_day,
                "arrangement": "daily",
                "rate_pkr": "1000",
            },
            headers={**auth(), "Idempotency-Key": "fl-advance-terms"},
        )
        assert terms.status_code == 201, terms.text
        for index, row in enumerate(
            (
                {"kind": "work_day", "work_date": work_day},
                {"kind": "advance", "work_date": work_day, "payment_date": cash_day, "amount_pkr": "300"},
            )
        ):
            record = client.post(
                f"{PREFIX}/diary/records",
                json=row,
                headers={**auth(), "Idempotency-Key": f"fl-advance-{index}"},
            )
            assert record.status_code == 201, record.text

        def totals(day):
            response = client.get(f"{PREFIX}/wages/analysis", params={"start": day, "end": day}, headers=auth())
            assert response.status_code == 200, response.text
            return response.json()["data"]["totals"]

        cash = totals(cash_day)
        credit = totals(work_day)
        assert Decimal(cash["advances_pkr"]) == Decimal("300")
        assert Decimal(cash["advances_applied_pkr"]) == 0
        assert Decimal(credit["advances_pkr"]) == 0
        assert Decimal(credit["advances_applied_pkr"]) == Decimal("300")
        assert Decimal(credit["outstanding_pkr"]) == Decimal("700")
