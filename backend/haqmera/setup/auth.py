"""Password derivation, short-lived sessions and login attempt limits."""

import hashlib
import hmac
import secrets
import time
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from functools import partial
from math import ceil

from anyio import CapacityLimiter
from anyio.to_thread import run_sync
from google.cloud.firestore_v1 import AsyncClient, AsyncTransaction, async_transactional
from pydantic import SecretStr

from haqmera.runtime.errors import RateLimited, RuntimeFailure
from haqmera.schemas.common import ErrorCode
from haqmera.setup.store import RPC_TIMEOUT
from haqmera.storage.firestore import storage_errors

SESSION_SECONDS = 15 * 60
_LOGIN_WINDOW = 60
_LOGIN_LIMIT = 5


class AdminUnauthorized(RuntimeFailure):
    error_code = ErrorCode.UNAUTHENTICATED
    message = "A valid admin password or session is required."


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, dklen=32, maxmem=64 * 1024**2)


class Passwords:
    def __init__(self) -> None:
        self._threads = CapacityLimiter(2)

    async def hash(self, password: SecretStr) -> SecretStr:
        salt = secrets.token_bytes(16)
        digest = await run_sync(partial(_derive, password.get_secret_value(), salt), limiter=self._threads)
        return SecretStr(f"scrypt-v1${salt.hex()}${digest.hex()}")

    async def verify(self, password: SecretStr, saved: SecretStr) -> bool:
        algorithm, salt, digest = saved.get_secret_value().split("$")
        if algorithm != "scrypt-v1":
            return False
        derived = await run_sync(
            partial(_derive, password.get_secret_value(), bytes.fromhex(salt)), limiter=self._threads
        )
        return hmac.compare_digest(derived, bytes.fromhex(digest))


def _signature(secret: SecretStr, password_hash: SecretStr, claims: str) -> str:
    binding = f"haqmera-admin/v1:{claims}:{password_hash.get_secret_value()}"
    return hmac.digest(secret.get_secret_value().encode(), binding.encode(), "sha256").hex()


def issue_session(secret: SecretStr, password_hash: SecretStr) -> str:
    claims = f"{int(time.time()) + SESSION_SECONDS}.{secrets.token_hex(16)}"
    return f"{claims}.{_signature(secret, password_hash, claims)}"


def verify_session(token: str, secret: SecretStr, password_hash: SecretStr) -> bool:
    if len(token) > 128 or not token.isascii():
        return False
    expires, dot, remaining = token.partition(".")
    nonce, _, signature = remaining.partition(".")
    if not dot or not expires.isdecimal() or len(nonce) != 32 or len(signature) != 64:
        return False
    return hmac.compare_digest(signature, _signature(secret, password_hash, f"{expires}.{nonce}")) and (
        time.time() < int(expires)
    )


class LoginLimiter:
    def __init__(self, client: AsyncClient | None = None) -> None:
        self.client = client
        self._local: OrderedDict[str, list[float]] = OrderedDict()

    @storage_errors
    async def check(self, ip: str, secret: SecretStr) -> None:
        key = hmac.digest(secret.get_secret_value().encode(), f"admin-login:{ip}".encode(), "sha256").hex()
        now = time.time()
        if self.client is None:
            while self._local and next(iter(self._local.values()))[-1] <= now - _LOGIN_WINDOW:
                self._local.popitem(last=False)
            if key not in self._local and len(self._local) >= 4096:
                raise RateLimited(_LOGIN_WINDOW)
            attempts = _permit(self._local.get(key, []), now)
            self._local[key] = attempts
            self._local.move_to_end(key)
            return

        ref = self.client.collection("rate_limits").document(f"admin_login_{key}")

        @async_transactional
        async def permit(tx: AsyncTransaction) -> None:
            snapshot = await ref.get(transaction=tx, retry=None, timeout=RPC_TIMEOUT)
            attempts = _permit((snapshot.to_dict() or {}).get("attempts", []), now)
            tx.set(
                ref,
                {"attempts": attempts, "expire_at": datetime.fromtimestamp(now, UTC) + timedelta(minutes=5)},
            )

        await permit(self.client.transaction(max_attempts=5))


def _permit(previous: list[float], now: float) -> list[float]:
    recent = [attempt for attempt in previous if attempt > now - _LOGIN_WINDOW]
    if len(recent) >= _LOGIN_LIMIT:
        raise RateLimited(max(1, ceil(recent[0] + _LOGIN_WINDOW - now)))
    return [*recent, now]
