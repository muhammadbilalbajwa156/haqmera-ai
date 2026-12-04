"""Short-lived, audience-specific development credentials signed with HMAC-SHA256."""

import argparse
import base64
import binascii
import hashlib
import hmac
import json
import time

from haqmera.config import Environment
from haqmera.core.interfaces import Principal
from haqmera.runtime.errors import Unauthenticated

_AUDIENCE = "haqmera-dev-v1"
_MAX_TTL = 3600


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _decode(value: str) -> bytes:
    raw = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    if _encode(raw) != value:
        raise ValueError("Noncanonical token encoding.")
    return raw


def valid_uid(uid: object) -> bool:
    return isinstance(uid, str) and 0 < len(uid) <= 128 and uid.isprintable() and bool(uid.strip())


def _sign(secret: str, payload: str) -> bytes:
    return hmac.digest(secret.encode(), f"{_AUDIENCE}.{payload}".encode("ascii"), hashlib.sha256)


def mint_token(user_id: str, secret: str, *, ttl_seconds: int = 900, developer: bool = False) -> str:
    if not secret or not valid_uid(user_id) or not 0 < ttl_seconds <= _MAX_TTL:
        raise ValueError("A secret, valid user ID and lifetime between 1 and 3600 seconds are required.")
    now = int(time.time())
    claims = {"sub": user_id, "iat": now, "exp": now + ttl_seconds, "developer": developer}
    payload = _encode(json.dumps(claims, separators=(",", ":")).encode())
    return f"{_AUDIENCE}.{payload}.{_encode(_sign(secret, payload))}"


def verify_token(token: str, secret: str) -> Principal:
    try:
        if not secret or len(token) > 4096:
            raise ValueError
        audience, payload, signature = token.split(".")
        if audience != _AUDIENCE or not hmac.compare_digest(_sign(secret, payload), _decode(signature)):
            raise ValueError
        claims = json.loads(_decode(payload))
        uid, issued, expires = claims["sub"], claims["iat"], claims["exp"]
        if (
            not valid_uid(uid)
            or type(issued) is not int
            or type(expires) is not int
            or not issued <= int(time.time()) < expires
            or expires - issued > _MAX_TTL
        ):
            raise ValueError
    except (ValueError, KeyError, TypeError, UnicodeError, binascii.Error):
        raise Unauthenticated() from None
    return Principal(uid, "dev", frozenset({"developer"}) if claims.get("developer") is True else frozenset())


def main() -> None:
    import os

    from dotenv import dotenv_values

    parser = argparse.ArgumentParser(description="Print a signed development bearer token to stdout.")
    parser.add_argument("user_id")
    parser.add_argument("--ttl-seconds", type=int, default=900)
    parser.add_argument("--developer", action="store_true")
    args = parser.parse_args()
    environment = {**dotenv_values(".env"), **os.environ}
    if environment.get("ENVIRONMENT") == Environment.PRODUCTION:
        parser.error("Development credentials are disabled in production.")
    try:
        token = mint_token(
            args.user_id,
            environment.get("DEV_AUTH_SECRET") or "",
            ttl_seconds=args.ttl_seconds,
            developer=args.developer,
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(token)


if __name__ == "__main__":
    main()
