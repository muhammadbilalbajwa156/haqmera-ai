import asyncio
import os
from datetime import UTC, datetime, time, timedelta
from uuid import uuid4

import httpx
import pytest
from fastapi import Request
from google.cloud.firestore_v1 import AsyncClient
from pydantic import SecretStr

from haqmera.api.push import router, scheduler_router
from haqmera.config import Settings
from haqmera.core.interfaces import Principal
from haqmera.main import create_app
from haqmera.notifications.push.fcm import FCM, Delivery, Destination
from haqmera.notifications.push.service import Device, PushService, RegisterDevice
from haqmera.notifications.push.settings import PushSettings, push_settings
from haqmera.runtime.errors import Conflict, Unauthenticated
from haqmera.schemas.assistant import Preferences
from haqmera.schemas.diary import Notification
from haqmera.security.auth import get_principal
from haqmera.security.scheduler_auth import require_scheduler
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.firestore import FirestoreRepository
from haqmera.storage.local import LocalDevRepository

_A = "worker-a"
_B = "worker-b"
_TOKEN_A = uuid4().hex
_TOKEN_B = uuid4().hex
_PATH = "/api/v1/push/devices"
_INTERNAL = "/internal/jobs/push"
_NOW = datetime(2026, 12, 1, 7, tzinfo=UTC)


def device(identifier="device-a", token_value=_TOKEN_A, **kwargs):
    return RegisterDevice.model_validate({"device_id": identifier, "token": token_value, "opt_in": True, **kwargs})


async def notice(repo, uid=_A, *, at=_NOW, source="reminder", read=False):
    n = Notification(
        notification_id=uuid4().hex,
        user_id=uid,
        source=source,
        source_id="source-id",
        delivery_key=uuid4().hex,
        message_key=f"{source}.fixture",
        params={"amount": "50000", "name": "private test name"},
        created_at=at,
        read=read,
    )
    await DiaryRepository(repo).add_notification(n)
    return n


async def prefs(repo, uid, **data):
    await repo.put_doc(uid, "preferences", "current", Preferences(**data).model_dump(mode="json"))


class Provider:
    def __init__(self, outcome=Delivery.ACCEPTED):
        self.calls = []
        self.outcome = outcome

    async def send(self, *args):
        self.calls.append(args)
        return self.outcome


@pytest.fixture
def service():
    return PushService(
        LocalDevRepository(),
        PushSettings(enabled=True, project="demo-haqmera", validate_only=False),
        clock=lambda: _NOW,
    )


@pytest.mark.parametrize(
    ("start", "end", "hour", "quiet"),
    [
        (22, 7, 22, True),
        (22, 7, 1, True),
        (22, 7, 7, False),
        (22, 7, 21, False),
        (12, 13, 12, True),
        (12, 13, 13, False),
        (12, 13, 10, False),
        (12, 12, 12, False),
    ],
)
def test_quiet_hours_use_pakistan_wall_clock(start, end, hour, quiet):
    dev = Device(
        device_id="device-test",
        token=_TOKEN_A,
        quiet_start=time(start),
        quiet_end=time(end),
        generation="test",
        since=0,
    )
    instant = datetime(2026, 12, 1, hour, tzinfo=UTC) - timedelta(hours=5)
    assert dev.is_quiet(instant) is quiet


@pytest.mark.parametrize("quiet", ["22:00+02:00", "22:00:15", "25:00", "bad"])
def test_quiet_hours_validation(quiet):
    with pytest.raises(ValueError):
        device(quiet_start=quiet)


@pytest.mark.parametrize("token_value", ["x" * 19, "x" * 4097, "é" * 22, "x" * 22 + " ", "x" * 22 + "\n"])
def test_bad_registration_token_is_rejected(token_value):
    with pytest.raises(ValueError):
        device(token_value=token_value)


@pytest.mark.parametrize("source", ["alert", "reminder"])
async def test_push_delivers_existing_notice_once_with_privacy_preserving_payload(service, source):
    await service.register(_A, device())
    provider = Provider()
    n = await notice(service.repo, source=source)
    first, second = await service.run(provider.send), await service.run(provider.send)
    assert first.accepted == 1 and second.accepted == 0
    assert provider.calls[0][0] == Destination("token", SecretStr(_TOKEN_A))
    assert provider.calls[0][3] == n.notification_id
    assert "50000" not in str(provider.calls) and "private test name" not in str(provider.calls)


