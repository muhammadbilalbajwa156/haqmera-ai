"""Phase 1-3 audit regressions through the worker and scheduler APIs."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from haqmera.api import internal
from haqmera.runtime.errors import NotFound, Unavailable
from haqmera.schemas.diary import Alert, AlertKind, AlertSeverity
from haqmera.security.scheduler_auth import require_scheduler
from haqmera.storage.diary import DiaryRepository
from tests_p3.api.support import JOB, KEY, PREFIX, TODAY, UID, auth, fakes, grant, http_app
from tests_p3.api.test_phase3_api import PDF


def employment_consent(client):
    grant(client)
    assert (
        client.patch(
            f"{PREFIX}/profile/consents", headers=auth(), json={"consents": {"store_employment_details": True}}
        ).status_code
        == 200
    )


def create_job(client, **details):
    result = client.post(f"{PREFIX}/employment", headers=auth(), json=details)
    assert result.status_code == 201, result.text
    return result.json()["data"]["employment_id"]


def diary(client, key="attendance", **record):
    return client.post(f"{PREFIX}/diary/records", headers={**auth(), "Idempotency-Key": key}, json=record)


def total(client, job=None):
    params = {"start": TODAY, "end": TODAY}
    if job is not None:
        params["employment_id"] = job
    result = client.get(f"{PREFIX}/wages/analysis", headers=auth(), params=params)
    assert result.status_code == 200, result.text
    return Decimal(result.json()["data"]["totals"]["received_pkr"])


def test_09_job_switch_preserves_wage_assignment_and_pre_job_history(tmp_path):
    with http_app(tmp_path) as (client, repo):
        employment_consent(client)
        pre_job = diary(client, "pre-job", kind="payment", work_date=TODAY, amount_pkr="80")
        assert pre_job.status_code == 201
        assert total(client) == 80
        profile = client.portal.call(repo.get_profile, UID)
        client.portal.call(
            lambda: repo.upsert_profile(
                profile.model_copy(update={"onboarding_completed": True}), expected_version=profile.version
            )
        )
        greeting = client.post(f"{PREFIX}/assistant/greeting", headers=auth(), json={"event": "manual_replay"})
        month = next(fact for fact in greeting.json()["data"]["facts"] if fact["key"] == "month_total")
        assert Decimal(month["value"]) == 80
        first = create_job(client, occupation="Cook")
        assert total(client) == 80
        second = create_job(client, occupation="Driver")
        wage_route = f"{PREFIX}/wages"
        wage = {"work_date": TODAY, "amount_received_pkr": "300"}
        initial = client.post(wage_route, headers={**auth(), **KEY}, json=wage)
        assert initial.status_code == 200
        assert initial.json()["data"]["employment_id"] == first
        assert (
            client.patch(f"{PREFIX}/employment/{second}", headers=auth(), json={"is_primary": True}).status_code == 200
        )
        assert client.post(wage_route, headers={**auth(), **KEY}, json=wage).json()["data"] == initial.json()["data"]
        assert total(client, first) == 380
        assert total(client, second) == 0
        assert total(client, JOB) == 380
        assert total(client) == 0
        replay = diary(client, "pre-job", kind="payment", work_date=TODAY, amount_pkr="80")
        assert replay.status_code == 200 and replay.json()["data"] == pre_job.json()["data"]
        changed = diary(client, "pre-job", kind="payment", work_date=TODAY, amount_pkr="80", employment_id=second)
        assert changed.status_code == 409


def test_10_bootstrap_terms_and_archive_job_with_diary_history(tmp_path):
    with http_app(tmp_path) as (client, _):
        employment_consent(client)
        first = create_job(client, wage_period="daily", wage_amount_pkr="1200", start_date=TODAY)
        terms = client.get(f"{PREFIX}/employment/{first}/terms", headers=auth()).json()["data"]
        assert len(terms) == 1 and terms[0]["rate_pkr"] == "1200"
        second = create_job(client, occupation="Cook")
        assert diary(client, kind="payment", work_date=TODAY, amount_pkr="80", employment_id=second).status_code == 201
        assert client.delete(f"{PREFIX}/employment/{second}", headers=auth()).status_code == 200
        assert total(client, second) == 80
        assert second not in {
            job["employment_id"] for job in client.get(f"{PREFIX}/employment", headers=auth()).json()["data"]
        }


def test_11_declined_submission_can_be_reentered_and_approved_write_resumes(tmp_path, monkeypatch):
    original = DiaryRepository.create_record
    fail = True

    async def flaky(self, records):
        nonlocal fail
        if fail:
            fail = False
            raise Unavailable()
        return await original(self, records)

    monkeypatch.setattr(DiaryRepository, "create_record", flaky)
    with http_app(tmp_path) as (client, _):
        employment_consent(client)
        job = create_job(client)
        session = client.post(f"{PREFIX}/sessions", headers=auth()).json()["data"]["session_id"]

        def submit(operation_id):
            response = client.post(
                f"{PREFIX}/agent/message",
                headers=auth(),
                json={
                    "session_id": session,
                    "client_operation_id": operation_id,
                    "action": "ATTENDANCE_RECORD",
                    "action_payload": {"kind": "work_day", "work_date": TODAY, "employment_id": job},
                },
            )
            assert response.status_code == 200, response.text
            data = response.json()["data"]
            assert data["execution"]["model_calls"] == 0
            return data["pending_confirmation"]["confirmation_id"]

        def confirm(confirmation_id, key, approved=True):
            return client.post(
                f"{PREFIX}/agent/confirm",
                headers={**auth(), "Idempotency-Key": key},
                json={"session_id": session, "confirmation_id": confirmation_id, "approved": approved},
            )

        first = submit("operation-one")
        assert submit("operation-one") == first
        assert confirm(first, "decline", False).status_code == 200
        second = submit("operation-two")
        assert second != first
        failure = confirm(second, "approve")
        assert failure.json()["data"]["results"][0]["error_code"] == "STORAGE_UNAVAILABLE"
        success = confirm(second, "approve")
        assert success.json()["data"]["status"] == "success", success.text
        assert confirm(second, "different-key").status_code == 409
        rows = client.get(f"{PREFIX}/attendance", headers=auth()).json()["data"]
        assert len(rows) == 1


def upload(client):
    return client.post(
        f"{PREFIX}/evidence",
        headers={**auth(), **KEY},
        data={"kind": "salary_receipt"},
        files={"file": ("receipt.pdf", PDF, "application/pdf")},
    )


def test_15_receipt_not_forwarded_after_consent_withdrawal(tmp_path, monkeypatch):
    calls = fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        grant(client)
        item = upload(client).json()["data"]
        client.patch(f"{PREFIX}/profile/consents", headers=auth(), json={"consents": {"store_wage_records": False}})
        response = client.post(f"{PREFIX}/evidence/{item['evidence_id']}/extract", headers=auth())
        assert (response.status_code, calls["extraction"]) == (403, [])


@pytest.mark.parametrize("kind", ["evidence", "report"])
def test_16_artifact_retry_reuses_bytes_after_metadata_outage(kind, tmp_path, monkeypatch):
    fakes(monkeypatch)
    method = "register_evidence" if kind == "evidence" else "register_report"
    original = getattr(DiaryRepository, method)
    fail = True

    async def flaky(self, *args, **kwargs):
        nonlocal fail
        if fail:
            fail = False
            raise Unavailable()
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(DiaryRepository, method, flaky)
    with http_app(tmp_path) as (client, _):
        grant(client)

        def create():
            if kind == "evidence":
                return upload(client)
            return client.post(
                f"{PREFIX}/reports/wages",
                headers={**auth(), **KEY},
                json={"kind": "monthly_earnings", "start": TODAY, "end": TODAY, "language": "en"},
            )

        assert create().status_code == 503
        assert create().status_code == 201
        assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1


def test_24_response_headers_and_replay_are_in_openapi(tmp_path, monkeypatch):
    fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        grant(client)
        row = diary(client, kind="work_day", work_date=TODAY)
        client.patch(
            f"{PREFIX}/diary/records/{row.json()['data']['record_id']}",
            headers=auth(),
            json={"base_version": 1, "hours_worked": "7"},
        )
        diary(client, key="another", kind="work_day", work_date=TODAY)
        path = f"{PREFIX}/diary/records"
        stale = client.patch(
            f"{path}/{row.json()['data']['record_id']}",
            headers={**auth(), "If-Match": '"1"'},
            json={"hours_worked": "8"},
        )
        assert stale.status_code == 409 and stale.headers["etag"] == '"2"'
        page = client.get(path, headers=auth(), params={"limit": 1})
        assert page.headers["x-next-cursor"]
        assert upload(client).status_code == 201
        assert upload(client).status_code == 200
        paths = client.get("/openapi.json").json()["paths"]
        assert "ETag" in paths[f"{path}/{{record_id}}"]["patch"]["responses"]["409"]["headers"]
        assert "X-Next-Cursor" in paths[path]["get"]["responses"]["200"]["headers"]
        assert "200" in paths[f"{PREFIX}/evidence"]["post"]["responses"]


def test_suspected_02_due_job_monitored_without_reminders(tmp_path, monkeypatch):
    calls = fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        client.app.dependency_overrides[require_scheduler] = lambda: None
        employment_consent(client)
        job = create_job(client)
        assert diary(client, kind="work_day", work_date=TODAY).status_code == 201
        monkeypatch.setattr(internal, "utcnow", lambda: datetime.now(UTC) + timedelta(days=2))
        result = client.post("/internal/jobs/run-due")
        assert result.status_code == 200, result.text
        assert result.json()["data"]["reminders"]["due"] == 0
        assert (UID, "scheduled", {job}) in calls["monitoring"]


def test_suspected_01_preloaded_background_result_cannot_recreate_deleted_account(tmp_path):
    with http_app(tmp_path) as (client, repo):
        grant(client)
        store = DiaryRepository(repo)
        loaded = Alert(
            alert_id="audit-alert",
            user_id=UID,
            employment_id=JOB,
            kind=AlertKind.UNDERPAYMENT,
            severity=AlertSeverity.INFO,
            dedupe_key="audit-alert",
            message_key="underpayment",
        )
        result = client.request(
            "DELETE", f"{PREFIX}/account", headers=auth(), json={"confirmation": "DELETE MY ACCOUNT"}
        )
        assert result.status_code == 200
        with pytest.raises(NotFound):
            client.portal.call(store.upsert_alert, loaded)
        assert client.portal.call(store.get_alert, UID, loaded.alert_id) is None


def test_16_abandoned_receipt_is_collected_after_grace(tmp_path, monkeypatch):
    fakes(monkeypatch)

    async def unavailable(*args, **kwargs):
        raise Unavailable()

    monkeypatch.setattr(DiaryRepository, "register_evidence", unavailable)
    with http_app(tmp_path) as (client, _):
        client.app.dependency_overrides[require_scheduler] = lambda: None
        grant(client)
        assert upload(client).status_code == 503
        assert len([path for path in tmp_path.rglob("*") if path.is_file()]) == 1
        monkeypatch.setattr(internal, "utcnow", lambda: datetime.now(UTC) + timedelta(hours=2))
        assert client.post("/internal/jobs/run-due").status_code == 200
        assert not [path for path in tmp_path.rglob("*") if path.is_file()]


def test_suspected_01_upload_completing_after_another_instance_purges_is_removed(tmp_path, monkeypatch):
    from haqmera.storage.objects import user_prefix

    with http_app(tmp_path) as (client, repo):
        grant(client)
        objects = client.app.state.services.objects
        original = objects.put

        async def finish_after_external_purge(path, data, content_type):
            await repo.start_account_deletion(UID)
            await objects.delete_prefix(user_prefix("evidence", UID))
            await repo.delete_user(UID)
            await original(path, data, content_type)

        monkeypatch.setattr(objects, "put", finish_after_external_purge)
        assert upload(client).status_code == 404
        assert not [path for path in tmp_path.rglob("*") if path.is_file()]


def test_09_legacy_wage_review_is_explicit_and_assignment_is_permanent(tmp_path):
    from haqmera.schemas.domain import WageEntry
    from haqmera.storage.records import key_digest

    with http_app(tmp_path) as (client, repo):
        employment_consent(client)
        first = create_job(client, occupation="Cook")
        second = create_job(client, occupation="Driver")
        key = "pre-binding-wage"
        entry = WageEntry(
            entry_id=key_digest(key),
            user_id=UID,
            idempotency_key=key,
            source_request_id="legacy-request",
            work_date=TODAY,
            amount_received_pkr=Decimal(50),
        )
        client.portal.call(repo.create_wage_entry, entry)
        assert total(client, first) == total(client, second) == 0
        path = f"{PREFIX}/wages/employment-review"
        rows = client.get(path, headers=auth()).json()["data"]["entries"]
        assert [row["entry_id"] for row in rows] == [entry.entry_id]
        review = {"assignments": [{"entry_id": entry.entry_id, "employment_id": first}]}
        assert client.post(path, headers=auth(), json=review).status_code == 200
        assert client.post(path, headers=auth(), json=review).status_code == 200
        assert (
            client.post(
                path, headers=auth(), json={"assignments": [{"entry_id": entry.entry_id, "employment_id": second}]}
            ).status_code
            == 409
        )
        assert total(client, first) == 50
        assert client.get(path, headers=auth()).json()["data"]["entries"] == []


def test_11_wage_operation_dedupes_transport_retries_but_keeps_equal_intended_payments(tmp_path, monkeypatch):
    fakes(monkeypatch)
    with http_app(tmp_path) as (client, _):
        grant(client)
        session = client.post(f"{PREFIX}/sessions", headers=auth()).json()["data"]["session_id"]
        for operation in ("wage-click-01", "wage-click-02"):
            message = {
                "session_id": session,
                "client_operation_id": operation,
                "action": "DAILY_WAGE_RECORD",
                "action_payload": {"work_date": TODAY, "amount_received_pkr": "300"},
            }
            first = client.post(f"{PREFIX}/agent/message", headers=auth(), json=message).json()["data"]
            pending = first["pending_confirmation"]
            assert first["execution"]["model_calls"] == 0
            retry = client.post(f"{PREFIX}/agent/message", headers=auth(), json=message).json()["data"]
            assert retry["pending_confirmation"] == pending
            approved = client.post(
                f"{PREFIX}/agent/confirm",
                headers={**auth(), "Idempotency-Key": operation},
                json={"session_id": session, "confirmation_id": pending["confirmation_id"], "approved": True},
            )
            assert approved.json()["data"]["status"] == "success"
            reposted = client.post(f"{PREFIX}/agent/message", headers=auth(), json=message).json()["data"]
            assert reposted["pending_confirmation"]["confirmation_id"] == pending["confirmation_id"]
        assert len(client.get(f"{PREFIX}/wages", headers=auth()).json()["data"]) == 2


def test_16_metadata_commit_with_lost_reply_preserves_file_in_collection(tmp_path, monkeypatch):
    fakes(monkeypatch)
    original = DiaryRepository.register_evidence

    async def lose_first_reply(self, *args, **kwargs):
        await original(self, *args, **kwargs)
        monkeypatch.setattr(DiaryRepository, "register_evidence", original)
        raise Unavailable()

    monkeypatch.setattr(DiaryRepository, "register_evidence", lose_first_reply)
    with http_app(tmp_path) as (client, _):
        client.app.dependency_overrides[require_scheduler] = lambda: None
        grant(client)
        assert upload(client).status_code == 503
        monkeypatch.setattr(internal, "utcnow", lambda: datetime.now(UTC) + timedelta(hours=2))
        assert client.post("/internal/jobs/run-due").status_code == 200
        replay = upload(client)
        assert replay.status_code == 200
        path = f"{PREFIX}/evidence/{replay.json()['data']['evidence_id']}/download"
        assert client.get(path, headers=auth()).content == PDF


def test_suspected_02_migrates_an_existing_job_and_retries_failed_monitoring(tmp_path, monkeypatch):
    from haqmera.schemas.assistant import EmploymentProfile

    calls = fakes(monkeypatch)
    with http_app(tmp_path) as (client, repo):
        client.app.dependency_overrides[require_scheduler] = lambda: None
        employment_consent(client)
        job = EmploymentProfile(employment_id="old-job-01", user_id=UID)
        client.portal.call(repo.put_doc, UID, "employment", job.employment_id, job.model_dump(mode="json"))
        clock = datetime.now(UTC) + timedelta(days=2)
        monkeypatch.setattr(internal, "utcnow", lambda: clock)
        original = internal.integration

        def integration(module, name):
            if name != "run_monitoring":
                return original(module, name)

            async def fail(*args, **kwargs):
                raise Unavailable()

            return fail

        monkeypatch.setattr(internal, "integration", integration)
        first = client.post("/internal/jobs/run-due").json()["data"]
        assert first["monitoring_failed"] == 1
        monkeypatch.setattr(internal, "integration", original)
        clock += timedelta(minutes=6)
        assert client.post("/internal/jobs/run-due").json()["data"]["monitored_users"] == 1
        assert calls["monitoring"] == [(UID, "scheduled", {job.employment_id})]
        assert client.post("/internal/jobs/run-due").json()["data"]["monitored_users"] == 0
