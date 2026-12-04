"""HTTP contract, durable first-run state, and administrator security."""

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from google.cloud.firestore_v1 import AsyncClient

from haqmera.api.settings import RuntimeSettings
from haqmera.legal.library.config import library_settings
from haqmera.main import create_app
from haqmera.notifications.push.settings import push_settings
from haqmera.observability.executions import ExecutionRecord
from haqmera.places.service import get_places_service
from haqmera.setup import auth as admin_auth
from haqmera.setup.flags import runtime_flag
from haqmera.setup.store import LocalSetupStore
from haqmera.storage.firestore import FirestoreRepository
from haqmera.voice_live.config import VoiceLiveSettings

SETUP = "/api/v1/setup"
ADMIN = "/api/v1/admin"
PASSWORD = "fixture-accent-é-long"  # noqa: S105
NEXT_PASSWORD = "fixture-new-password"  # noqa: S105


def app_for(**overrides):
    settings = {
        "environment": "test",
        "ai_provider": "disabled",
        "google_cloud_project": None,
        "firebase_project_id": None,
        "evidence_bucket": None,
        "auth_mode": "dev",
        "storage_backend": "local-dev",
        "otel_exporter": "none",
    }
    return create_app(RuntimeSettings(**(settings | overrides)))


@asynccontextmanager
async def running(app, *, ip: str = "203.0.113.1") -> AsyncIterator[httpx.AsyncClient]:
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app, client=(ip, 8000)), base_url="http://test") as client,
    ):
        yield client


def setup_header(app) -> dict:
    return {"X-HaqMera-Setup-Code": app.state.installation.code}


async def complete(client, app, password=PASSWORD):
    return await client.post(f"{SETUP}/complete", json={"admin_password": password}, headers=setup_header(app))


async def login(client, password=PASSWORD) -> dict:
    response = await client.post(f"{ADMIN}/login", json={"password": password})
    assert response.status_code == 200
    assert response.json()["data"]["expires_in"] == 900
    return {"X-HaqMera-Admin": response.json()["data"]["token"]}


async def test_setup_code_is_printed_once_and_required_for_writes(capfd):
    app = app_for()
    async with running(app) as client:
        code = app.state.installation.code
        assert re.fullmatch("[A-Z2-9]{4}-[A-Z2-9]{4}", code)
        await app.state.installation.start()
        assert capfd.readouterr().out == f"HaqMera setup code: {code}\n"
        assert (await client.get(f"{SETUP}/status")).json()["data"] == {"configured": False}
        for path in ("checks", "complete"):
            for headers in ({}, {"X-HaqMera-Setup-Code": "AAAA-AAAA"}):
                denied = await client.post(f"{SETUP}/{path}", headers=headers)
                assert denied.status_code == 403
                assert code not in denied.text
        payload = {"gemini_api_key": "fixture-provider-key"}
        invalid = await client.post(f"{SETUP}/checks", headers=setup_header(app), json=payload)
        assert invalid.status_code == 422
        assert payload["gemini_api_key"] not in invalid.text
        checked = await client.post(f"{SETUP}/checks?service=gemini", headers=setup_header(app))
        assert checked.status_code == 200
        assert [row["status"] for row in checked.json()["data"]] == ["disabled"]
        assert capfd.readouterr().out == ""


async def test_required_checks_are_rerun_and_can_block_completion(monkeypatch):
    app = app_for(auth_mode="firebase", firebase_project_id="demo-firebase")
    succeeded = True
    calls = 0

    async def firebase_probe():
        nonlocal calls
        calls += 1
        if not succeeded:
            raise ValueError("provider credential must stay private")

    monkeypatch.setattr(app.state.installation.connectivity, "_firebase", firebase_probe)
    async with running(app) as client:
        checked = await client.post(f"{SETUP}/checks", headers=setup_header(app))
        row = next(row for row in checked.json()["data"] if row["id"] == "firebase_auth")
        assert row["status"] == "ok" and row["required"]
        assert row["fix_url"].endswith("/demo-firebase/authentication/users")
        succeeded = False
        assert (await complete(client, app)).status_code == 409
        assert (await client.get(f"{SETUP}/status")).json()["data"] == {"configured": False}
        succeeded = True
        assert (await complete(client, app)).status_code == 200
        assert calls == 3


