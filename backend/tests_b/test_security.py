"""Authentication, abuse controls and PII protections."""

import asyncio
import logging
from functools import partial

import httpx
import pytest
from firebase_admin import auth
from pydantic import ValidationError

from haqmera.api.settings import RuntimeSettings
from haqmera.config import Environment, StorageBackend
from haqmera.core.interfaces import Principal
from haqmera.main import create_app
from haqmera.observability.logging import JsonFormatter, PIIRedactionFilter, redact
from haqmera.runtime.errors import AuthUnavailable, Unavailable
from haqmera.security.dev_tokens import mint_token
from haqmera.storage.factory import build_repository

from .conftest import SIGNING_KEY, CoreStub, assert_error, bearer, new_session


async def test_prelaunch_logout_reports_firebase_failure_as_error(settings, core, monkeypatch):
    app = create_app(settings.model_copy(update={"auth_mode": "firebase"}), orchestrator=core, repo=core.repo)
    verifier = app.state.services.firebase

    async def verify(_):
        return Principal("verified-worker", "firebase")

    async def revoke(_):
        raise AuthUnavailable()

    monkeypatch.setattr(verifier, "verify", verify)
    monkeypatch.setattr(verifier, "revoke_sessions", revoke)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.post("/api/v1/account/logout-all", headers=bearer())
    assert_error(response, 503, "INTERNAL_ERROR")


async def test_prelaunch_shared_rate_limit_fails_closed_for_all_worker_routes(settings, core):
    app = create_app(settings, orchestrator=core, repo=core.repo)

    class FailedLimiter:
        async def check(self, uid, *, fail_closed=False):
            assert uid == "worker-a"
            if fail_closed:
                raise Unavailable()

    app.state.services.shared_limiter = FailedLimiter()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.get("/api/v1/preferences", headers=bearer())
    assert_error(response, 503, "STORAGE_UNAVAILABLE")


async def test_prelaunch_observatory_opt_in_still_requires_developer_claim(settings, core, monkeypatch):
    settings = settings.model_copy(
        update={"auth_mode": "firebase", "enable_dev_endpoints": False, "enable_agent_observatory": True}
    )
    app = create_app(settings, orchestrator=core, repo=core.repo)

    async def verify(token):
        roles = frozenset({"developer"}) if token == "synthetic-reviewer" else frozenset()  # noqa: S105
        return Principal("verified-worker", "firebase", roles)

    monkeypatch.setattr(app.state.services.firebase, "verify", verify)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            draft = await new_session(client, bearer())
            await client.post(
                "/api/v1/agent/message", headers=bearer(), json={"session_id": draft, "action": "GENERAL_HELP"}
            )
            route = "/api/v1/dev/observability/summary"
            assert_error(await client.get(route, headers=bearer()), 403, "FORBIDDEN")
            headers = {"Authorization": "Bearer synthetic-reviewer"}
            result = await client.get(route, headers=headers)
            assert result.status_code == 200
            root = next(row for row in result.json()["data"] if row["agent"] == "HaqMeraCore")
            assert root["count"] == 1 and sum(root["statuses"].values()) == 1 and root["tool_calls"] >= 0


