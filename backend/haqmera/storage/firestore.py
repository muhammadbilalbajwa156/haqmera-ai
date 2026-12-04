"""Firestore adapter. Every document and query is rooted in the caller's user document."""

from asyncio import AbstractEventLoop, Lock, get_running_loop
from collections.abc import Awaitable, Callable, Coroutine
from datetime import UTC, date, datetime, timedelta
from functools import wraps
from typing import Any
from weakref import WeakValueDictionary

from google.api_core.exceptions import AlreadyExists, GoogleAPICallError, RetryError
from google.auth.exceptions import GoogleAuthError
from google.cloud.firestore_v1 import AsyncClient, AsyncTransaction, FieldFilter, async_transactional
from google.cloud.firestore_v1.async_collection import AsyncCollectionReference
from google.cloud.firestore_v1.field_path import FieldPath

from haqmera.runtime.approval import journal_key, note_resolution
from haqmera.runtime.errors import Conflict, ConsentRequired, NotFound, Unavailable
from haqmera.schemas.common import utcnow
from haqmera.schemas.domain import ProfilePatch, WageEntry, WorkerProfile
from haqmera.schemas.envelope import PendingConfirmation
from haqmera.security.consent import Consent, allows, check_pending
from haqmera.storage.collections import EXPORTED_COLLECTIONS, checked
from haqmera.storage.records import (
    CONFIRMATION_JOURNAL_FIELDS,
    document_id,
    encode,
    export_records,
    is_expired,
    key_digest,
    next_monitoring_run,
    primary_employment_id,
    wage_with_history_scope,
    with_patch,
    with_version,
)

_mutation_locks: WeakValueDictionary[tuple[AbstractEventLoop, str, str, str], Lock] = WeakValueDictionary()


