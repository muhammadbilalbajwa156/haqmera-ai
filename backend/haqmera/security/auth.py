"""Verify bearer credentials and derive identity exclusively from verified claims."""

import asyncio
import os
from collections import OrderedDict
from functools import partial
from hashlib import sha256
from time import monotonic, time
from typing import Annotated
from uuid import uuid4

import firebase_admin
from anyio.to_thread import run_sync
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth
from firebase_admin import exceptions as firebase_errors
from google.auth.exceptions import GoogleAuthError

from haqmera.config import Environment, Settings
from haqmera.core.interfaces import Principal
from haqmera.runtime.errors import AuthUnavailable, Forbidden, Unauthenticated
from haqmera.security.dev_tokens import valid_uid, verify_token

_bearer = HTTPBearer(auto_error=False)


class FirebaseVerifier:
    def __init__(self, settings: Settings) -> None:
        self.project = settings.firebase_project_id or settings.google_cloud_project
        self._verified: OrderedDict[bytes, tuple[float, Principal]] = OrderedDict()
        self._cache_generation = 0
        self.app: firebase_admin.App | None = None

    async def verify(self, token: str) -> Principal:
        # The Admin SDK trusts unsigned tokens when pointed at the Auth emulator.
        if os.getenv("FIREBASE_AUTH_EMULATOR_HOST"):
            raise AuthUnavailable()
        if len(token) > 8192:
            raise Unauthenticated()
        digest = sha256(token.encode()).digest()
        now = monotonic()
        generation = self._cache_generation
        if cached := self._verified.pop(digest, None):
            expires, principal = cached
            if now < expires:
                self._verified[digest] = cached
                return principal
        try:
            claims = await run_sync(
                partial(auth.verify_id_token, token, app=self._app(), check_revoked=True),
                abandon_on_cancel=True,
            )
        except (auth.InvalidIdTokenError, auth.UserDisabledError, auth.UserNotFoundError):
            raise Unauthenticated() from None
        except (ValueError, firebase_errors.FirebaseError, GoogleAuthError):
            raise AuthUnavailable() from None
        uid = claims.get("uid")
        if not valid_uid(uid):
            raise Unauthenticated()
        if generation != self._cache_generation:
            # This verifier revoked or deleted sessions while the SDK was in flight.
            # Its answer may predate the change.
            raise Unauthenticated()
        roles = frozenset({"developer"}) if claims.get("developer") is True else frozenset()
        principal = Principal(uid, "firebase", roles)
        # Bound staleness across instances and never cache beyond the JWT expiration.
        expiry = claims.get("exp")
        if isinstance(expiry, int):
            self._verified[digest] = (min(now + 15, monotonic() + expiry - time()), principal)
            if len(self._verified) > 4096:
                self._verified.popitem(last=False)
        return principal

    def _app(self) -> firebase_admin.App:
        if self.app is None:
            self.app = firebase_admin.initialize_app(
                options={"projectId": self.project, "httpTimeout": 5}, name=f"haqmera-{uuid4().hex}"
            )
        return self.app

    def _invalidate(self, uid: str) -> None:
        self._cache_generation += 1
        for key, (_, principal) in list(self._verified.items()):
            if principal.user_id == uid:
                del self._verified[key]

    async def revoke_sessions(self, uid: str) -> None:
        """Revoke Firebase sessions and invalidate all locally cached tokens for this worker."""
        try:
            await run_sync(partial(auth.revoke_refresh_tokens, uid, app=self._app()), abandon_on_cancel=True)
            self._invalidate(uid)
        except (ValueError, firebase_errors.FirebaseError, GoogleAuthError):
            raise AuthUnavailable() from None

    async def delete_account(self, uid: str) -> bool:
        """Delete the sign-in account. Returns False if it was already gone."""
        if os.getenv("FIREBASE_AUTH_EMULATOR_HOST"):
            raise AuthUnavailable()
        try:
            await run_sync(partial(auth.delete_user, uid, app=self._app()), abandon_on_cancel=True)
        except auth.UserNotFoundError:
            self._invalidate(uid)
            return False
        except (ValueError, firebase_errors.FirebaseError, GoogleAuthError):
            raise AuthUnavailable() from None
        self._invalidate(uid)
        return True

    def close(self) -> None:
        if self.app is not None:
            firebase_admin.delete_app(self.app)
            self.app = None


async def get_principal(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Principal:
    if credentials is None:
        raise Unauthenticated()
    services = request.app.state.services
    settings = services.settings
    if settings.auth_mode == "firebase":
        async with asyncio.timeout_at(getattr(request.state, "deadline", None)):
            principal = await services.firebase.verify(credentials.credentials)
    else:
        if settings.environment == Environment.PRODUCTION or settings.dev_auth_secret is None:
            raise Unauthenticated()
        principal = verify_token(credentials.credentials, settings.dev_auth_secret.get_secret_value())
    services.limiter.check(principal.user_id)
    if services.shared_limiter is not None:
        async with asyncio.timeout_at(getattr(request.state, "deadline", None)):
            await services.shared_limiter.check(principal.user_id, fail_closed=True)
    if request.method == "POST" and (request.url.path in PAID_PATHS or request.url.path.endswith("/extract")):
        async with asyncio.timeout_at(getattr(request.state, "deadline", None)):
            await services.paid_quota.check(principal.user_id)
    return principal


# Routes that call paid model or provider APIs; each counts against the per-user daily quota.
PAID_PATHS = frozenset(
    {
        "/api/v1/agent/message",
        "/api/v1/agent/message/stream",
        "/api/v1/assistant/message",
        "/api/v1/assistant/speech",
        "/api/v1/evidence/analyse",
        "/api/v1/onboarding/respond",
        "/api/v1/onboarding/voice",
        "/api/v1/rights/ask",
        "/api/v1/rights/library/search",
    }
)


async def require_developer(request: Request, principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
    settings = request.app.state.services.settings
    enabled = settings.enable_dev_endpoints or getattr(settings, "enable_agent_observatory", False)
    if not enabled or "developer" not in principal.roles:
        raise Forbidden()
    return principal
