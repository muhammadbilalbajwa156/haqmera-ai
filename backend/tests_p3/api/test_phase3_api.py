from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import pytest

from haqmera.schemas.diary import Alert, AlertKind, AlertSeverity, Notification, ReportKind
from haqmera.storage.diary import build_diary_store
from tests_p3.api.support import JOB, KEY, OTHER, PREFIX, TODAY, UID, auth, fakes, grant, http_app
from tests_p45.vault.support import pdf as _valid_pdf

PDF = _valid_pdf(b"synthetic worker receipt")


def test_diary_versions_etags_consent_and_thin_views(tmp_path, monkeypatch):
    calls = fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        body = {"kind": "work_day", "work_date": TODAY, "hours_worked": "8"}
        # New user has no wage-record consent.
        start = client.post(f"{PREFIX}/attendance", json=body, headers={**auth(), **KEY})
        assert (start.status_code, start.json()["error"]["code"]) == (403, "CONSENT_REQUIRED")
        grant(client)
        created = client.post(f"{PREFIX}/attendance", json=body, headers={**auth(), **KEY})
        assert (created.status_code, created.headers["etag"]) == (201, '"1"')
        record = created.json()["data"]
        url = f"{PREFIX}/diary/records/{record['record_id']}"
        assert client.get(url, headers=auth()).json()["data"] == record
        assert client.get(f"{PREFIX}/attendance", headers=auth()).json()["data"] == [record]
        assert client.get(f"{PREFIX}/overtime", headers=auth()).json()["data"] == []
        duplicate = client.post(f"{PREFIX}/diary/records", json=body, headers={**auth(), **KEY})
        assert duplicate.status_code == 200 and duplicate.json()["data"] == record
        conflict = client.post(f"{PREFIX}/attendance", json={**body, "hours_worked": "9"}, headers={**auth(), **KEY})
        assert conflict.status_code == 409
        edited = client.patch(url, json={"hours_worked": "9"}, headers={**auth(), "If-Match": '"1"'})
        assert (edited.status_code, edited.headers["etag"], edited.json()["data"]["hours_worked"]) == (200, '"2"', "9")
        stale = client.delete(url, params={"base_version": 1}, headers=auth())
        assert (stale.status_code, stale.headers["etag"], stale.json()["error"]["code"]) == (409, '"2"', "CONFLICT")
        deleted = client.delete(url, params={"base_version": 2}, headers=auth())
        assert deleted.status_code == 200 and deleted.json()["data"]["status"] == "deleted"
        assert not client.get(f"{PREFIX}/attendance", headers=auth()).json()["data"]
        assert (
            len(
                client.get(f"{PREFIX}/diary/records", params={"include_deleted": "true"}, headers=auth()).json()["data"]
            )
            == 1
        )
        assert [trigger for _, trigger, _ in calls["monitoring"]] == [
            "record_created",
            "record_updated",
            "record_deleted",
        ]


def test_sync_mixed_items_replay_conflict_and_cross_user(tmp_path, monkeypatch):
    fakes(monkeypatch)
    create = {
        "op": "create",
        "record_id": "client-record-001",
        "idempotency_key": "op-one",
        "record": {"kind": "payment", "work_date": TODAY, "amount_pkr": "120.00"},
    }
    update = {
        "op": "update",
        "record_id": create["record_id"],
        "idempotency_key": "op-two",
        "base_version": 1,
        "patch": {"base_version": 1, "amount_pkr": "130.00"},
    }
    with http_app(tmp_path) as (client, _):
        grant(client)
        grant(client, OTHER)

        def sync(*rows, uid=UID):
            result = client.post(
                f"{PREFIX}/diary/sync", json={"device_id": "device-01", "operations": rows}, headers=auth(uid)
            )
            assert result.status_code == 200
            return result.json()["data"]["results"]

        rows = sync(create, None, {"op": "explode", "record_id": "client-invalid"}, update, create, update)
        assert [row["result"] for row in rows] == [
            "applied",
            "rejected",
            "rejected",
            "applied",
            "duplicate",
            "duplicate",
        ]
        stale = sync({**update, "idempotency_key": "op-three"})[0]
        assert stale["result"] == "conflict"
        assert stale["server_record"]["amount_pkr"] == "130.00"
        assert stale["server_version"] == 2
        reused = sync({**create, "idempotency_key": "op-two"})[0]
        assert reused["error_code"] == "IDEMPOTENCY_CONFLICT" and reused["server_record"]["version"] == 2
        assert sync(update, uid=OTHER)[0]["error_code"] == "NOT_FOUND"
        delete = {"op": "delete", "record_id": create["record_id"], "base_version": 2, "idempotency_key": "op-four"}
        assert [row["result"] for row in sync(delete, delete)] == ["applied", "duplicate"]