async def test_password_policy_hashing_and_closure_survive_restart(tmp_path, capfd):
    path = tmp_path / "setup.json"
    app = app_for()
    app.state.installation.store = LocalSetupStore(path)
    async with running(app) as client:
        code = setup_header(app)
        assert (await complete(client, app, "12345678901")).status_code == 422
        assert not path.exists()
        assert (await complete(client, app)).json()["data"] == {"configured": True}
        stored = json.loads(path.read_text(encoding="utf-8"))
        assert stored["admin_password_hash"].startswith("scrypt-v1$")
        assert PASSWORD not in str(stored)
        assert stored["admin_session_secret"]
        assert path.stat().st_mode & 0o777 == 0o600
        auth = await login(client)
        capfd.readouterr()
    restarted = app_for()
    restarted.state.installation.store = LocalSetupStore(path)
    async with running(restarted) as client:
        assert capfd.readouterr().out == ""
        assert (await client.get(f"{SETUP}/status")).json()["data"] == {"configured": True}
        for path in ("checks", "complete"):
            assert (await client.post(f"{SETUP}/{path}", headers=code, content=b"{invalid")).status_code == 410
            assert (await client.post(f"{SETUP}/{path}")).status_code == 410
        assert (await client.get(f"{ADMIN}/features", headers=auth)).status_code == 200


async def test_parallel_setup_can_complete_only_once():
    app = app_for()
    async with running(app) as client:
        headers = setup_header(app)
        results = await asyncio.gather(
            client.post(f"{SETUP}/complete", json={"admin_password": PASSWORD}, headers=headers),
            client.post(f"{SETUP}/complete", json={"admin_password": NEXT_PASSWORD}, headers=headers),
        )
        assert sorted(result.status_code for result in results) == [200, 410]
        selected = PASSWORD if results[0].status_code == 200 else NEXT_PASSWORD
        await login(client, selected)


async def test_login_rolling_limit_uses_peer_ip_and_resets(monkeypatch):
    app = app_for()
    now = 19_999.0
    monkeypatch.setattr(admin_auth, "time", SimpleNamespace(time=lambda: now))
    async with running(app) as client:
        assert (await complete(client, app)).status_code == 200
        for index in range(5):
            failure = await client.post(
                f"{ADMIN}/login", json={"password": "wrong"}, headers={"X-Forwarded-For": f"198.51.100.{index}"}
            )
            assert failure.status_code == 401
        now += 2
        limited = await client.post(f"{ADMIN}/login", json={"password": PASSWORD})
        assert limited.status_code == 429
        assert limited.headers["Retry-After"] == "58"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("203.0.113.2", 8000)), base_url="http://test"
        ) as other:
            await login(other)
        now += 58
        await login(client)


async def test_admin_sessions_expire_and_password_change_revokes_them(monkeypatch):
    app = app_for()
    now = 931.0
    monkeypatch.setattr(admin_auth, "time", SimpleNamespace(time=lambda: now))
    async with running(app) as client:
        assert (await complete(client, app)).status_code == 200
        for path in ("health", "features", "usage", "production-checklist"):
            assert (await client.get(f"{ADMIN}/{path}")).status_code == 401
        assert (await client.patch(f"{ADMIN}/features", json={"push": True})).status_code == 401
        payload = {"current_password": PASSWORD, "new_password": NEXT_PASSWORD}
        assert (await client.post(f"{ADMIN}/password", json=payload)).status_code == 401

        token = await login(client)
        signed = token["X-HaqMera-Admin"]
        tampered = "A" if signed[-1] != "A" else "B"
        assert (
            await client.get(f"{ADMIN}/usage", headers={"X-HaqMera-Admin": signed[:-1] + tampered})
        ).status_code == 401
        now += 899
        assert (await client.get(f"{ADMIN}/usage", headers=token)).status_code == 200
        now += 1
        assert (await client.get(f"{ADMIN}/usage", headers=token)).status_code == 401
        token = await login(client)
        store = app.state.installation.store
        before = await store.read()
        assert (
            await client.post(f"{ADMIN}/password", json={**payload, "current_password": "incorrect"}, headers=token)
        ).status_code == 401
        assert (
            await client.post(f"{ADMIN}/password", json={**payload, "new_password": "short"}, headers=token)
        ).status_code == 422
        # Even the same password produces a fresh salt and revokes existing sessions.
        assert (
            await client.post(f"{ADMIN}/password", json={**payload, "new_password": PASSWORD}, headers=token)
        ).status_code == 200
        after = await store.read()
        assert before.admin_password_hash != after.admin_password_hash
        assert (await client.get(f"{ADMIN}/usage", headers=token)).status_code == 401
        token = await login(client)
        assert (await client.post(f"{ADMIN}/password", json=payload, headers=token)).status_code == 200
        await login(client, NEXT_PASSWORD)