@pytest.mark.parametrize(("locale", "phrase"), [("en", "Open the app"), ("ur", "نئی اطلاع"), ("pa", "نویں اطلاع")])
async def test_localized_generic_payload(service, locale, phrase):
    await prefs(service.repo, _A, language=locale)
    await service.register(_A, device())
    await notice(service.repo)
    provider = Provider()
    await service.run(provider.send)
    assert phrase in provider.calls[0][2]


async def test_opt_in_is_required_and_opt_out_removes_the_device(service):
    provider = Provider()
    await service.register(_A, device(opt_in=False))
    await notice(service.repo)
    assert (await service.run(provider.send)).accepted == 0
    await service.register(_A, device())
    await service.register(_A, device(opt_in=False))
    assert (await service.run(provider.send)).accepted == 0


async def test_quiet_mode_defers_until_later_schedule(service):
    provider = Provider()
    await service.register(_A, device())
    await notice(service.repo)
    await prefs(service.repo, _A, quiet_mode=True)
    assert (await service.run(provider.send)).accepted == 0
    await prefs(service.repo, _A, quiet_mode=False)
    assert (await service.run(provider.send)).accepted == 1


async def test_quiet_hours_defer_without_marking_sent(service):
    now = _NOW
    service.clock = lambda: now
    await service.register(_A, device(quiet_start="10:00", quiet_end="13:00"))
    await notice(service.repo)
    provider = Provider()
    assert (await service.run(provider.send)).accepted == 0
    now += timedelta(hours=1)
    assert (await service.run(provider.send)).accepted == 1


async def test_registration_refresh_preserves_custom_quiet_hours(service):
    await service.register(_A, device(quiet_start="10:00", quiet_end="13:00"))
    await service.register(_A, device(token_value=_TOKEN_B))
    await notice(service.repo)
    provider = Provider()
    assert (await service.run(provider.send)).accepted == 0
    await service.register(_A, device(token_value=_TOKEN_B, quiet_start="00:00", quiet_end="00:00"))
    assert (await service.run(provider.send)).accepted == 1


async def test_registration_never_backfills_pre_opt_in_or_read_notices(service):
    provider = Provider()
    await notice(service.repo, at=_NOW - timedelta(seconds=1))
    await notice(service.repo, read=True)
    await service.register(_A, device())
    assert (await service.run(provider.send)).accepted == 0


async def test_user_cannot_remove_or_send_to_other_users_devices(service):
    await service.register(_A, device())
    await service.register(_B, device(token_value=_TOKEN_B))
    await service.remove(_B, "not-workers-device")
    await notice(service.repo, _A)
    provider = Provider()
    assert (await service.run(provider.send)).accepted == 1
    assert provider.calls[0][0] == Destination("token", SecretStr(_TOKEN_A))
    await service.remove(_B, "device-a")
    await notice(service.repo, _B)
    assert (await service.run(provider.send)).accepted == 0
    await notice(service.repo, _A)
    assert (await service.run(provider.send)).accepted == 1


async def test_installation_limit_and_duplicate_token(service):
    await service.register(_A, device())
    with pytest.raises(Conflict):
        await service.register(_A, device("device-b"))
    for index in range(4):
        await service.register(_A, device(f"device-n{index}", uuid4().hex))
    with pytest.raises(Conflict):
        await service.register(_A, device("device-extra", uuid4().hex))
    await service.register(_A, device("device-a", uuid4().hex))


async def test_recurring_failure_with_unknown_outcome_is_not_redispatched(service):
    await service.register(_A, device())
    await notice(service.repo)
    provider = Provider(Delivery.UNKNOWN)
    assert (await service.run(provider.send)).unknown == 1
    assert (await service.run(provider.send)).unknown == 0


async def test_unregistered_device_removed(service):
    await service.register(_A, device())
    await notice(service.repo)
    provider = Provider(Delivery.UNREGISTERED)
    assert (await service.run(provider.send)).unregistered == 1
    assert await service._device_ids(_A) == []


async def test_stale_unregistered_result_cannot_remove_rotated_token(service):
    await service.register(_A, device())
    await notice(service.repo)

    async def reject_old(*_args):
        await service.register(_A, device(token_value=_TOKEN_B))
        return Delivery.UNREGISTERED

    assert (await service.run(reject_old)).unregistered == 1
    await notice(service.repo)
    provider = Provider()
    assert (await service.run(provider.send)).accepted == 1
    assert provider.calls[0][0] == Destination("token", SecretStr(_TOKEN_B))


