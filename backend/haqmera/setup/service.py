"""Installation lifecycle and feature settings shared by the wizard and console."""

import asyncio
import hmac
import logging
import secrets
from functools import cached_property
from pathlib import Path
from time import monotonic

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from haqmera.api.services import Services
from haqmera.config import Environment
from haqmera.runtime.errors import Conflict, Forbidden, RuntimeFailure, Unavailable
from haqmera.schemas.common import ErrorCode, utcnow
from haqmera.setup.auth import AdminUnauthorized, LoginLimiter, Passwords
from haqmera.setup.checks import CheckID, CheckResult, Connectivity
from haqmera.setup.flags import Feature, effective_flags
from haqmera.setup.store import FirestoreSetupStore, LocalSetupStore, SetupState
from haqmera.storage.firestore import FirestoreRepository

_log = logging.getLogger(__name__)
_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
_FLAG_TTL = 3.0


class SetupClosed(RuntimeFailure):
    http_status = 410
    error_code = ErrorCode.CONFLICT
    message = "Setup is already complete."


class SetupCodeRequired(Forbidden):
    message = "Enter the setup code shown in the server startup output."


class ChecksFailed(Conflict):
    message = "All required services must pass their connection checks before setup can finish."


class AdminNotConfigured(Conflict):
    message = "Finish setup before signing in to the admin console."


class AdminSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    admin_session_secret: SecretStr | None = None


class Installation:
    def __init__(self, services: Services) -> None:
        self.services = services
        self.code: str | None = None
        self.connectivity = Connectivity(services)
        self.passwords = Passwords()
        self._startup_lock = asyncio.Lock()
        self._completion_lock = asyncio.Lock()
        self._flag_lock = asyncio.Lock()
        self._started = False
        self._flag_until = 0.0
        self._saved_flags: dict[Feature, bool] | None = None
        self._recent_checks: tuple[float, dict[Feature, bool], list[CheckResult]] | None = None

    @cached_property
    def environment_secret(self) -> SecretStr | None:
        secret = AdminSettings().admin_session_secret
        if secret is not None and len(secret.get_secret_value().encode()) < 32:
            raise ValueError("ADMIN_SESSION_SECRET must contain at least 32 bytes.")
        return secret

    @cached_property
    def store(self) -> LocalSetupStore | FirestoreSetupStore:
        repo = self.services.repo
        if isinstance(repo, FirestoreRepository):
            return FirestoreSetupStore(repo.client)
        path = getattr(self.services.settings, "local_data_file", None)
        if path:
            file = Path(path)
            return LocalSetupStore(file.with_name(f"{file.stem}.setup.json"))
        if self.services.settings.environment == Environment.TEST:
            return LocalSetupStore(None)
        return LocalSetupStore(Path(".local_data/setup.json"))

    @cached_property
    def login_limiter(self) -> LoginLimiter:
        store = self.store
        return LoginLimiter(store.client if isinstance(store, FirestoreSetupStore) else None)

    async def start(self) -> None:
        async with self._startup_lock:
            if self._started:
                return
            _ = self.environment_secret
            state = await self.store.read()
            self._cache_flags(state)
            if state is None:
                groups = ("".join(secrets.choice(_CODE_ALPHABET) for _ in range(4)) for _ in range(2))
                self.code = "-".join(groups)
                print(f"HaqMera setup code: {self.code}", flush=True)
            self._started = True

    async def authorize_setup(self, supplied: str) -> None:
        if await self.store.read() is not None:
            self.code = None
            raise SetupClosed()
        if (
            self.code is None
            or len(supplied) != 9
            or not supplied.isascii()
            or not hmac.compare_digest(self.code, supplied.upper())
        ):
            raise SetupCodeRequired()

    async def complete(self, password: SecretStr) -> None:
        async with self._completion_lock:
            if await self.store.read() is not None:
                self.code = None
                raise SetupClosed()
            flags = self.effective_flags({})
            checks = await self.connectivity.run(flags, required_only=True)
            if not requirements_met(checks):
                raise ChecksFailed()
            state = SetupState(
                admin_password_hash=await self.passwords.hash(password),
                completed_at=utcnow(),
                admin_session_secret=None if self.environment_secret else SecretStr(secrets.token_urlsafe(32)),
            )
            async with self._flag_lock:
                if not await self.store.complete(state):
                    self.code = None
                    raise SetupClosed()
                self.code = None
                self._cache_flags(state)
            self._recent_checks = (monotonic(), flags, checks)
            _log.info("setup_completed")

    def signing_secret(self, state: SetupState) -> SecretStr:
        secret = self.environment_secret or state.admin_session_secret
        if secret is None:
            raise AdminUnauthorized()
        return secret

    def effective_flags(self, saved: dict[Feature, bool]) -> dict[Feature, bool]:
        return effective_flags(saved, production=self.services.settings.environment == Environment.PRODUCTION)

    async def run_checks(self, *, only: CheckID | None = None, required_only: bool = False) -> list[CheckResult]:
        state = await self.store.read()
        flags = self.effective_flags(state.feature_flags if state else {})
        checks = await self.connectivity.run(flags, only=only, required_only=required_only)
        if only is None:
            self._recent_checks = (monotonic(), flags, checks)
        return checks

    async def checklist_checks(self, state: SetupState) -> bool:
        flags = self.effective_flags(state.feature_flags)
        if self._recent_checks is not None:
            at, checked_flags, checks = self._recent_checks
            if monotonic() - at < 60 and flags == checked_flags:
                return requirements_met(checks)
        return requirements_met(await self.run_checks(required_only=True))

    async def update(
        self,
        state: SetupState,
        *,
        flags: dict[Feature, bool] | None = None,
        password_hash: SecretStr | None = None,
    ) -> SetupState:
        async with self._flag_lock:
            updated = await self.store.update(state.admin_password_hash, flags=flags, password_hash=password_hash)
            if updated is None:
                raise AdminUnauthorized()
            self._cache_flags(updated)
            if flags:
                self._recent_checks = None
            return updated

    def _cache_flags(self, state: SetupState | None) -> None:
        self._saved_flags = state.feature_flags if state else {}
        self._flag_until = monotonic() + _FLAG_TTL

    async def flags(self) -> dict[Feature, bool]:
        if monotonic() >= self._flag_until:
            async with self._flag_lock:
                if monotonic() >= self._flag_until:
                    try:
                        self._cache_flags(await self.store.read())
                    except Unavailable:
                        if self._saved_flags is None:
                            raise
                        # Keep the last persisted overrides during a temporary storage outage.
                        self._flag_until = monotonic() + _FLAG_TTL
        return self._saved_flags or {}


def requirements_met(checks: list[CheckResult]) -> bool:
    return all(row.status == "ok" for row in checks if row.required)
