import csv
from decimal import Decimal
from io import BytesIO, StringIO
from zipfile import ZipFile

import pytest

from haqmera.schemas.diary import Alert, AlertKind
from haqmera.storage.diary import DiaryRepository
from tests_p3.api.support import JOB, OTHER, PREFIX, UID, auth, grant, http_app
from tests_p3.api.test_audit_runtime import create_job, employment_consent

DAY = "2026-10-01"
PAID = "2026-12-01"
WINDOW = {"start": DAY, "end": DAY}


def _post(client, path, key, body, *, uid=UID):
    return client.post(f"{PREFIX}{path}", json=body, headers={**auth(uid), "Idempotency-Key": key})


@pytest.mark.parametrize("linked", [False, True])
def test_earned_window_keeps_legacy_receipt_matches_from_later_cash_date(tmp_path, linked):
    with http_app(tmp_path) as (client, _):
        grant(client)
        legacy = _post(client, "/wages", "legacy-covered", {"work_date": PAID, "amount_received_pkr": "75.00"})
        assert legacy.status_code == 200
        legacy_id = legacy.json()["data"]["entry_id"]
        body = {
            "kind": "payment",
            "payment_type": "salary",
            "covers_from": DAY,
            "covers_to": DAY,
            "payment_date": PAID,
            "amount_pkr": "75.00",
        }
        if linked:
            body["linked_wage_entry_id"] = legacy_id
        diary = _post(client, "/diary/records", "diary-covered", body)
        assert diary.status_code == 201, diary.text
        diary_id = diary.json()["data"]["record_id"]

        window = client.get(f"{PREFIX}/wages/analysis", params=WINDOW, headers=auth()).json()["data"]["totals"]
        combined = client.get(f"{PREFIX}/wages/analysis", params={"start": DAY, "end": PAID}, headers=auth()).json()[
            "data"
        ]["totals"]
        assert window["days"][0] == combined["days"][0]
        if linked:
            (result,) = window["receipt_allocations"]
            assert set(result["record_ids"]) == {legacy_id, diary_id}
            assert Decimal(window["received_pkr"]) == Decimal("75")
            assert not window["findings"]
        else:
            (finding,) = window["findings"]
            assert finding["kind"] == "possible_duplicate"
            assert set(finding["record_ids"]) == {legacy_id, diary_id}
            assert Decimal(window["received_pkr"]) == 0
            assert window["outstanding_pkr"] is None


def test_diary_receipt_link_rejects_other_owner_and_mismatched_cash(tmp_path):
    with http_app(tmp_path) as (client, _):
        grant(client)
        grant(client, OTHER)
        draft = {"work_date": DAY, "amount_received_pkr": "75"}
        foreign_id = _post(client, "/wages", "foreign-receipt", draft, uid=OTHER).json()["data"]["entry_id"]
        own_id = _post(client, "/wages", "worker-receipt", draft).json()["data"]["entry_id"]
        body = {"kind": "payment", "payment_date": DAY, "amount_pkr": "100"}
        for identifier, status in [(foreign_id, 404), (own_id, 422)]:
            rejected = _post(client, "/diary/records", "link-attempt", body | {"linked_wage_entry_id": identifier})
            assert rejected.status_code == status
        valid = _post(
            client, "/diary/records", "link-attempt", body | {"linked_wage_entry_id": own_id, "cash_received_pkr": "75"}
        )
        assert valid.status_code == 201
        identifier = valid.json()["data"]["record_id"]
        correction = client.patch(
            f"{PREFIX}/diary/records/{identifier}",
            json={"cash_received_pkr": "70"},
            headers={**auth(), "If-Match": '"1"'},
        )
        assert correction.status_code == 422


