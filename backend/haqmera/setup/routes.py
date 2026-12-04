"""Same-origin setup and administration endpoints."""

import logging
import os
from typing import Annotated, Literal
from urllib.parse import urlsplit

from anyio.to_thread import run_sync
from fastapi import APIRouter, Depends, Request
from pydantic import Field, SecretStr, StrictBool

from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.routes import ok, services
from haqmera.config import Environment
from haqmera.legal.library.sources import verified_files
from haqmera.runtime.errors import InvalidRequest
from haqmera.schemas.common import ApiResponse, ErrorCode, StrictModel
from haqmera.setup.auth import SESSION_SECONDS, AdminUnauthorized, issue_session, verify_session
from haqmera.setup.checks import CheckID, CheckResult
from haqmera.setup.flags import Feature
from haqmera.setup.service import AdminNotConfigured, Installation
from haqmera.setup.store import SetupState

_log = logging.getLogger(__name__)
router = APIRouter(responses=API_ERROR_RESPONSES)
_OLD_PASSWORD = Annotated[SecretStr, Field(max_length=1024)]
_NEW_PASSWORD = Annotated[SecretStr, Field(min_length=12, max_length=1024)]


class SetupStatus(StrictModel):
    configured: bool


class EmptyCheckRequest(StrictModel):
    pass


class SetupComplete(StrictModel):
    admin_password: _NEW_PASSWORD


class Login(StrictModel):
    password: _OLD_PASSWORD


class Session(StrictModel):
    token: str
    expires_in: int = SESSION_SECONDS


class PasswordChange(StrictModel):
    current_password: _OLD_PASSWORD
    new_password: _NEW_PASSWORD


class Usage(StrictModel):
    request_count: int = 0
    model_calls: int = 0
    estimated_cost_usd: float | None = 0
    errors: dict[ErrorCode, int] = Field(default_factory=dict)


class ChecklistItem(StrictModel):
    id: str
    status: Literal["ok", "action", "manual"]
    message: str
    fix_url: str | None = None


def installation(request: Request) -> Installation:
    return request.app.state.installation


Install = Annotated[Installation, Depends(installation)]


async def require_admin(request: Request, install: Install) -> SetupState:
    token = request.headers.get("X-HaqMera-Admin", "")
    if not token:
        raise AdminUnauthorized()
    state = await install.store.read()
    if state is None or not verify_session(token, install.signing_secret(state), state.admin_password_hash):
        raise AdminUnauthorized()
    return state


Admin = Annotated[SetupState, Depends(require_admin)]


@router.get("/setup/status", tags=["setup"])
async def setup_status(request: Request, install: Install) -> ApiResponse[SetupStatus]:
    return ok(request, SetupStatus(configured=await install.store.read() is not None))


@router.post("/setup/checks", tags=["setup"], responses={410: {"model": ApiResponse[None]}})
async def setup_checks(
    request: Request, install: Install, service: CheckID | None = None, payload: EmptyCheckRequest | None = None
) -> ApiResponse[list[CheckResult]]:
    return ok(request, await install.run_checks(only=service))


@router.post("/setup/complete", tags=["setup"], responses={410: {"model": ApiResponse[None]}})
async def complete_setup(request: Request, payload: SetupComplete, install: Install) -> ApiResponse[SetupStatus]:
    await install.complete(payload.admin_password)
    return ok(request, SetupStatus(configured=True))


@router.post("/admin/login", tags=["admin"])
async def login(request: Request, payload: Login, install: Install) -> ApiResponse[Session]:
    state = await install.store.read()
    if state is None:
        raise AdminNotConfigured()
    secret = install.signing_secret(state)
    await install.login_limiter.check(request.client.host if request.client is not None else "unknown", secret)
    if not await install.passwords.verify(payload.password, state.admin_password_hash):
        _log.info("admin_login_failed")
        raise AdminUnauthorized()
    _log.info("admin_login_succeeded")
    return ok(request, Session(token=issue_session(secret, state.admin_password_hash)))


@router.get("/admin/health", tags=["admin"])
async def health(
    request: Request, install: Install, _admin: Admin, service: CheckID | None = None
) -> ApiResponse[list[CheckResult]]:
    checks = await install.run_checks(only=service)
    _log.info("admin_health_checked")
    return ok(request, checks)