def test_legacy_wages_and_ledger_reads_and_terms(tmp_path, monkeypatch):
    calls = fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        grant(client)
        wages = client.post(
            f"{PREFIX}/wages", json={"work_date": TODAY, "amount_received_pkr": "300"}, headers={**auth(), **KEY}
        )
        assert wages.status_code == 200
        assert len(client.get(f"{PREFIX}/wages", headers=auth()).json()["data"]) == 1
        assert client.get(f"{PREFIX}/wages/summary", headers=auth()).status_code == 200
        path = f"{PREFIX}/employment/{JOB}/terms"
        term = client.post(
            path,
            json={
                "employment_id": JOB,
                "effective_from": TODAY,
                "arrangement": "daily",
                "rate_pkr": "1000",
            },
            headers={**auth(), **KEY},
        )
        assert term.status_code == 201
        assert client.get(path, headers=auth()).json()["data"] == [term.json()["data"]]
        period = {"start": TODAY, "end": TODAY}
        analysis = client.get(f"{PREFIX}/wages/analysis", params=period, headers=auth()).json()["data"]
        discrepancies = client.get(f"{PREFIX}/wages/discrepancies", params=period, headers=auth()).json()["data"]
        investigations = client.post(f"{PREFIX}/wages/investigate", json=period, headers=auth()).json()["data"]
        assert analysis["totals"]["received_pkr"] == "300"
        assert discrepancies["ledger"]["received_pkr"] == "300"
        assert investigations["findings"][0]["message_key"] == "underpayment"
        assert investigations["model_calls"] == 0
        assert [entry[1] for entry in calls["monitoring"]] == ["wage_entry", "terms_changed"]


@pytest.mark.parametrize("kind", list(ReportKind))
def test_reports_use_real_pdf_renderer_for_every_kind(kind, tmp_path, monkeypatch):
    calls = fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        grant(client)
        route = f"{PREFIX}/reports/{'attendance' if kind == ReportKind.ATTENDANCE else 'wages'}"
        args = {"kind": kind.value, "start": TODAY, "end": TODAY, "language": "ur", "script": "roman"}
        created = client.post(route, json=args, headers={**auth(), **KEY})
        assert created.status_code == 201, created.json()
        meta = created.json()["data"]
        base = f"{PREFIX}/reports/{meta['report_id']}"
        assert client.get(base, headers=auth()).json()["data"] == meta
        downloaded = client.get(f"{base}/download", headers=auth())
        assert downloaded.headers["content-type"] == "application/pdf"
        assert downloaded.content.startswith(b"%PDF-")
        assert len(downloaded.content) == meta["size_bytes"]
        assert sha256(downloaded.content).hexdigest() == meta["sha256"]
        assert meta["pages"] >= 1
        assert client.post(route, json=args, headers={**auth(), **KEY}).json()["data"] == meta
        assert client.post(route, json={**args, "language": "en"}, headers={**auth(), **KEY}).status_code == 409
        assert not calls["extraction"]


def test_alerts_notifications_and_reminders(tmp_path, monkeypatch):
    fakes(monkeypatch)
    with http_app(tmp_path) as (client, repo):
        grant(client)
        store = build_diary_store(repo)
        alert = Alert(
            alert_id="alert-test-01",
            user_id=UID,
            employment_id=JOB,
            kind=AlertKind.UNDERPAYMENT,
            severity=AlertSeverity.WARNING,
            dedupe_key="alert-test-key",
            message_key="underpayment",
        )
        client.portal.call(store.upsert_alert, alert)
        notice = Notification(
            notification_id="notice-test-01",
            user_id=UID,
            source="alert",
            source_id=alert.alert_id,
            delivery_key="alert-delivery-key",
            message_key="underpayment",
            created_at=datetime.now(UTC),
        )
        client.portal.call(store.add_notification, notice)
        alerts = client.get(f"{PREFIX}/alerts", params={"status": "active"}, headers=auth()).json()["data"]
        assert alerts[0]["alert_id"] == alert.alert_id
        assert (
            client.get(f"{PREFIX}/notifications", headers=auth()).json()["data"][0]["notification_id"]
            == notice.notification_id
        )
        target = f"{PREFIX}/alerts/{alert.alert_id}"
        assert client.post(f"{target}/read", headers=auth()).json()["data"]["status"] == "read"
        assert client.post(f"{target}/dismiss", headers=auth()).json()["data"]["status"] == "dismissed"
        assert client.get(target, headers=auth()).json()["data"]["status"] == "dismissed"
        create = client.post(
            f"{PREFIX}/reminders", json={"kind": "daily_record", "local_time": "19:00"}, headers={**auth(), **KEY}
        )
        assert create.status_code == 201
        reminder = create.json()["data"]
        target = f"{PREFIX}/reminders/{reminder['reminder_id']}"
        assert client.patch(target, json={"enabled": False}, headers=auth()).json()["data"]["enabled"] is False
        assert client.get(f"{PREFIX}/reminders", headers=auth()).json()["data"][0]["enabled"] is False