async def test_dry_run_does_not_spend_receipt_or_delete_device(service):
    service.settings.validate_only = True
    await service.register(_A, device())
    await notice(service.repo)
    provider = Provider(Delivery.UNREGISTERED)
    assert (await service.run(provider.send)).unregistered == 1
    assert (await service.run(provider.send)).unregistered == 1
    assert await service._device_ids(_A) == ["device-a"]


async def test_concurrent_schedulers_dispatch_once(service):
    await service.register(_A, device())
    await notice(service.repo)
    provider = Provider()
    await asyncio.gather(service.run(provider.send), service.run(provider.send))
    assert len(provider.calls) == 1


async def test_deleting_worker_revokes_push_capability(service):
    await service.register(_A, device())
    await notice(service.repo)
    await service.repo.start_account_deletion(_A)
    provider = Provider()
    assert (await service.run(provider.send)).accepted == 0


async def test_send_cap_rotates_through_pending_notices(service):
    service.settings.max_sends = 1
    await service.register(_A, device())
    await notice(service.repo)
    await notice(service.repo)
    provider = Provider()
    assert (await service.run(provider.send)).accepted == 1
    assert (await service.run(provider.send)).accepted == 1
    assert (await service.run(provider.send)).accepted == 0


@pytest.mark.parametrize(
    ("status", "details", "expected"),
    [
        (200, [], Delivery.ACCEPTED),
        (400, [], Delivery.REJECTED),
        (403, [], Delivery.REJECTED),
        (404, [], Delivery.REJECTED),
        (404, [{"errorCode": "UNREGISTERED"}], Delivery.REJECTED),
        (429, [], Delivery.REJECTED),
        (500, [], Delivery.UNKNOWN),
    ],
)
async def test_fcm_http_v1_payload_and_outcomes(monkeypatch, status, details, expected):
    async def send(request):
        import json

        assert request.url == "https://fcm.googleapis.com/v1/projects/demo-haqmera/messages:send"
        assert request.headers["authorization"] == f"Bearer {_TOKEN_B}"
        payload = json.loads(request.content)
        assert payload["validate_only"] is True
        assert payload["message"]["token"] == _TOKEN_A
        webpush = payload["message"]["webpush"]
        assert webpush["headers"]["TTL"] == "60"
        assert webpush["notification"]["body"] == "demo"
        return httpx.Response(status, json={"error": {"details": details}})

    monkeypatch.setattr(FCM, "_refresh", lambda self: _TOKEN_B)
    async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
        target = Destination("token", SecretStr(_TOKEN_A))
        assert await FCM("demo-haqmera", client).send(target, "title", "demo", "notice") == expected


async def test_fcm_explicit_unregistered_and_timeout(monkeypatch):
    async def send(request):
        if request.url.host == "fcm.googleapis.com":
            return httpx.Response(
                404,
                json={
                    "error": {
                        "details": [
                            {
                                "@type": "type.googleapis.com/google.firebase.fcm.v1.FcmError",
                                "errorCode": "UNREGISTERED",
                            }
                        ]
                    }
                },
            )
        raise AssertionError("Unexpected host")

    async def timeout(request):
        raise httpx.ReadTimeout("Transport read timed out", request=request)

    monkeypatch.setattr(FCM, "_refresh", lambda self: _TOKEN_B)
    for transport, result in ((send, Delivery.UNREGISTERED), (timeout, Delivery.UNKNOWN)):
        async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as client:
            target = Destination("token", SecretStr(_TOKEN_A))
            assert await FCM("demo-haqmera", client).send(target, "x", "y", "notice") == result


async def test_fcm_fid_registration_and_dispatch(service, monkeypatch):
    fid = "e" + uuid4().hex[:21]
    body = RegisterDevice.model_validate({"device_id": "device-fid", "fid": fid, "opt_in": True})
    assert body.token is None
    await service.register(_A, body)
    await notice(service.repo)

    async def send(request):
        import json

        data = json.loads(request.content)
        assert data["message"]["fid"] == fid
        assert "token" not in data["message"]
        return httpx.Response(200, json={"name": "accepted"})

    monkeypatch.setattr(FCM, "_refresh", lambda self: _TOKEN_B)
    async with httpx.AsyncClient(transport=httpx.MockTransport(send)) as client:
        assert (await service.run(FCM("demo-haqmera", client).send)).accepted == 1