async def test_admin_flags_override_env_in_normal_runtime(monkeypatch):
    for env in (
        "VOICE_LIVE_ENABLED",
        "LEGAL_LIBRARY_ENABLED",
        "PUSH_ENABLED",
        "PLACES_ROUTES_ENABLED",
        "VOICE_LIVE_REFERENCE_CLIENT",
    ):
        monkeypatch.setenv(env, "true")
    monkeypatch.setenv("PUSH_PROJECT", "demo-notifications")
    monkeypatch.setenv("PLACES_PROJECT", "demo-routes")
    monkeypatch.setenv("LEGAL_LIBRARY_PROJECT", "demo-library")
    monkeypatch.setenv("LEGAL_LIBRARY_PROJECT_NUMBER", "123456")
    monkeypatch.setenv("LEGAL_LIBRARY_BUCKET", "demo-library-sources")
    monkeypatch.setenv("LEGAL_LIBRARY_STORE", "approved-store")
    monkeypatch.setenv("LEGAL_LIBRARY_ENGINE", "approved-search")
    from haqmera.legal.library.config import _library_settings
    from haqmera.notifications.push.settings import _push_settings
    from haqmera.places.service import _places_service

    caches = (_library_settings, _push_settings, _places_service)
    for cache in caches:
        cache.cache_clear()
    app = app_for()

    @app.get("/api/v1/test-runtime")
    async def flag_route():
        return {
            "live_voice": runtime_flag("live_voice", VoiceLiveSettings().enabled),
            "legal_library": library_settings().enabled,
            "maps_routes": get_places_service().settings.routes_enabled,
            "push": push_settings().enabled,
        }

    try:
        async with running(app) as client:
            assert (await client.get("/api/v1/voice/reference/")).status_code == 200
            assert all((await client.get("/api/v1/test-runtime")).json().values())
            assert (await complete(client, app)).status_code == 200
            headers = await login(client)
            before = (await client.get(f"{ADMIN}/features", headers=headers)).json()["data"]
            assert len(before) == 5 and all(before.values())
            assert (await client.patch(f"{ADMIN}/features", json={"push": "false"}, headers=headers)).status_code == 422
            assert (
                await client.patch(f"{ADMIN}/features", json={"anything": False}, headers=headers)
            ).status_code == 422
            updated = {key: False for key in before}
            response = await client.patch(f"{ADMIN}/features", json=updated, headers=headers)
            assert response.json()["data"] == updated
            assert not any((await client.get("/api/v1/test-runtime")).json().values())
            assert (await client.get("/api/v1/voice/reference/")).status_code == 404
            assert runtime_flag("live_voice", True)
    finally:
        for cache in caches:
            cache.cache_clear()


async def test_missing_legal_search_resources_preserve_bundled_library(monkeypatch):
    from haqmera.legal.library.config import _library_settings

    for field in ("PROJECT", "PROJECT_NUMBER", "BUCKET", "STORE", "ENGINE"):
        monkeypatch.delenv(f"LEGAL_LIBRARY_{field}", raising=False)
    monkeypatch.setenv("LEGAL_LIBRARY_ENABLED", "true")
    _library_settings.cache_clear()
    app = app_for()

    @app.get("/api/v1/test-library")
    async def flag_route():
        return {"enabled": library_settings().enabled}

    try:
        async with running(app) as client:
            assert (await client.get("/api/v1/test-library")).json() == {"enabled": False}
            assert (await complete(client, app)).status_code == 200
            headers = await login(client)
            for enabled in (False, True):
                assert (
                    await client.patch(f"{ADMIN}/features", json={"legal_library": enabled}, headers=headers)
                ).status_code == 200
                assert (await client.get("/api/v1/test-library")).json() == {"enabled": False}
    finally:
        _library_settings.cache_clear()


