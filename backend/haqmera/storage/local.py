"""Asyncio-locked development repository with optional atomic JSON snapshots."""

import asyncio
import json
import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any

from haqmera.runtime.approval import journal_key, note_resolution
from haqmera.runtime.errors import Conflict, ConsentRequired, NotFound, Unavailable
from haqmera.schemas.common import utcnow
from haqmera.schemas.domain import ProfilePatch, WageEntry, WorkerProfile
from haqmera.schemas.envelope import PendingConfirmation
from haqmera.security.consent import Consent, allows, check_pending
from haqmera.storage.collections import EXPORTED_COLLECTIONS, checked
from haqmera.storage.records import (
    CONFIRMATION_JOURNAL_FIELDS,
    encode,
    export_records,
    is_expired,
    key_digest,
    primary_employment_id,
    wage_in_window,
    wage_with_history_scope,
    with_patch,
    with_version,
)

_log = logging.getLogger(__name__)


_DELETIONS = "/account_deletions"


class LocalDevRepository:
    backend_name = "local-dev"

    def __init__(self, file_path: str | Path | None = None) -> None:
        self._lock = asyncio.Lock()
        self._path = Path(file_path).resolve() if file_path is not None else None
        self._users: dict[str, dict[str, Any]] = {}
        if self._path is not None:
            if not self._path.is_relative_to(Path.cwd() / ".local_data") or self._path.suffix != ".json":
                raise ValueError("LOCAL_DATA_FILE must be a JSON file under .local_data/")
            if self._path.exists():
                try:
                    self._users = json.loads(self._path.read_text(encoding="utf-8"))
                    if not isinstance(self._users, dict):
                        raise ValueError
                except (OSError, ValueError):
                    raise Unavailable() from None
        _log.warning("NON-PRODUCTION local-dev storage active")

    def _read(self, user_id: str, category: str, key: str) -> dict[str, Any] | None:
        return self._users.get(user_id, {}).get(category, {}).get(key)

    def _check_active(self, user_id: str) -> None:
        if self._read(_DELETIONS, "workers", key_digest(user_id)) is not None:
            raise NotFound()

    async def check_active(self, user_id: str) -> None:
        async with self._lock:
            self._check_active(user_id)

    async def start_account_deletion(self, user_id: str, *, remove_sign_in: bool | None = None) -> None:
        async with self._lock:
            key = key_digest(user_id)
            previous = self._read(_DELETIONS, "workers", key)
            if previous is None or (previous == {"deleted": True} and remove_sign_in is not None):
                now = utcnow()
                self._write(
                    _DELETIONS,
                    "workers",
                    key,
                    {
                        "phase": "objects",
                        "user_id": user_id,
                        "started_at": now,
                        "cleanup_after": now + timedelta(minutes=5),
                        "remove_sign_in": remove_sign_in,
                    },
                )

    async def list_due_account_deletions(self, now: datetime, *, limit: int) -> list[str]:
        async with self._lock:
            workers = self._users.get(_DELETIONS, {}).get("workers", {})
            due = sorted(
                (row["cleanup_after"], row["user_id"])
                for row in workers.values()
                if "cleanup_after" in row and datetime.fromisoformat(row["cleanup_after"]) <= now
            )
            return [uid for _, uid in due[:limit]]

    async def get_account_deletion(self, user_id: str) -> dict[str, Any] | None:
        async with self._lock:
            return encode(self._read(_DELETIONS, "workers", key_digest(user_id)))

    async def replace_account_deletion(self, user_id: str, previous: dict[str, Any], updated: dict[str, Any]) -> bool:
        async with self._lock:
            key = key_digest(user_id)
            if self._read(_DELETIONS, "workers", key) != previous:
                return False
            self._write(_DELETIONS, "workers", key, updated)
            return True

    def _write(self, user_id: str, category: str, key: str, value: Any) -> None:
        self._check_active(user_id)
        records = self._users.setdefault(user_id, {}).setdefault(category, {})
        previous = records.get(key)
        records[key] = encode(value)
        try:
            self._flush()
        except OSError:
            if previous is None:
                del records[key]
            else:
                records[key] = previous
            raise Unavailable() from None

    def _flush(self) -> None:
        if self._path is None:
            return
        self._path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary: Path | None = None
        try:
            with NamedTemporaryFile("w", dir=self._path.parent, encoding="utf-8", delete=False) as stream:
                temporary = Path(stream.name)
                json.dump(self._users, stream, ensure_ascii=False)
                stream.flush()
            temporary.replace(self._path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def _profile(self, user_id: str) -> WorkerProfile | None:
        data = self._read(user_id, "profile", "current")
        return WorkerProfile.model_validate(data) if data is not None else None

    async def get_profile(self, user_id: str) -> WorkerProfile | None:
        async with self._lock:
            return self._profile(user_id)

    async def upsert_profile(self, profile: WorkerProfile, *, expected_version: int | None) -> WorkerProfile:
        async with self._lock:
            data = self._read(profile.user_id, "profile", "current")
            version = data["version"] if data is not None else 0
            if expected_version is not None and expected_version != version:
                raise Conflict()
            updated = with_version(profile, version + 1)
            self._write(profile.user_id, "profile", "current", updated)
            return updated

    async def patch_profile(self, user_id: str, patch: ProfilePatch) -> WorkerProfile:
        async with self._lock:
            data = self._read(user_id, "profile", "current")
            profile = WorkerProfile.model_validate(data) if data is not None else WorkerProfile(user_id=user_id)
            updated = with_version(with_patch(profile, patch), profile.version + 1)
            self._write(user_id, "profile", "current", updated)
            return updated

    async def get_wage_by_key(self, user_id: str, idempotency_key: str) -> WageEntry | None:
        async with self._lock:
            data = self._read(user_id, "wages", key_digest(idempotency_key))
            return WageEntry.model_validate(data) if data is not None else None

    async def create_wage_entry(self, entry: WageEntry) -> tuple[WageEntry, bool]:
        return await self._create_wage_entry(entry, require_consent=False)

    async def create_consented_wage_entry(self, entry: WageEntry) -> tuple[WageEntry, bool]:
        return await self._create_wage_entry(entry, require_consent=True)

    async def _create_wage_entry(self, entry: WageEntry, *, require_consent: bool) -> tuple[WageEntry, bool]:
        key = key_digest(entry.idempotency_key)
        async with self._lock:
            existing = self._read(entry.user_id, "wages", key)
            if existing is not None:
                return WageEntry.model_validate(existing), False
            if require_consent and not allows(self._profile(entry.user_id), Consent.WAGE_RECORDS):
                raise ConsentRequired()
            if require_consent:
                from haqmera.storage.diary import DiaryRepository, _LocalTransaction

                self._check_active(entry.user_id)
                tx = _LocalTransaction(self, entry.user_id)
                employment_id = entry.employment_id or primary_employment_id(await tx.list("employment"), entry.user_id)
                entry = entry.model_copy(update={"employment_id": employment_id})
                await DiaryRepository.stage_monitoring(tx, entry.user_id, employment_id)
                tx.write("wages", key, entry)
                tx.commit()
                return entry, True
            self._write(entry.user_id, "wages", key, entry)
            return entry.model_copy(deep=True), True

    async def list_wage_entries(
        self, user_id: str, *, start: date | None = None, end: date | None = None, limit: int = 100
    ) -> list[WageEntry]:
        return await self.list_wage_entries_page(user_id, start=start, end=end, limit=limit)

    async def list_wage_entries_page(
        self, user_id: str, *, start: date | None, end: date | None, limit: int, after: tuple[date, str] | None = None
    ) -> list[WageEntry]:
        async with self._lock:
            entries = [
                (key, WageEntry.model_validate(data))
                for key, data in self._users.get(user_id, {}).get("wages", {}).items()
            ]
        ordered = sorted(
            ((entry.work_date, key, entry) for key, entry in entries if wage_in_window(entry, start, end)),
            key=lambda row: row[:2],
            reverse=True,
        )
        return [wage_with_history_scope(entry) for day, key, entry in ordered if after is None or (day, key) < after][
            :limit
        ]

    async def get_wage_entry(self, user_id: str, entry_id: str) -> WageEntry | None:
        async with self._lock:
            records = self._users.get(user_id, {}).get("wages", {}).values()
            entry = next(
                (
                    WageEntry.model_validate(row)
                    for row in records
                    if row["entry_id"] == entry_id and row["user_id"] == user_id
                ),
                None,
            )
        return wage_with_history_scope(entry) if entry is not None else None

    async def save_confirmation(self, pending: PendingConfirmation) -> None:
        async with self._lock:
            if self._read(pending.user_id, "confirmations", pending.confirmation_id) is not None:
                raise Conflict()
            check_pending(self._profile(pending.user_id), pending)
            self._write(
                pending.user_id,
                "confirmations",
                pending.confirmation_id,
                {**encode(pending), "submission_fingerprint": pending.submission_fingerprint},
            )

    async def get_confirmation(self, user_id: str, confirmation_id: str) -> PendingConfirmation | None:
        async with self._lock:
            data = self._read(user_id, "confirmations", confirmation_id)
            return (
                PendingConfirmation.model_validate(
                    {k: v for k, v in data.items() if k not in CONFIRMATION_JOURNAL_FIELDS}
                )
                if data is not None
                else None
            )

    async def can_resume_approval(self, user_id: str, confirmation_id: str, replay_key: str) -> bool:
        async with self._lock:
            record = self._read(user_id, "confirmations", confirmation_id)
            return record is not None and record.get("approved_operation") == replay_key

    async def resolve_confirmation(self, user_id: str, confirmation_id: str) -> bool:
        async with self._lock:
            data = self._read(user_id, "confirmations", confirmation_id)
            if data is None:
                return False
            journal = data.get("approved_operation")
            pending = PendingConfirmation.model_validate(
                {k: v for k, v in data.items() if k not in CONFIRMATION_JOURNAL_FIELDS}
            )
            key = journal_key(pending)
            if pending.resolved:
                if key is None or key != journal:
                    return False
                self._check_active(user_id)
                note_resolution(user_id, confirmation_id, resumed=True)
                return True
            if is_expired(pending.expires_at):
                return False
            self._write(
                user_id, "confirmations", confirmation_id, {**data, "resolved": True, "approved_operation": key}
            )
            note_resolution(user_id, confirmation_id)
            return True

    async def get_session(self, user_id: str, session_id: str) -> dict[str, Any] | None:
        async with self._lock:
            return encode(self._read(user_id, "sessions", session_id))

    async def save_session(self, user_id: str, session_id: str, data: dict[str, Any]) -> None:
        async with self._lock:
            self._write(user_id, "sessions", session_id, data)

    async def update_session(
        self,
        user_id: str,
        session_id: str,
        update: Callable[[dict[str, Any]], dict[str, Any]],
        *,
        without_history: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        async with self._lock:
            data = self._read(user_id, "sessions", session_id)
            if data is not None:
                if without_history is not None and not allows(self._profile(user_id), Consent.CONVERSATION_HISTORY):
                    update = without_history
                self._write(user_id, "sessions", session_id, update(encode(data)))

    async def record_execution(self, user_id: str, record: dict[str, Any]) -> None:
        async with self._lock:
            self._write(user_id, "executions", record["request_id"], record)

    async def get_execution(self, user_id: str, request_id: str) -> dict[str, Any] | None:
        async with self._lock:
            return encode(self._read(user_id, "executions", request_id))

    async def get_replay(self, user_id: str, key: str) -> dict[str, Any] | None:
        async with self._lock:
            return encode(self._read(user_id, "confirm_replays", key))

    async def claim_replay(self, user_id: str, key: str, fingerprint: str) -> bool:
        async with self._lock:
            existing = self._read(user_id, "confirm_replays", key)
            now = utcnow()
            if existing is not None and (
                existing["fingerprint"] != fingerprint
                or "response" in existing
                or ("leased_until" in existing and datetime.fromisoformat(existing["leased_until"]) > now)
            ):
                return False
            self._write(
                user_id,
                "confirm_replays",
                key,
                {"fingerprint": fingerprint, "leased_until": now + timedelta(minutes=3)},
            )
            return True

    async def release_replay(self, user_id: str, key: str, fingerprint: str) -> None:
        async with self._lock:
            self._write(user_id, "confirm_replays", key, {"fingerprint": fingerprint})

    async def finish_replay(self, user_id: str, key: str, fingerprint: str, response: dict[str, Any]) -> None:
        async with self._lock:
            self._write(user_id, "confirm_replays", key, {"fingerprint": fingerprint, "response": response})

    # ---- Phase 2: generic per-user documents (closed collection set) ----

    async def get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None:
        async with self._lock:
            return encode(self._read(user_id, checked(collection), doc_id))

    async def put_doc(
        self, user_id: str, collection: str, doc_id: str, data: dict[str, Any], *, create_only: bool = False
    ) -> bool:
        async with self._lock:
            if create_only and self._read(user_id, checked(collection), doc_id) is not None:
                return False
            self._write(user_id, checked(collection), doc_id, data)
            return True

    async def list_docs(self, user_id: str, collection: str, *, limit: int = 50) -> list[dict[str, Any]]:
        async with self._lock:
            records = self._users.get(user_id, {}).get(checked(collection), {})
            return [encode(value) for value in list(records.values())[-limit:]]

    async def delete_doc(self, user_id: str, collection: str, doc_id: str) -> None:
        async with self._lock:
            self._users.get(user_id, {}).get(checked(collection), {}).pop(doc_id, None)
            self._flush()

    async def list_pending_confirmations(self, user_id: str) -> list[PendingConfirmation]:
        async with self._lock:
            records = self._users.get(user_id, {}).get("confirmations", {}).values()
            pending = [PendingConfirmation.model_validate(r) for r in records if not r["resolved"]]
        return [p for p in pending if not p.resolved and not is_expired(p.expires_at)]

    async def export_user(self, user_id: str) -> dict[str, Any]:
        async with self._lock:
            data = self._users.get(user_id, {})
            return {
                name: encode(export_records(name, list(data.get(name, {}).values()))) for name in EXPORTED_COLLECTIONS
            }

    async def list_user_collections(self, user_id: str) -> list[str]:
        async with self._lock:
            return sorted(self._users.get(user_id, {}))

    async def delete_user(self, user_id: str) -> list[str]:
        await self.start_account_deletion(user_id)
        async with self._lock:
            removed = self._users.pop(user_id, {})
            try:
                self._flush()
            except OSError:
                self._users[user_id] = removed
                raise Unavailable() from None
            return sorted(removed)