@pytest.mark.parametrize("payload", [{}, {"token": _TOKEN_A, "fid": _TOKEN_B}])
def test_fcm_requires_exactly_one_target(payload):
    with pytest.raises(ValueError):
        RegisterDevice.model_validate({"device_id": "device-test", "opt_in": True, **payload})


@pytest.fixture
async def worker_http(service):
    settings = Settings(
        _env_file=None,
        environment="test",
        ai_provider="disabled",
        storage_backend="local-dev",
        auth_mode="dev",
        otel_exporter="none",
    )
    app = create_app(settings, repo=service.repo)
    app.include_router(router, prefix="/api/v1")
    app.include_router(scheduler_router)

    async def auth(request: Request):
        if request.headers.get("authorization") != "Bearer mock-worker":
            raise Unauthenticated()
        return Principal(_A, "dev")

    app.dependency_overrides[get_principal] = auth
    app.dependency_overrides[push_settings] = lambda: service.settings
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
        yield app, http


async def test_push_device_endpoints_auth_isolation_and_no_secrets(worker_http, service):
    _, http = worker_http
    payload = {"device_id": "device-a", "token": _TOKEN_A, "opt_in": True}
    assert (await http.post(_PATH, json=payload)).status_code == 401
    headers = {"Authorization": "Bearer mock-worker"}
    response = await http.post(_PATH, json={**payload, "user_id": _B}, headers=headers)
    assert response.status_code == 422 and _TOKEN_A not in response.text
    response = await http.post(_PATH, json=payload, headers=headers)
    assert response.status_code == 204 and not response.content
    assert await service._device_ids(_A) == ["device-a"]
    assert await service._device_ids(_B) == []
    response = await http.request("DELETE", _PATH, json={"device_id": "device-a"}, headers=headers)
    assert response.status_code == 204 and await service._device_ids(_A) == []


async def test_scheduler_must_use_its_own_auth_and_reports_only_counts(worker_http, monkeypatch):
    app, http = worker_http
    assert (await http.post(_INTERNAL)).status_code == 401

    async def authorize():
        return None

    class FakeFCM:
        def __init__(self, *args, **kwargs):
            self.send = Provider().send

    app.dependency_overrides[require_scheduler] = authorize
    monkeypatch.setattr("haqmera.api.push.FCM", FakeFCM)
    response = await http.post(_INTERNAL)
    assert response.status_code == 200
    assert set(response.json()["data"]) == {
        "scanned",
        "accepted",
        "rejected",
        "unknown",
        "unregistered",
        "validate_only",
    }


async def test_open_notice_rechecks_owned_account_and_speaking_preferences(worker_http, service):
    _, http = worker_http
    own = await notice(service.repo)
    other = await notice(service.repo, _B)
    headers = {"Authorization": "Bearer mock-worker"}
    path = f"/api/v1/push/notices/{own.notification_id}"
    assert (await http.get(path)).status_code == 401
    assert (await http.get(f"/api/v1/push/notices/{other.notification_id}", headers=headers)).status_code == 404
    await prefs(service.repo, _A, language="pa")
    data = (await http.get(path, headers=headers)).json()["data"]
    assert data["language"] == "pa" and data["speakable"]["first"]
    assert "50000" not in str(data) and "private test name" not in str(data)
    await prefs(service.repo, _A, quiet_mode=True)
    data = (await http.get(path, headers=headers)).json()["data"]
    assert data["body"] and data["speakable"] == {"first": "", "more": []}


async def test_firestore_push_dispatch_and_deduplication():
    if not os.getenv("FIRESTORE_EMULATOR_HOST", "").startswith("127.0.0.1:"):
        pytest.skip("Start a loopback Firestore emulator.")
    repo = FirestoreRepository(AsyncClient(project="demo-haqmera-push"))
    uid = f"worker-{uuid4().hex}"
    svc = PushService(
        repo, PushSettings(enabled=True, project="demo-haqmera-push", validate_only=False), clock=lambda: _NOW
    )
    await svc.register(uid, device())
    n = await notice(repo, uid=uid)
    provider = Provider()
    assert (await svc.run(provider.send)).accepted == 1
    assert (await svc.run(provider.send)).accepted == 0
    assert [call[3] for call in provider.calls] == [n.notification_id]