def test_jobless_sync_retry_keeps_the_original_job_after_primary_switch(tmp_path):
    with http_app(tmp_path) as (client, _):
        grant(client)
        employment_consent(client)
        first = create_job(client, employer_name="First job")
        second = create_job(client, employer_name="Second job")
        record_id = "offline-creation-01"
        body = {
            "device_id": "offline-device",
            "operations": [
                {
                    "op": "create",
                    "record_id": record_id,
                    "idempotency_key": "sync-first-create",
                    "record": {"kind": "work_day", "work_date": DAY},
                }
            ],
        }
        path = f"{PREFIX}/diary/sync"
        initial = client.post(path, json=body, headers=auth()).json()["data"]["results"][0]
        assert initial["result"] == "applied"
        switched = client.patch(
            f"{PREFIX}/employment/{second}",
            json={"is_primary": True},
            headers={**auth(), "If-Match": '"0"'},
        )
        assert switched.status_code == 200
        replay = client.post(path, json=body, headers=auth()).json()["data"]["results"][0]
        saved = client.get(f"{PREFIX}/diary/records/{record_id}", headers=auth()).json()["data"]
        assert replay["result"] == "duplicate"
        assert saved["employment_id"] == first


def test_diary_correction_cannot_set_overtime_above_total_hours(tmp_path):
    with http_app(tmp_path) as (client, _):
        grant(client)
        response = _post(
            client,
            "/diary/records",
            "valid-hours",
            {"kind": "work_day", "work_date": DAY, "hours_worked": "8", "overtime_hours": "2"},
        )
        assert response.status_code == 201
        record_id = response.json()["data"]["record_id"]
        url = f"{PREFIX}/diary/records/{record_id}"
        response = client.patch(url, json={"hours_worked": "1"}, headers={**auth(), "If-Match": '"1"'})
        assert response.status_code == 422
        stored = client.get(url, headers=auth())
        assert stored.headers["ETag"] == '"1"'
        assert stored.json()["data"]["hours_worked"] == "8"


def test_csv_report_is_private_paginated_and_verified_on_download(tmp_path):
    with http_app(tmp_path) as (client, _):
        grant(client)
        profile = client.patch(f"{PREFIX}/profile", json={"display_name": " =1+1"}, headers=auth())
        assert profile.status_code == 200
        payment = _post(
            client, "/diary/records", "csv-payment", {"kind": "payment", "payment_date": DAY, "amount_pkr": "800.25"}
        )
        assert payment.status_code == 201
        body = {"kind": "daily_statement", **WINDOW, "include_worker_name": True}
        pdf = _post(client, "/reports/wages", "pdf-export", body)
        csv_report = _post(client, "/reports/wages?format=csv", "csv-export", body)
        assert pdf.status_code == csv_report.status_code == 201
        meta = csv_report.json()["data"]
        report_id = meta["report_id"]
        assert meta["format"] == "csv"
        assert meta["pages"] == 0
        assert _post(client, "/reports/wages?format=csv", "csv-export", body).json()["data"] == meta
        assert _post(client, "/reports/wages", "csv-export", body).status_code == 409
        first = client.get(f"{PREFIX}/reports", params={"limit": 1}, headers=auth()).json()["data"]
        assert first["items"] == [meta]
        second = client.get(f"{PREFIX}/reports", params={"cursor": first["next_cursor"]}, headers=auth()).json()["data"]
        assert second["items"] == [pdf.json()["data"]]
        assert second["next_cursor"] is None

        download_url = f"{PREFIX}/reports/{report_id}/download"
        assert client.get(download_url, headers=auth(OTHER)).status_code == 404
        assert client.get(f"{PREFIX}/reports", headers=auth(OTHER)).json()["data"]["items"] == []
        download = client.get(download_url, headers=auth())
        assert download.headers["content-type"].startswith("text/csv")
        assert download.headers["content-disposition"].endswith('.csv"')
        total, day = csv.DictReader(StringIO(download.content.decode("utf-8-sig")))
        assert total["worker_name"] == "'=1+1"
        assert total["expected_pkr"] == "" and total["outstanding_pkr"] == ""
        assert total["received_pkr"] == day["received_pkr"] == "800.25"
        assert payment.json()["data"]["record_id"] in day["worker_record_ids"]
        exported = client.get(f"{PREFIX}/account/export?format=zip", headers=auth())
        with ZipFile(BytesIO(exported.content)) as archive:
            assert archive.read(f"reports/{report_id}.csv") == download.content
        (tmp_path / "objects" / meta["storage_path"]).write_bytes(b"x" * meta["size_bytes"])
        broken = client.get(download_url, headers=auth())
        assert broken.status_code == 503
        assert broken.json()["error"]["code"] == "STORAGE_UNAVAILABLE"