async def test_admin_usage_and_checklist_are_installation_only(monkeypatch, caplog, capfd):
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "fixture-env-signing-material-with-32-bytes")
    app = app_for(ai_provider="gemini_api", gemini_api_key="fixture-private-gemini-key")
    install = app.state.installation
    provider_secret = "fixture-private-sdk-exception"  # noqa: S105
    broken = True

    async def gemini_probe():
        if broken:
            raise RuntimeError(provider_secret)

    monkeypatch.setattr(install.connectivity, "_gemini", gemini_probe)
    caplog.set_level(logging.INFO)
    async with running(app) as client:
        code = install.code
        output = capfd.readouterr()
        assert output.out.count(code) == 1
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(logging.getLogger("haqmera"), "propagate", True)
            checked = await client.post(f"{SETUP}/checks", headers=setup_header(app))
            gemini = next(row for row in checked.json()["data"] if row["id"] == "gemini")
            assert gemini["status"] == "error"
            broken = False
            assert (await complete(client, app)).status_code == 200
            headers = await login(client)
            health = await client.get(f"{ADMIN}/health", headers=headers)
            assert health.status_code == 200
            assert [row["status"] for row in health.json()["data"] if row["id"] == "gemini"] == ["ok"]
            check = (await client.get(f"{ADMIN}/production-checklist", headers=headers)).json()["data"]
            assert {item["id"]: item["status"] for item in check} == {
                "environment": "action",
                "firebase_auth": "action",
                "revocation_checks": "action",
                "cors_origins": "ok",
                "dev_endpoints": "ok",
                "budget_alerts": "manual",
                "legal_sources": "ok",
                "required_checks": "ok",
            }
        state = await install.store.read()
        assert state.admin_session_secret is None
        observatory = app.state.services.observatory
        observatory.record(
            ExecutionRecord(
                request_id="private-request-id",
                trace_id="private-trace-id",
                duration_ms=1,
                agents=["worker-specific-value"],
                intents=["GENERAL_HELP"],
                status="failed",
                model_calls=1,
                tool_calls=0,
                tools_used=[],
                tokens={},
                models_used=[],
                tool_statuses={},
                est_cost_usd=None,
                errors=["MODEL_UNAVAILABLE"],
            )
        )
        usage = (await client.get(f"{ADMIN}/usage", headers=headers)).json()["data"]
        assert usage == {
            "request_count": 1,
            "model_calls": 1,
            "estimated_cost_usd": None,
            "errors": {"MODEL_UNAVAILABLE": 1},
        }
        captured = capfd.readouterr().out + capfd.readouterr().err + caplog.text
        for secret in (
            code,
            PASSWORD,
            provider_secret,
            headers["X-HaqMera-Admin"],
            install.environment_secret.get_secret_value(),
            state.admin_password_hash.get_secret_value(),
            "fixture-private-gemini-key",
        ):
            assert secret not in captured + checked.text + health.text + json.dumps(check)
        assert {"setup_completed", "admin_login_succeeded", "admin_health_checked"} <= {
            row.msg for row in caplog.records
        }


async def test_firestore_store_and_probe_use_real_emulator():
    import os

    if not os.getenv("FIRESTORE_EMULATOR_HOST", "").startswith(("127.0.0.1:", "localhost:")):
        pytest.skip("Requires a local Firestore emulator.")
    project = f"demo-setup-{uuid4().hex[:12]}"
    firestore = AsyncClient(project=project)
    settings = RuntimeSettings(
        environment="test",
        storage_backend="firestore",
        ai_provider="disabled",
        auth_mode="dev",
        google_cloud_project=project,
        otel_exporter="none",
    )
    app = create_app(settings, repo=FirestoreRepository(firestore))
    try:
        async with running(app) as client:
            probe = await client.post(f"{SETUP}/checks?service=firestore", headers=setup_header(app))
            assert probe.json()["data"][0]["status"] == "ok"
            assert (await complete(client, app)).status_code == 200
            assert (await client.get(f"{SETUP}/status")).json()["data"] == {"configured": True}
            headers = await login(client)
            response = await client.patch(f"{ADMIN}/features", headers=headers, json={"maps_routes": False})
            assert response.status_code == 200
            docs = [item async for item in firestore.collection("haqmera_installation").stream()]
            assert [item.id for item in docs] == ["setup"]
            assert docs[0].get("feature_flags") == {"maps_routes": False}
    finally:
        await firestore._firestore_api.transport.close()
