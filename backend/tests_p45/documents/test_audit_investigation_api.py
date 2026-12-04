from datetime import date, timedelta

from haqmera.storage.rights_store import build_rights_store
from tests_p45.vault.fixtures import app as app
from tests_p45.vault.support import PREFIX, UID, auth, evidence


def data(response, status=200):
    assert response.status_code == status, response.text
    return response.json()["data"]


def job_and_inputs(app):
    client, _, _ = app
    day = date(2025, 8, 4)
    data(
        client.patch(
            f"{PREFIX}/profile/consents", headers=auth(), json={"consents": {"store_employment_details": True}}
        )
    )
    job = data(
        client.post(
            f"{PREFIX}/employment",
            headers=auth(),
            json={
                "province": "punjab",
                "occupation": "domestic worker",
                "employer_name": "Worker-reported employer",
                "wage_amount_pkr": "1250.00",
                "wage_period": "daily",
                "payment_schedule": "daily",
                "hours_per_day": 8,
                "start_date": day.isoformat(),
            },
        ),
        201,
    )
    fields = {"employment_id": job["employment_id"], "start": day.isoformat(), "end": day.isoformat()}
    add_row(
        client,
        "work",
        {"kind": "work_day", "work_date": day.isoformat(), "hours_worked": "8", "employment_id": job["employment_id"]},
    )
    return day, fields


def add_row(client, key, values):
    return data(client.post(f"{PREFIX}/diary/records", headers={**auth(), "Idempotency-Key": key}, json=values), 201)


def draft(client, investigation):
    return data(
        client.post(
            f"{PREFIX}/complaints/generate",
            headers={**auth(), "Idempotency-Key": "generate"},
            json={"investigation_id": investigation["investigation_id"], "language": "en"},
        ),
        201,
    )["versions"][0]["content"]


def test_saved_pre_payment_assessment_never_contributes_stale_operative_case_money(app):
    client, _, _ = app
    day, period = job_and_inputs(app)
    saved = data(client.post(f"{PREFIX}/rights/check", headers=auth(), json=period))
    assert saved["facts"]["recorded_received_pkr"] == "0.00"
    add_row(
        client,
        "receipt",
        {
            "kind": "payment",
            "work_date": day.isoformat(),
            "amount_pkr": "800.25",
            "employment_id": period["employment_id"],
        },
    )
    result = data(
        client.post(
            f"{PREFIX}/complaints/investigate",
            headers=auth(),
            json={**period, "issue": "unpaid_wages", "assessment_id": saved["assessment_id"]},
        ),
        201,
    )
    content = draft(client, result)
    assert not any(fact["key"] == "recorded_received_pkr" for fact in content["employment_summary"])
    assert {fact["key"]: fact["value"] for fact in content["calculations"]}["received_pkr"] == "800.25"
    assert result["outstanding_pkr"] == "449.75"
    assert result["historical_assessment"]["assessment_id"] == saved["assessment_id"]
    assert result["historical_assessment"]["created_at"] == saved["created_at"]
    historical_cash = result["historical_assessment"]["sourced_facts"]["recorded_received_pkr"]
    assert historical_cash["provenance"] == "system_calculated"
    assert historical_cash["value"] == "0.00"


def test_investigation_reuses_timing_without_saved_check_and_prints_confirmed_actual_date(app):
    client, repo, _ = app
    day, period = job_and_inputs(app)
    paid_on = (day + timedelta(days=7)).isoformat()
    receipt = add_row(
        client,
        "late-receipt",
        {
            "kind": "payment",
            "payment_type": "salary",
            "covers_from": day.isoformat(),
            "covers_to": day.isoformat(),
            "amount_pkr": "800",
            "payment_date": paid_on,
            "employment_id": period["employment_id"],
        },
    )
    store = build_rights_store(repo)
    item = evidence(UID).model_copy(update={"linked_record_ids": [receipt["record_id"]]})
    client.portal.call(store.put_evidence_item, item)
    from haqmera.schemas.rights import EvidenceExtraction, ExtractedField

    extraction = EvidenceExtraction(
        extraction_id="late-date",
        user_id=UID,
        evidence_id=item.evidence_id,
        model_calls=0,
        fields=[ExtractedField(name="payment_date", value=paid_on, confidence="high")],
    )
    client.portal.call(store.put_extraction, extraction)
    data(
        client.post(
            f"{PREFIX}/evidence/extractions/late-date/review",
            headers=auth(),
            json={"fields": [{"field_index": 0, "decision": "confirmed"}]},
        )
    )
    checked = data(client.post(f"{PREFIX}/rights/check", headers=auth(), json=period))
    assert "potential_late_payment" in {row["message_key"] for row in checked["concerns"]}
    result = data(
        client.post(
            f"{PREFIX}/complaints/investigate",
            headers=auth(),
            json={
                **period,
                "issue": "unpaid_wages",
                "evidence_ids": [item.evidence_id],
            },
        ),
        201,
    )
    assert "assessment_concern:legal_requirement:wage_payment" in result["uncertainties"]
    assert any(
        row["message_key"] == "potential_late_payment" and row["params"]["paid"] == paid_on
        for row in result["assessment_concerns"]
    )
    assert any(
        fact["key"] == "payment_date" and fact["value"] == paid_on for fact in draft(client, result)["relevant_dates"]
    )