def test_read_notification_is_owned_idempotent_and_removes_it_from_unread(tmp_path):
    with http_app(tmp_path) as (client, repo):
        grant(client)
        notice = Alert(
            alert_id="test-notice-01",
            user_id=UID,
            employment_id=JOB,
            kind=AlertKind.UNDERPAYMENT,
            severity="warning",
            dedupe_key="test-notice-01",
            message_key="underpayment",
        )
        store = DiaryRepository(repo, enforce_wage_consent=True)
        client.portal.call(store.upsert_alert, notice)
        client.portal.call(store.upsert_alert, notice)
        endpoint = f"{PREFIX}/notifications"
        listing = client.get(endpoint, params={"unread_only": True}, headers=auth()).json()["data"]
        (item,) = listing
        assert item["source_id"] == notice.alert_id
        mark = f"{endpoint}/{item['notification_id']}/read"
        assert client.post(mark, headers=auth(OTHER)).status_code == 404
        assert client.post(mark, headers=auth()).json()["data"]["read"] is True
        assert client.post(mark, headers=auth()).json()["data"]["read"] is True
        assert client.get(endpoint, params={"unread_only": True}, headers=auth()).json()["data"] == []


def test_case_reminder_kind_requires_the_case_workflow(tmp_path):
    with http_app(tmp_path) as (client, _):
        grant(client)
        response = _post(client, "/reminders", "fake-case-reminder", {"kind": "case_follow_up"})
        assert response.status_code == 422
        assert client.get(f"{PREFIX}/reminders", headers=auth()).json()["data"] == []


def test_voice_confirmation_rechecks_wage_consent_in_write_transaction(tmp_path, monkeypatch):
    from haqmera.runtime.state_changes import DefaultStateChangeApplier
    from haqmera.runtime.writes import set_consents
    from haqmera.security.consent import Consent

    save = DefaultStateChangeApplier._save_diary

    async def revoke_before_write(self, user_id, proposal, confirmation_id):
        await set_consents(self.repo, user_id, {Consent.WAGE_RECORDS: False})
        return await save(self, user_id, proposal, confirmation_id)

    monkeypatch.setattr(DefaultStateChangeApplier, "_save_diary", revoke_before_write)
    with http_app(tmp_path) as (client, _):
        employment_consent(client)
        job = create_job(client)
        session = client.post(f"{PREFIX}/sessions", headers=auth()).json()["data"]["session_id"]
        message = client.post(
            f"{PREFIX}/agent/message",
            headers=auth(),
            json={
                "session_id": session,
                "client_operation_id": "audit-racing-consent",
                "action": "ATTENDANCE_RECORD",
                "action_payload": {"kind": "work_day", "work_date": DAY, "employment_id": job},
            },
        )
        confirmation = message.json()["data"]["pending_confirmation"]["confirmation_id"]
        approved = _post(
            client,
            "/agent/confirm",
            "audit-confirm-consent",
            {"session_id": session, "confirmation_id": confirmation, "approved": True},
        )
        assert approved.json()["data"]["results"][0]["error_code"] == "CONSENT_REQUIRED"
        assert client.get(f"{PREFIX}/attendance", headers=auth()).json()["data"] == []