@router.get("/admin/features", tags=["admin"])
async def features(request: Request, admin: Admin, install: Install) -> ApiResponse[dict[Feature, bool]]:
    return ok(request, install.effective_flags(admin.feature_flags))


@router.patch("/admin/features", tags=["admin"])
async def update_features(
    request: Request, payload: dict[Feature, StrictBool], admin: Admin, install: Install
) -> ApiResponse[dict[Feature, bool]]:
    if not payload:
        raise InvalidRequest()
    updated = await install.update(admin, flags=payload)
    _log.info("admin_features_updated")
    return ok(request, install.effective_flags(updated.feature_flags))


@router.get("/admin/usage", tags=["admin"])
async def usage(request: Request, _admin: Admin) -> ApiResponse[Usage]:
    summary = next(
        (row for row in services(request).observatory.summary() if row.agent is None and row.intent is None),
        None,
    )
    if summary is None:
        return ok(request, Usage())
    return ok(
        request,
        Usage(
            request_count=summary.count,
            model_calls=summary.model_calls,
            estimated_cost_usd=summary.est_cost_usd,
            errors=summary.errors,
        ),
    )


def _item(id: str, passed: bool, good: str, action: str) -> ChecklistItem:
    return ChecklistItem(id=id, status="ok" if passed else "action", message=good if passed else action)


def _secure_origin(value: str) -> bool:
    try:
        url = urlsplit(value)
        return bool(
            url.scheme == "https"
            and url.hostname
            and "*" not in url.netloc
            and not (url.username or url.password or url.path or url.query or url.fragment)
        )
    except ValueError:
        return False


@router.get("/admin/production-checklist", tags=["admin"])
async def production_checklist(request: Request, install: Install, admin: Admin) -> ApiResponse[list[ChecklistItem]]:
    settings = services(request).settings
    firebase = settings.auth_mode == "firebase"
    origins = getattr(settings, "cors_origins", [])
    try:
        await run_sync(verified_files, abandon_on_cancel=True)
        verified = True
    except (OSError, ValueError):
        verified = False
    return ok(
        request,
        [
            _item(
                "environment",
                settings.environment == Environment.PRODUCTION,
                "Production mode is active.",
                "Set ENVIRONMENT=production before serving workers.",
            ),
            _item("firebase_auth", firebase, "Worker authentication uses Firebase.", "Set AUTH_MODE=firebase."),
            _item(
                "revocation_checks",
                firebase and not os.getenv("FIREBASE_AUTH_EMULATOR_HOST"),
                "Firebase token revocation checks are enforced.",
                "Use Firebase Auth outside the emulator.",
            ),
            _item(
                "cors_origins",
                all(_secure_origin(origin) for origin in origins),
                "CORS is restricted to HTTPS origins or same-origin access.",
                "Set CORS_ORIGINS to explicit HTTPS origins, or leave it empty for same-origin access.",
            ),
            _item(
                "dev_endpoints",
                not (settings.enable_dev_endpoints or getattr(settings, "enable_agent_observatory", False)),
                "Developer endpoints and the Agent Observatory are disabled.",
                "Disable developer endpoints and the Agent Observatory.",
            ),
            ChecklistItem(
                id="budget_alerts",
                status="manual",
                message="Confirm that the billing account has budget alerts.",
                fix_url="https://console.cloud.google.com/billing/budgets",
            ),
            _item(
                "legal_sources",
                verified,
                "Bundled legal source checksums match the reviewed registry.",
                "Restore and verify the bundled official sources.",
            ),
            _item(
                "required_checks",
                await install.checklist_checks(admin),
                "Required connections are healthy.",
                "Open Service health and resolve the required connection failures.",
            ),
        ],
    )


@router.post("/admin/password", tags=["admin"])
async def change_password(
    request: Request, payload: PasswordChange, admin: Admin, install: Install
) -> ApiResponse[None]:
    if not await install.passwords.verify(payload.current_password, admin.admin_password_hash):
        _log.info("admin_password_change_failed")
        raise AdminUnauthorized()
    await install.update(admin, password_hash=await install.passwords.hash(payload.new_password))
    _log.info("admin_password_changed")
    return ok(request, None)