async def test_unsigned_forged_bad_and_expired_tokens(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import haqmera.security.dev_tokens as tokens

    monkeypatch.setattr(tokens.time, "time", lambda: 10)
    expired = mint_token("worker-a", SIGNING_KEY, ttl_seconds=1)
    monkeypatch.setattr(tokens.time, "time", lambda: 11)
    good = mint_token("worker-a", SIGNING_KEY)
    audience, payload, signature = good.split(".")
    first = "A" if signature.startswith("Z") else "Z"
    tampered = f"{audience}.{payload}.{first}{signature[1:]}"
    wrong_key = mint_token("worker-a", "wrong-fixture-value")
    bad_headers = [
        {},
        {"X-User-Id": "worker-a"},
        {"Authorization": "Basic anything"},
        {"Authorization": "Bearer malformed"},
        {"Authorization": f"Bearer {expired}"},
        {"Authorization": f"Bearer {tampered}"},
        {"Authorization": f"Bearer {wrong_key}"},
    ]
    for headers in bad_headers:
        response = await client.post("/api/v1/sessions", headers=headers)
        assert_error(response, 401, "UNAUTHENTICATED")
        assert response.headers["WWW-Authenticate"] == "Bearer"
    spoof = await client.patch(
        "/api/v1/profile",
        headers={**bearer(), "X-User-Id": "worker-b"},
        json={"preferred_language": "en"},
    )
    assert spoof.json()["data"]["user_id"] == "worker-a"


async def test_firebase_only_accepts_verified_uid_and_claim(
    settings: RuntimeSettings,
    core: CoreStub,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = settings.model_copy(
        update={"auth_mode": "firebase", "firebase_project_id": "demo-haqmera", "firebase_check_revoked": True}
    )
    calls = []

    def verify(token: str, *, app, check_revoked: bool) -> dict:
        calls.append(check_revoked)
        assert app.project_id == "demo-haqmera"
        if token == "revoked-fixture":  # noqa: S105 (synthetic verifier input)
            raise auth.RevokedIdTokenError("unsafe detail")
        is_developer = token == "verified-developer"  # noqa: S105 (synthetic verifier input)
        return {"uid": "verified-firebase-user", "sub": "different-subject", "developer": is_developer}

    monkeypatch.delenv("FIREBASE_AUTH_EMULATOR_HOST", raising=False)
    monkeypatch.setattr(auth, "verify_id_token", verify)
    app = create_app(settings, orchestrator=core, repo=core.repo)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.patch(
                "/api/v1/profile",
                headers={"Authorization": "Bearer test-worker", "X-User-Id": "fake"},
                json={"preferred_language": "en"},
            )
            assert response.json()["data"]["user_id"] == "verified-firebase-user"
            for token, code in [("verified-developer", 200), ("test-worker", 403), ("revoked-fixture", 401)]:
                result = await client.get("/api/v1/dev/traces/recent", headers={"Authorization": f"Bearer {token}"})
                assert result.status_code == code
                assert "unsafe detail" not in result.text
            assert calls == [True, True, True, True]


async def test_rate_limit_and_disabled_developer_endpoints(settings: RuntimeSettings, core: CoreStub) -> None:
    settings = settings.model_copy(update={"rate_limit_per_minute": 2, "enable_dev_endpoints": False})
    app = create_app(settings, orchestrator=core, repo=core.repo)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        await new_session(client, bearer())
        await new_session(client, bearer())
        denied = await client.get("/api/v1/agent/capabilities", headers=bearer())
        assert_error(denied, 429, "RATE_LIMITED")
        assert denied.json()["error"]["retryable"] is True
        assert 1 <= int(denied.headers["Retry-After"]) <= 30
        await new_session(client, bearer("worker-b"))
        assert_error(
            await client.get("/api/v1/dev/traces/recent", headers=bearer("worker-b", developer=True)), 403, "FORBIDDEN"
        )


async def test_http_deadline_cancels_in_flight_agent(settings: RuntimeSettings, core: CoreStub, monkeypatch) -> None:
    settings = settings.model_copy(update={"request_timeout_seconds": 0.15})
    cancelled = asyncio.Event()
    monkeypatch.setattr(core, "handle_message", partial(_slow_call, cancelled))
    app = create_app(settings, orchestrator=core, repo=core.repo)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        session = await new_session(client, bearer())
        response = await client.post(
            "/api/v1/agent/message", headers=bearer(), json={"session_id": session, "text": "hi"}
        )
        assert_error(response, 504, "TIMEOUT")
        assert cancelled.is_set()
        cancelled.clear()
        stream = await client.post(
            "/api/v1/agent/message/stream", headers=bearer(), json={"session_id": session, "text": "hi"}
        )
        assert stream.status_code == 200
        assert "event: received" in stream.text and '"code":"TIMEOUT"' in stream.text and cancelled.is_set()


async def _slow_call(cancelled: asyncio.Event, *_args) -> None:
    try:
        await asyncio.Future()
    finally:
        cancelled.set()


@pytest.mark.parametrize(
    "overrides",
    [
        {"storage_backend": "local-dev", "auth_mode": "firebase"},
        {"storage_backend": "firestore", "auth_mode": "dev"},
        {"storage_backend": "firestore", "auth_mode": "firebase", "enable_dev_endpoints": True},
    ],
)
def test_production_settings_refuse_unsafe_modes(overrides) -> None:
    with pytest.raises(ValidationError):
        RuntimeSettings(_env_file=None, environment="production", ai_provider="disabled", **overrides)


def test_factory_refuses_local_in_production() -> None:
    settings = RuntimeSettings.model_construct(
        environment=Environment.PRODUCTION,
        storage_backend=StorageBackend.LOCAL_DEV,
    )
    with pytest.raises(ValueError, match="Production requires Firestore"):
        build_repository(settings)


def test_redaction_filter_never_formats_sensitive_values() -> None:
    private = ("12345-1234567-1", "+92 300 1234567", "example@example.net", "Urdu input", "Full name", "Street name")
    assert redact(" ".join(private[:3])) == "[REDACTED] [REDACTED] [REDACTED]"
    logger = logging.getLogger("test-redaction")
    record = logger.makeRecord(
        logger.name,
        logging.ERROR,
        __file__,
        1,
        "request had %s",
        (private,),
        (RuntimeError, RuntimeError(private), None),
        extra={"message_text": private[3], "full_name": private[4], "location": private[5]},
    )
    filtered = PIIRedactionFilter().filter(record)
    event = JsonFormatter().format(filtered if isinstance(filtered, logging.LogRecord) else record)
    assert all(value not in event for value in private)
    assert "application_event" in event