def test_greeting_omits_totals_when_a_bounded_read_is_truncated(tmp_path, monkeypatch):
    from datetime import date

    from haqmera.assistant import greeting
    from haqmera.schemas.domain import WageEntry

    monkeypatch.setattr(greeting, "local_today", lambda: date.fromisoformat(DAY))
    with http_app(tmp_path) as (client, repo):
        grant(client)
        profile = client.portal.call(repo.get_profile, UID)
        client.portal.call(
            lambda: repo.upsert_profile(
                profile.model_copy(update={"onboarding_completed": True}), expected_version=profile.version
            )
        )

        async def seed():
            for index in range(63):
                await repo.create_wage_entry(
                    WageEntry(
                        user_id=UID,
                        entry_id=f"receipt-{index}",
                        source_request_id="test",
                        idempotency_key=f"greeting-{index}",
                        amount_received_pkr="1",
                        work_date=DAY,
                        employment_id=JOB,
                    )
                )

        client.portal.call(seed)
        result = client.post(f"{PREFIX}/assistant/greeting", json={"event": "manual_replay"}, headers=auth())
        assert result.status_code == 200
        facts = {fact["key"] for fact in result.json()["data"]["facts"]}
        assert facts.isdisjoint({"today_total", "month_total", "records_this_month", "month_outstanding"})


def test_conflicting_earned_ranges_for_one_receipt_are_held_in_each_window(tmp_path):
    second_day = "2026-10-03"
    with http_app(tmp_path) as (client, _):
        grant(client)
        legacy = _post(client, "/wages", "shared-wage", {"work_date": PAID, "amount_received_pkr": "75"})
        wage_id = legacy.json()["data"]["entry_id"]
        receipts = []
        for day in (DAY, second_day):
            result = _post(
                client,
                "/diary/records",
                f"shared-{day}",
                {
                    "kind": "payment",
                    "payment_type": "partial",
                    "payment_date": PAID,
                    "amount_pkr": "75",
                    "covers_from": day,
                    "covers_to": day,
                    "linked_wage_entry_id": wage_id,
                },
            )
            assert result.status_code == 201
            receipts.append(result.json()["data"]["record_id"])
        for date in (DAY, second_day):
            report = client.get(f"{PREFIX}/wages/analysis", params={"start": date, "end": date}, headers=auth()).json()[
                "data"
            ]["totals"]
            (finding,) = report["findings"]
            assert finding["kind"] == "possible_duplicate"
            assert set(finding["record_ids"]) == {wage_id, *receipts}
            assert Decimal(report["received_pkr"]) == 0
            assert report["outstanding_pkr"] is None


def test_assistant_payment_readback_distinguishes_gross_and_actual_cash(tmp_path):
    with http_app(tmp_path) as (client, _):
        employment_consent(client)
        job = create_job(client)
        preference = client.patch(f"{PREFIX}/preferences", json={"language": "en"}, headers=auth())
        assert preference.status_code == 200
        session = client.post(f"{PREFIX}/sessions", headers=auth()).json()["data"]["session_id"]
        response = client.post(
            f"{PREFIX}/agent/message",
            headers=auth(),
            json={
                "session_id": session,
                "action": "ATTENDANCE_RECORD",
                "action_payload": {
                    "employment_id": job,
                    "kind": "payment",
                    "payment_date": DAY,
                    "amount_pkr": "1200",
                    "cash_received_pkr": "0",
                },
            },
        )
        answer = response.json()["data"]
        assert answer["execution"]["model_calls"] == 0
        summary = answer["pending_confirmation"]["change"]["summary_for_user"]
        assert "gross pay Rs 1,200" in summary
        assert "cash received Rs 0" in summary
        assert client.get(f"{PREFIX}/diary/records", headers=auth()).json()["data"] == []


def test_offline_batch_reconciles_once_per_job_and_trigger(tmp_path, monkeypatch):
    from tests_p3.api.support import fakes

    calls = fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        grant(client)
        batch = {
            "device_id": "offline-device",
            "operations": [
                {
                    "op": "create",
                    "record_id": f"offline-note-{index}",
                    "idempotency_key": f"offline-key-{index}",
                    "record": {"kind": "note", "work_date": DAY, "note": "Fixture"},
                }
                for index in range(10)
            ],
        }
        response = _post(client, "/diary/sync", "batch", batch)
        assert response.status_code == 200
        assert {row["result"] for row in response.json()["data"]["results"]} == {"applied"}
        assert calls["monitoring"] == [(UID, "record_created", {JOB})]
