"""Private installation state, independent of worker data and account exports."""

import asyncio
import json
import os
from contextlib import contextmanager
from datetime import datetime
from fcntl import LOCK_EX, LOCK_SH, flock
from functools import partial
from pathlib import Path
from tempfile import NamedTemporaryFile

from anyio.to_thread import run_sync
from google.api_core.exceptions import AlreadyExists, GoogleAPICallError, RetryError
from google.cloud.firestore_v1 import AsyncClient, AsyncTransaction, async_transactional
from pydantic import Field, SecretStr

from haqmera.runtime.errors import Unavailable
from haqmera.schemas.common import StrictModel
from haqmera.setup.flags import Feature
from haqmera.storage.firestore import storage_errors

RPC_TIMEOUT = 3.0


class SetupState(StrictModel):
    configured: bool = True
    admin_password_hash: SecretStr
    feature_flags: dict[Feature, bool] = Field(default_factory=dict)
    completed_at: datetime
    admin_session_secret: SecretStr | None = None

    def record(self) -> dict:
        return {
            **self.model_dump(mode="json", exclude={"admin_password_hash", "admin_session_secret"}),
            "admin_password_hash": self.admin_password_hash.get_secret_value(),
            "admin_session_secret": self.admin_session_secret.get_secret_value() if self.admin_session_secret else None,
        }


class FirestoreSetupStore:
    def __init__(self, client: AsyncClient) -> None:
        self.client = client
        self.ref = client.collection("haqmera_installation").document("setup")

    @storage_errors
    async def read(self) -> SetupState | None:
        snapshot = await self.ref.get(retry=None, timeout=RPC_TIMEOUT)
        return SetupState.model_validate(snapshot.to_dict()) if snapshot.exists else None

    @storage_errors
    async def complete(self, state: SetupState) -> bool:
        try:
            await self.ref.create(state.record(), retry=None, timeout=RPC_TIMEOUT)
        except AlreadyExists:
            return False
        return True

    @storage_errors
    async def update(
        self,
        expected_hash: SecretStr,
        *,
        flags: dict[Feature, bool] | None = None,
        password_hash: SecretStr | None = None,
    ) -> SetupState | None:
        @async_transactional
        async def change(tx: AsyncTransaction) -> SetupState | None:
            snapshot = await self.ref.get(transaction=tx, retry=None, timeout=RPC_TIMEOUT)
            current = SetupState.model_validate(snapshot.to_dict()) if snapshot.exists else None
            updated = _updated(current, expected_hash, flags, password_hash)
            if updated is not None:
                tx.set(self.ref, updated.record())
            return updated

        try:
            async with asyncio.timeout(5):
                return await change(self.client.transaction(max_attempts=3))
        except (GoogleAPICallError, RetryError, TimeoutError):
            raise Unavailable() from None


def _updated(
    current: SetupState | None,
    expected_hash: SecretStr,
    flags: dict[Feature, bool] | None,
    password_hash: SecretStr | None,
) -> SetupState | None:
    if current is None or current.admin_password_hash != expected_hash:
        return None
    return current.model_copy(
        update={
            "feature_flags": {**current.feature_flags, **(flags or {})},
            "admin_password_hash": password_hash or current.admin_password_hash,
        }
    )


class LocalSetupStore:
    """Persist to a separate owner-only file, with atomic writes across local processes."""

    def __init__(self, path: Path | None) -> None:
        self.path = path
        self._state: SetupState | None = None

    @contextmanager
    def _locked(self, *, write: bool = False):
        if self.path is None:
            yield
            return
        if not write and not self.path.parent.exists():
            yield
            return
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with open(self.path.with_suffix(".lock"), "a", encoding="utf-8", opener=_private_file) as lock:
                flock(lock, LOCK_EX if write else LOCK_SH)
                yield
        except (OSError, ValueError):
            raise Unavailable() from None

    def _read(self) -> SetupState | None:
        if self.path is None:
            return self._state
        try:
            contents = self.path.read_bytes()
        except FileNotFoundError:
            return None
        return SetupState.model_validate_json(contents)

    def _save(self, state: SetupState) -> None:
        if self.path is None:
            self._state = state
            return
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent, delete=False) as file:
                temporary = Path(file.name)
                json.dump(state.record(), file)
                file.flush()

                os.fsync(file.fileno())
            temporary.replace(self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _access(
        self,
        *,
        create: SetupState | None = None,
        expected_hash: SecretStr | None = None,
        flags: dict[Feature, bool] | None = None,
        password_hash: SecretStr | None = None,
    ) -> SetupState | None:
        with self._locked(write=create is not None or expected_hash is not None):
            current = self._read()
            if create is None and expected_hash is None:
                return current
            updated = create if current is None else None
            if expected_hash is not None:
                updated = _updated(current, expected_hash, flags, password_hash)
            if updated is not None:
                self._save(updated)
            return updated

    async def read(self) -> SetupState | None:
        if self.path is None:
            return self._state
        return await run_sync(self._access)

    async def complete(self, state: SetupState) -> bool:
        access = partial(self._access, create=state)
        return (access() if self.path is None else await run_sync(access)) is not None

    async def update(
        self,
        expected_hash: SecretStr,
        *,
        flags: dict[Feature, bool] | None = None,
        password_hash: SecretStr | None = None,
    ) -> SetupState | None:
        access = partial(self._access, expected_hash=expected_hash, flags=flags, password_hash=password_hash)
        return access() if self.path is None else await run_sync(access)


def _private_file(path: str, flags: int) -> int:

    return os.open(path, flags, 0o600)
