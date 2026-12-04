"""Verify Google Cloud Scheduler OIDC credentials independently of worker auth."""

from functools import partial
from typing import Annotated

from anyio.to_thread import run_sync
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_oauth2_token

from haqmera.runtime.errors import AuthUnavailable, Forbidden, Unauthenticated
from haqmera.storage.records import key_digest

_scheduler_bearer = HTTPBearer(auto_error=False, scheme_name="SchedulerOIDC")
_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}


def _verify(token: str, audience: str) -> dict:
    return verify_oauth2_token(token, partial(GoogleRequest(), timeout=5), audience=audience)


async def require_scheduler(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_scheduler_bearer)],
) -> None:
    svc = request.app.state.services
    audience = svc.settings.scheduler_audience
    account = svc.settings.scheduler_service_account
    if credentials is None or len(credentials.credentials) > 8192:
        raise Unauthenticated()
    if not audience or not account:
        raise AuthUnavailable()
    try:
        claims = await run_sync(_verify, credentials.credentials, audience, abandon_on_cancel=True)
    except TransportError:
        raise AuthUnavailable() from None
    except (ValueError, KeyError, TypeError, GoogleAuthError):
        raise Unauthenticated() from None
    if claims.get("iss") not in _ISSUERS or claims.get("aud") != audience:
        raise Unauthenticated()
    if claims.get("email") != account or claims.get("email_verified") is not True:
        raise Forbidden()
    identity = f"scheduler:{key_digest(account)}"
    svc.limiter.check(identity)
    if svc.shared_limiter is not None:
        await svc.shared_limiter.check(identity)