def storage_errors[**P, T](method: Callable[P, Awaitable[T]]) -> Callable[P, Coroutine[Any, Any, T]]:
    @wraps(method)
    async def guarded(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return await method(*args, **kwargs)
        except (GoogleAPICallError, GoogleAuthError, RetryError):
            raise Unavailable() from None
        except ValueError as exc:
            # The SDK wraps transaction retry exhaustion in ValueError.
            if isinstance(exc.__cause__, GoogleAPICallError):
                raise Unavailable() from None
            raise

    return guarded


class FirestoreRepository:
    backend_name = "firestore"

    def __init__(self, client: AsyncClient) -> None:
        self.client = client

    def _collection(self, user_id: str, name: str) -> AsyncCollectionReference:
        return self.client.collection("users").document(document_id(user_id)).collection(name)

    def _deletion(self, user_id: str):
        return self.client.collection("account_deletions").document(key_digest(user_id))

    @storage_errors
    async def check_active(self, user_id: str, transaction: AsyncTransaction | None = None) -> None:
        if (await self._deletion(user_id).get(transaction=transaction)).exists:
            raise NotFound()

    @storage_errors
    async def start_account_deletion(self, user_id: str, *, remove_sign_in: bool | None = None) -> None:
        now = utcnow()
        record = {
            "phase": "objects",
            "user_id": user_id,
            "started_at": now,
            "cleanup_after": now + timedelta(minutes=5),
            "remove_sign_in": remove_sign_in,
        }
        try:
            await self._deletion(user_id).create(record)
        except AlreadyExists:
            if remove_sign_in is not None:
                previous = await self.get_account_deletion(user_id)
                # The legacy collector wrote this marker after a prefix sweep alone.
                if previous == {"deleted": True}:
                    await self.replace_account_deletion(user_id, previous, record)

    @storage_errors
    async def list_due_account_deletions(self, now: datetime, *, limit: int) -> list[str]:
        query = (
            self.client.collection("account_deletions")
            .where(filter=FieldFilter("cleanup_after", "<=", now))
            .order_by("cleanup_after")
            .limit(limit)
        )
        return [row.to_dict()["user_id"] async for row in query.stream()]

    @storage_errors
    async def get_account_deletion(self, user_id: str) -> dict[str, Any] | None:
        return (await self._deletion(user_id).get()).to_dict()

    @storage_errors
    async def replace_account_deletion(self, user_id: str, previous: dict[str, Any], updated: dict[str, Any]) -> bool:
        ref = self._deletion(user_id)

        @async_transactional
        async def replace(tx: AsyncTransaction) -> bool:
            if (await ref.get(transaction=tx)).to_dict() != previous:
                return False
            tx.set(ref, updated)
            return True

        return await replace(self.client.transaction())

    async def mutate[T](self, user_id: str, operation: Callable[[AsyncTransaction], Awaitable[T]]) -> T:
        @async_transactional
        async def apply(tx: AsyncTransaction) -> T:
            await self.check_active(user_id, tx)
            return await operation(tx)

        key = (get_running_loop(), self.client.project, self.client._database, user_id)
        lock = _mutation_locks.get(key)
        if lock is None:
            lock = Lock()
            _mutation_locks[key] = lock
        async with lock:
            return await apply(self.client.transaction(max_attempts=10))

    async def _set(self, user_id: str, ref, data: dict[str, Any], *, mode: str = "set") -> None:
        async def apply(tx: AsyncTransaction) -> None:
            getattr(tx, mode)(ref, data)

        await self.mutate(user_id, apply)

    @storage_errors
    async def get_profile(self, user_id: str) -> WorkerProfile | None:
        snap = await self._collection(user_id, "profile").document("current").get()
        return WorkerProfile.model_validate(snap.to_dict()) if snap.exists else None

    async def _update_profile(
        self, user_id: str, update: Callable[[WorkerProfile], WorkerProfile], expected_version: int | None = None
    ) -> WorkerProfile:
        ref = self._collection(user_id, "profile").document("current")

        async def update_transaction(tx: AsyncTransaction) -> WorkerProfile:
            snap = await ref.get(transaction=tx)
            old = WorkerProfile.model_validate(snap.to_dict()) if snap.exists else WorkerProfile(user_id=user_id)
            if expected_version is not None and old.version != expected_version:
                raise Conflict()
            updated = with_version(update(old), old.version + 1)
            tx.set(ref, encode(updated))
            return updated

        return await self.mutate(user_id, update_transaction)

    @storage_errors
    async def upsert_profile(self, profile: WorkerProfile, *, expected_version: int | None) -> WorkerProfile:
        return await self._update_profile(profile.user_id, lambda _: profile, expected_version)

    @storage_errors
    async def patch_profile(self, user_id: str, patch: ProfilePatch) -> WorkerProfile:
        return await self._update_profile(user_id, lambda profile: with_patch(profile, patch))

    @storage_errors
    async def get_wage_by_key(self, user_id: str, idempotency_key: str) -> WageEntry | None:
        snap = await self._collection(user_id, "wages").document(key_digest(idempotency_key)).get()
        return WageEntry.model_validate(snap.to_dict()) if snap.exists else None

    @storage_errors
    async def create_wage_entry(self, entry: WageEntry) -> tuple[WageEntry, bool]:
        ref = self._collection(entry.user_id, "wages").document(key_digest(entry.idempotency_key))
        try:
            await self._set(entry.user_id, ref, encode(entry), mode="create")
        except AlreadyExists:
            return WageEntry.model_validate((await ref.get()).to_dict()), False
        return entry, True

    @storage_errors
    async def create_consented_wage_entry(self, entry: WageEntry) -> tuple[WageEntry, bool]:
        wage_ref = self._collection(entry.user_id, "wages").document(key_digest(entry.idempotency_key))
        profile_ref = self._collection(entry.user_id, "profile").document("current")

        async def create(tx: AsyncTransaction) -> tuple[WageEntry, bool]:
            existing = await wage_ref.get(transaction=tx)
            if existing.exists:
                return WageEntry.model_validate(existing.to_dict()), False
            snap = await profile_ref.get(transaction=tx)
            profile = WorkerProfile.model_validate(snap.to_dict()) if snap.exists else None
            if not allows(profile, Consent.WAGE_RECORDS):
                raise ConsentRequired()
            owner = entry.user_id
            employment_id = entry.employment_id
            if employment_id is None:
                pointer = self._collection(owner, "sync").document("employment-primary")
                primary = (await pointer.get(transaction=tx)).to_dict()
                employment_id = (
                    primary["employment_id"]
                    if primary is not None
                    else primary_employment_id(
                        [row.to_dict() async for row in self._collection(owner, "employment").stream(transaction=tx)],
                        owner,
                    )
                )
            deadline = self._collection(owner, "monitoring_deadlines").document(employment_id)
            if not (await deadline.get(transaction=tx)).exists:
                tx.set(
                    deadline,
                    {"user_id": owner, "employment_id": employment_id, "next_run_at": next_monitoring_run(utcnow())},
                )
            bound = entry.model_copy(update={"employment_id": employment_id})
            tx.create(wage_ref, encode(bound))
            return bound, True

        try:
            return await self.mutate(entry.user_id, create)
        except AlreadyExists:
            return WageEntry.model_validate((await wage_ref.get()).to_dict()), False

    @storage_errors
    async def list_wage_entries(
        self, user_id: str, *, start: date | None = None, end: date | None = None, limit: int = 100
    ) -> list[WageEntry]:
        return await self.list_wage_entries_page(user_id, start=start, end=end, limit=limit)

    @storage_errors
    async def list_wage_entries_page(
        self, user_id: str, *, start: date | None, end: date | None, limit: int, after: tuple[date, str] | None = None
    ) -> list[WageEntry]:
        collection = self._collection(user_id, "wages")
        doc_id = FieldPath.document_id()
        query = collection.order_by("work_date", direction="DESCENDING").order_by(doc_id, direction="DESCENDING")
        if start is not None:
            query = query.where(filter=FieldFilter("work_date", ">=", start.isoformat()))
        if end is not None:
            query = query.where(filter=FieldFilter("work_date", "<=", end.isoformat()))
        if after is not None:
            day, key = after
            query = query.start_after({"work_date": day.isoformat(), doc_id: collection.document(key)})
        return [
            wage_with_history_scope(WageEntry.model_validate(snap.to_dict()))
            async for snap in query.limit(limit).stream()
        ]

    @storage_errors
    async def get_wage_entry(self, user_id: str, entry_id: str) -> WageEntry | None:
        query = self._collection(user_id, "wages").where(filter=FieldFilter("entry_id", "==", entry_id))
        rows = await query.limit(1).get()
        if not rows:
            return None
        entry = WageEntry.model_validate(rows[0].to_dict())
        return wage_with_history_scope(entry) if entry.user_id == user_id else None

    @storage_errors
    async def save_confirmation(self, pending: PendingConfirmation) -> None:
        ref = self._collection(pending.user_id, "confirmations").document(document_id(pending.confirmation_id))

        async def save(tx: AsyncTransaction) -> None:
            profile_ref = self._collection(pending.user_id, "profile").document("current")
            snap = await profile_ref.get(transaction=tx)
            profile = WorkerProfile.model_validate(snap.to_dict()) if snap.exists else None
            check_pending(profile, pending)
            tx.create(ref, {**encode(pending), "submission_fingerprint": pending.submission_fingerprint})

        try:
            await self.mutate(pending.user_id, save)
        except AlreadyExists:
            raise Conflict() from None

    @storage_errors
    async def get_confirmation(self, user_id: str, confirmation_id: str) -> PendingConfirmation | None:
        snap = await self._collection(user_id, "confirmations").document(document_id(confirmation_id)).get()
        if not snap.exists:
            return None
        data = snap.to_dict()
        return PendingConfirmation.model_validate(
            {key: value for key, value in data.items() if key not in CONFIRMATION_JOURNAL_FIELDS}
        )

    @storage_errors
    async def can_resume_approval(self, user_id: str, confirmation_id: str, replay_key: str) -> bool:
        ref = self._collection(user_id, "confirmations").document(document_id(confirmation_id))
        data = (await ref.get()).to_dict()
        return data is not None and data.get("approved_operation") == replay_key

    @storage_errors
    async def resolve_confirmation(self, user_id: str, confirmation_id: str) -> bool:
        ref = self._collection(user_id, "confirmations").document(document_id(confirmation_id))

        async def resolve(tx: AsyncTransaction) -> tuple[bool, bool]:
            data = (await ref.get(transaction=tx)).to_dict()
            if data is None:
                return False, False
            journal = data.get("approved_operation")
            pending = PendingConfirmation.model_validate(
                {key: value for key, value in data.items() if key not in CONFIRMATION_JOURNAL_FIELDS}
            )
            key = journal_key(pending)
            if pending.resolved:
                return key is not None and key == journal, True
            if is_expired(pending.expires_at):
                return False, False
            tx.update(ref, {"resolved": True, "approved_operation": key})
            return True, False

        resolved, resumed = await self.mutate(user_id, resolve)
        if resolved:
            note_resolution(user_id, confirmation_id, resumed=resumed)
        return resolved

    @storage_errors
    async def get_session(self, user_id: str, session_id: str) -> dict[str, Any] | None:
        return (await self._collection(user_id, "sessions").document(document_id(session_id)).get()).to_dict()

    @storage_errors
    async def save_session(self, user_id: str, session_id: str, data: dict[str, Any]) -> None:
        await self._set(user_id, self._collection(user_id, "sessions").document(document_id(session_id)), encode(data))

    @storage_errors
    async def update_session(
        self,
        user_id: str,
        session_id: str,
        update: Callable[[dict[str, Any]], dict[str, Any]],
        *,
        without_history: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        ref = self._collection(user_id, "sessions").document(document_id(session_id))

        async def apply_update(tx: AsyncTransaction) -> None:
            data = (await ref.get(transaction=tx)).to_dict()
            if data is not None:
                transform = update
                if without_history is not None:
                    raw = (await self._collection(user_id, "profile").document("current").get(transaction=tx)).to_dict()
                    profile = WorkerProfile.model_validate(raw) if raw is not None else None
                    if not allows(profile, Consent.CONVERSATION_HISTORY):
                        transform = without_history
                tx.set(ref, encode(transform(data)))

        await self.mutate(user_id, apply_update)

    @storage_errors
    async def record_execution(self, user_id: str, record: dict[str, Any]) -> None:
        await self._set(
            user_id, self._collection(user_id, "executions").document(document_id(record["request_id"])), encode(record)
        )

    @storage_errors
    async def get_execution(self, user_id: str, request_id: str) -> dict[str, Any] | None:
        return (await self._collection(user_id, "executions").document(document_id(request_id)).get()).to_dict()

    @storage_errors
    async def get_replay(self, user_id: str, key: str) -> dict[str, Any] | None:
        return (await self._collection(user_id, "confirm_replays").document(key).get()).to_dict()

    @storage_errors
    async def claim_replay(self, user_id: str, key: str, fingerprint: str) -> bool:
        ref = self._collection(user_id, "confirm_replays").document(key)

        async def claim(tx: AsyncTransaction) -> bool:
            existing = (await ref.get(transaction=tx)).to_dict()
            now = utcnow()
            if existing is not None and (
                existing["fingerprint"] != fingerprint
                or "response" in existing
                or ("leased_until" in existing and existing["leased_until"] > now)
            ):
                return False
            tx.set(ref, {"fingerprint": fingerprint, "leased_until": now + timedelta(minutes=3)})
            return True

        return await self.mutate(user_id, claim)

    @storage_errors
    async def release_replay(self, user_id: str, key: str, fingerprint: str) -> None:
        await self._set(
            user_id, self._collection(user_id, "confirm_replays").document(key), {"fingerprint": fingerprint}
        )

    @storage_errors
    async def finish_replay(self, user_id: str, key: str, fingerprint: str, response: dict[str, Any]) -> None:
        await self._set(
            user_id,
            self._collection(user_id, "confirm_replays").document(key),
            {"fingerprint": fingerprint, "response": response},
            mode="update",
        )

    # ---- Phase 2: generic per-user documents (closed collection set) ----

    @storage_errors
    async def get_doc(self, user_id: str, collection: str, doc_id: str) -> dict[str, Any] | None:
        snap = await self._collection(user_id, checked(collection)).document(document_id(doc_id)).get()
        return snap.to_dict() if snap.exists else None

    @storage_errors
    async def put_doc(
        self, user_id: str, collection: str, doc_id: str, data: dict[str, Any], *, create_only: bool = False
    ) -> bool:
        ref = self._collection(user_id, checked(collection)).document(document_id(doc_id))
        if not create_only:
            await self._set(user_id, ref, encode(data))
            return True
        try:
            await self._set(user_id, ref, encode(data), mode="create")
        except AlreadyExists:
            return False
        return True

    @storage_errors
    async def list_docs(self, user_id: str, collection: str, *, limit: int = 50) -> list[dict[str, Any]]:
        query = self._collection(user_id, checked(collection)).limit(limit)
        return [snap.to_dict() async for snap in query.stream()]

    @storage_errors
    async def delete_doc(self, user_id: str, collection: str, doc_id: str) -> None:
        await self._collection(user_id, checked(collection)).document(document_id(doc_id)).delete()

    @storage_errors
    async def list_pending_confirmations(self, user_id: str) -> list[PendingConfirmation]:
        # Stored UTC datetimes are strings. Start at the current second and
        # check exact expiry in Python, including legacy UTC offset spellings.
        cutoff = utcnow().astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S")
        query = self._collection(user_id, "confirmations").where(filter=FieldFilter("expires_at", ">", cutoff))
        pending = []
        async for snap in query.stream():
            data = snap.to_dict()
            if data.get("resolved") or data.get("user_id") != user_id:
                continue
            item = PendingConfirmation.model_validate(data)
            if not is_expired(item.expires_at):
                pending.append(item)
                if len(pending) == 20:
                    break
        return pending

    @storage_errors
    async def export_user(self, user_id: str) -> dict[str, Any]:
        # The server read time pins every page and count to the same snapshot, including
        # exports made while another request is creating or deleting records.
        read_time = (await self._deletion(user_id).get()).read_time
        if read_time is None:
            raise Unavailable()
        out: dict[str, Any] = {}
        for name in EXPORTED_COLLECTIONS:
            collection = self._collection(user_id, name)
            counts = await collection.count().get(read_time=read_time)
            if len(counts) != 1 or len(counts[0]) != 1:
                raise Unavailable()
            expected = counts[0][0].value
            records = []
            page_query = collection.order_by(FieldPath.document_id()).limit(500)
            page = page_query
            while len(records) < expected:
                snapshots = await page.get(read_time=read_time)
                if not snapshots:
                    raise Unavailable()
                records.extend(snap.to_dict() for snap in snapshots)
                page = page_query.start_after(snapshots[-1])
            if len(records) != expected:
                raise Unavailable()
            out[name] = encode(export_records(name, records))
        return out

    @storage_errors
    async def list_user_collections(self, user_id: str) -> list[str]:
        root = self.client.collection("users").document(document_id(user_id))
        return sorted([collection.id async for collection in root.collections()])

    @storage_errors
    async def delete_user(self, user_id: str) -> list[str]:
        """Deletes users/{uid} and every subcollection (including any not yet known to this version)."""
        await self.start_account_deletion(user_id)
        root = self.client.collection("users").document(document_id(user_id))
        collections = [collection async for collection in root.collections()]
        for collection in collections:
            # Each acknowledged batch makes durable progress. A retry queries what remains.
            # The SDK's BulkWriter-based recursive_delete can return despite a failed delete.
            query = collection.recursive().select([FieldPath.document_id()]).limit(200)
            while snapshots := await query.get():
                batch = self.client.batch()
                for snap in snapshots:
                    batch.delete(snap.reference)
                await batch.commit()
        await root.delete()
        return sorted(collection.id for collection in collections)