def test_evidence_dedupe_and_account_bundle_and_delete(tmp_path, monkeypatch):
    fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        grant(client)
        grant(client, OTHER)

        def upload(uid):
            return client.post(
                f"{PREFIX}/evidence",
                files={"file": ("receipt.pdf", PDF, "application/pdf")},
                data={"kind": "salary_receipt"},
                headers={**auth(uid), **KEY},
            )

        first = upload(UID)
        assert first.status_code == 201
        meta = first.json()["data"]
        assert upload(UID).json()["data"] == meta
        assert upload(OTHER).status_code == 201
        report = client.post(
            f"{PREFIX}/reports/wages",
            json={
                "kind": "monthly_earnings",
                "start": TODAY,
                "end": TODAY,
                "language": "en",
            },
            headers={**auth(), **KEY},
        ).json()["data"]
        export = client.get(f"{PREFIX}/account/export", headers=auth()).json()["data"]["data"]
        assert export["evidence"] == [meta]
        assert export["reports"] == [report]
        archive = client.get(f"{PREFIX}/account/export", params={"format": "zip"}, headers=auth())
        assert archive.headers["content-type"] == "application/zip"
        with ZipFile(BytesIO(archive.content)) as bundle:
            assert bundle.read(f"evidence/{meta['evidence_id']}.pdf") == PDF
            assert bundle.read(f"reports/{report['report_id']}.pdf").startswith(b"%PDF")
        assert (
            client.request(
                "DELETE",
                f"{PREFIX}/account",
                headers=auth(),
                json={
                    "confirmation": "DELETE MY ACCOUNT",
                },
            ).status_code
            == 200
        )
        assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1
        download = f"{PREFIX}/evidence/{meta['evidence_id']}/download"
        assert client.get(download, headers=auth()).status_code == 404
        assert client.get(download, headers=auth(OTHER)).content == PDF


def test_diary_cursor_and_evidence_links(tmp_path, monkeypatch):
    fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        grant(client)
        evidence = client.post(
            f"{PREFIX}/evidence",
            files={"file": ("receipt.pdf", PDF, "application/pdf")},
            data={"kind": "salary_receipt"},
            headers={**auth(), **KEY},
        ).json()["data"]
        for date_value, key in ((TODAY, "payment-one"), (TODAY, "payment-two")):
            record = client.post(
                f"{PREFIX}/diary/records",
                json={
                    "kind": "payment",
                    "amount_pkr": "100.00",
                    "payment_date": date_value,
                    "evidence_ids": [evidence["evidence_id"]],
                },
                headers={**auth(), "Idempotency-Key": key},
            )
            assert record.status_code == 201

        path = f"{PREFIX}/diary/records"
        first = client.get(path, headers=auth(), params={"limit": 1})
        second = client.get(path, headers=auth(), params={"limit": 1, "cursor": first.headers["x-next-cursor"]})
        first_id = first.json()["data"][0]["record_id"]
        second_id = second.json()["data"][0]["record_id"]
        assert first_id != second_id
        assert "x-next-cursor" not in second.headers
        assert client.get(path, headers=auth(), params={"cursor": "bad"}).status_code == 422
        changed = client.patch(f"{path}/{first_id}", headers=auth(), json={"base_version": 1, "evidence_ids": []})
        assert changed.status_code == 200
        export = client.get(f"{PREFIX}/account/export", headers=auth()).json()["data"]["data"]
        assert export["evidence"][0]["linked_record_ids"] == [second_id]
