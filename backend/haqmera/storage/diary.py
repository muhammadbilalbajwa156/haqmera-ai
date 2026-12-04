"""Phase 3 persistence using the existing per-user collections."""

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from json import dumps
from typing import Any, Protocol
from uuid import uuid4
from zoneinfo import ZoneInfo

from google.cloud.firestore_v1 import AsyncTransaction, FieldFilter
from pydantic import BaseModel, ValidationError

from haqmera.core.interfaces import Repository
from haqmera.core.phase3 import DiaryStore
from haqmera.runtime.errors import Conflict, ConsentRequired, IdempotencyConflict, InvalidRequest, NotFound, Unavailable
from haqmera.schemas.assistant import Preferences
from haqmera.schemas.common import utcnow
from haqmera.schemas.diary import (
    PHASE3_SCHEMA_VERSION,
    Alert,
    AlertStatus,
    DiaryRecord,
    DiaryRecordInput,
    DiaryRecordPatch,
    EmploymentTerms,
    Evidence,
    MonitoringEvent,
    Notification,
    RecordKind,
    RecordRevision,
    RecordStatus,
    Reminder,
    ReportMeta,
)
from haqmera.schemas.domain import WageEntry, WorkerProfile
from haqmera.schemas.rights import EvidenceItem
from haqmera.security.consent import Consent, allows
from haqmera.storage.firestore import FirestoreRepository, storage_errors
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.records import (
    DEFAULT_EMPLOYMENT_ID,
    document_id,
    encode,
    key_digest,
    next_monitoring_run,
    primary_employment_id,
)

_PAKISTAN = ZoneInfo("Asia/Karachi")
_INPUT_FIELDS = set(DiaryRecordInput.model_fields)
_NATIVE_TIMES = {"created_at", "next_run_at", "collect_after", "leased_until"}
Data = dict[str, Any]
RecordPosition = tuple[date | None, datetime, str]


class VersionConflict(Conflict):
    def __init__(self, current: DiaryRecord) -> None:
        super().__init__()
        self.current = current


class RecordKeyConflict(IdempotencyConflict):
    def __init__(self, current: DiaryRecord | None) -> None:
        super().__init__()
        self.current = current


class _Transaction(Protocol):
    async def read(self, collection: str, key: str) -> Data | None: ...

    async def list(self, collection: str) -> list[Data]: ...

    async def find(self, collection: str, field: str, value: str) -> Data | None: ...

    def write(self, collection: str, key: str, value: BaseModel | Data) -> None: ...

    def delete(self, collection: str, key: str) -> None: ...


def _encode_document(uid: str, collection: str, value: BaseModel | Data) -> Data:
    data = encode(value)
    if collection == "sync":
        data.setdefault("user_id", uid)
        data.setdefault("schema_version", PHASE3_SCHEMA_VERSION)
        data.setdefault("created_at", utcnow().isoformat())
    return data


class _LocalTransaction:
    def __init__(self, repo: LocalDevRepository, uid: str) -> None:
        self.repo = repo
        self.uid = uid
        self.writes: dict[tuple[str, str], Data | None] = {}

    async def read(self, collection: str, key: str) -> Data | None:
        if (collection, key) in self.writes:
            return self.writes[collection, key]
        return self.repo._read(self.uid, collection, key)

    def write(self, collection: str, key: str, value: BaseModel | Data) -> None:
        self.writes[collection, key] = _encode_document(self.uid, collection, value)

    async def list(self, collection: str) -> list[Data]:
        return list(self.repo._users.get(self.uid, {}).get(collection, {}).values())

    async def find(self, collection: str, field: str, value: str) -> Data | None:
        return next((row for row in await self.list(collection) if row.get(field) == value), None)

    def delete(self, collection: str, key: str) -> None:
        self.writes[collection, key] = None

    def commit(self) -> None:
        if not self.writes:
            return
        users = self.repo._users
        previous = users.get(self.uid)
        updated = dict(previous or {})
        for collection in {name for name, _ in self.writes}:
            updated[collection] = dict(updated.get(collection, {}))
        for (collection, key), value in self.writes.items():
            if value is None:
                updated[collection].pop(key, None)
            else:
                updated[collection][key] = value
        users[self.uid] = updated
        try:
            self.repo._flush()
        except OSError:
            if previous is None:
                del users[self.uid]
            else:
                users[self.uid] = previous
            raise Unavailable() from None


class _FirestoreTransaction:
    def __init__(self, repo: FirestoreRepository, uid: str, transaction: AsyncTransaction) -> None:
        self.repo = repo
        self.uid = uid
        self.transaction = transaction
        self.writes: dict[tuple[str, str], Data | None] = {}

    async def read(self, collection: str, key: str) -> Data | None:
        if (collection, key) in self.writes:
            return self.writes[collection, key]
        ref = self.repo._collection(self.uid, collection).document(key)
        snap = await ref.get(transaction=self.transaction)
        return snap.to_dict() if snap.exists else None

    def write(self, collection: str, key: str, value: BaseModel | Data) -> None:
        data = _encode_document(self.uid, collection, value)
        if isinstance(value, BaseModel):
            # Query timestamps are Firestore timestamps so ranges and ties are chronological.
            for field in _NATIVE_TIMES & type(value).model_fields.keys():
                data[field] = getattr(value, field)
        elif collection in {"monitoring_deadlines", "artifact_stages"}:
            for field in _NATIVE_TIMES & value.keys():
                data[field] = value[field]
        self.writes[collection, key] = data

    async def list(self, collection: str) -> list[Data]:
        query = self.repo._collection(self.uid, collection)
        return [snap.to_dict() async for snap in query.stream(transaction=self.transaction)]

    async def find(self, collection: str, field: str, value: str) -> Data | None:
        query = self.repo._collection(self.uid, collection).where(filter=FieldFilter(field, "==", value))
        rows = await query.limit(1).get(transaction=self.transaction)
        return rows[0].to_dict() if rows else None

    def delete(self, collection: str, key: str) -> None:
        self.writes[collection, key] = None

    def stage_writes(self) -> None:
        # Firestore requires all server reads to precede any transaction writes.
        for (collection, key), data in self.writes.items():
            ref = self.repo._collection(self.uid, collection).document(key)
            if data is None:
                self.transaction.delete(ref)
            else:
                self.transaction.set(ref, data)


def _timestamp(value: str | datetime) -> datetime:
    return datetime.fromisoformat(value) if isinstance(value, str) else value


def _sort_date(record: DiaryRecord) -> date:
    return record.work_date or record.payment_date or date.min


def record_position(record: DiaryRecord) -> RecordPosition:
    return record.work_date or record.payment_date, record.created_at, record.record_id


def _ordered_position(position: RecordPosition) -> tuple[str, datetime, str]:
    day, created_at, record_id = position
    return day.isoformat() if day is not None else "", created_at, record_id


def _record_order(record: DiaryRecord) -> tuple[str, datetime, str]:
    return _ordered_position(record_position(record))


def _record_payload(record: DiaryRecord) -> Data:
    return record.model_dump(include=_INPUT_FIELDS)


def _normalize_payment_date(record: DiaryRecord) -> DiaryRecord:
    if record.kind in {RecordKind.PAYMENT, RecordKind.ADVANCE} and record.payment_date is None:
        return record.model_copy(
            update={"payment_date": record.work_date or record.created_at.astimezone(_PAKISTAN).date()}
        )
    return record


def _next_alert_timestamp(previous: Alert) -> datetime:
    return max(utcnow(), previous.updated_at + timedelta(microseconds=1))


def _fingerprint(model: BaseModel, **extra: object) -> str:
    # Decimal equality is numeric, including when clients submit different trailing zeroes.
    data = model.model_dump()
    for field, value in data.items():
        if isinstance(value, Decimal):
            data[field] = value.normalize()
    return key_digest(dumps(encode({**data, **extra}), sort_keys=True, ensure_ascii=False))


class DiaryRepository:
    def __init__(self, repo: Repository, *, enforce_wage_consent: bool = False) -> None:
        self.repo = repo
        self.enforce_wage_consent = enforce_wage_consent

    @storage_errors
    async def _atomic[T](self, uid: str, operation: Callable[[_Transaction], Awaitable[T]]) -> T:
        if isinstance(self.repo, FirestoreRepository):
            repo = self.repo

            async def apply(transaction: AsyncTransaction) -> T:
                firestore = _FirestoreTransaction(repo, uid, transaction)
                result = await operation(firestore)
                firestore.stage_writes()
                return result

            return await repo.mutate(uid, apply)
        if isinstance(self.repo, LocalDevRepository):
            async with self.repo._lock:
                self.repo._check_active(uid)
                local = _LocalTransaction(self.repo, uid)
                result = await operation(local)
                local.commit()
                return result
        raise TypeError("Diary persistence requires a Firestore or local development repository.")

    @staticmethod
    async def require_writable_job(tx: _Transaction, employment_id: str) -> None:
        if (
            await tx.read("archived_employment", employment_id) is not None
            or await tx.read("sync", f"removed-employment-{employment_id}") is not None
        ):
            raise NotFound()

    async def _consent(self, tx: _Transaction) -> None:
        if self.enforce_wage_consent:
            if await tx.read("sync", "account-deletion") is not None:
                raise ConsentRequired()
            data = await tx.read("profile", "current")
            if not allows(WorkerProfile.model_validate(data) if data else None, Consent.WAGE_RECORDS):
                raise ConsentRequired()

    @staticmethod
    async def _evidence_links(
        tx: _Transaction, user_id: str, record_id: str, previous: list[str], updated: list[str]
    ) -> list[Evidence | EvidenceItem]:
        before, after = set(previous), set(updated)
        changes = []
        for evidence_id in sorted(before ^ after):
            if (
                len(evidence_id) not in range(8, 65)
                or not evidence_id.isascii()
                or not all(character.isalnum() or character in "_-" for character in evidence_id)
            ):
                raise NotFound()
            data = await tx.read("evidence", evidence_id)
            adding = evidence_id in after
            if data is None or data.get("user_id") != user_id or data.get("status") == "deleted":
                if adding:
                    raise NotFound()
                continue
            item = Evidence.model_validate(data) if "kind" in data else EvidenceItem.model_validate(data)
            links = [link for link in item.linked_record_ids if link != record_id]
            if adding:
                if len(links) >= 50:
                    raise InvalidRequest()
                links.append(record_id)
            changes.append(item.model_copy(update={"linked_record_ids": links}))
        return changes

    @staticmethod
    async def _check_wage_link(tx: _Transaction, record: DiaryRecord) -> None:
        if record.linked_wage_entry_id is None:
            return
        row = await tx.find("wages", "entry_id", record.linked_wage_entry_id)
        if row is None or row.get("user_id") != record.user_id:
            raise NotFound()
        wage = WageEntry.model_validate(row)
        if (wage.employment_id or DEFAULT_EMPLOYMENT_ID) != record.employment_id:
            raise NotFound()
        cash = record.cash_received_pkr if record.cash_received_pkr is not None else record.amount_pkr
        if wage.work_date != record.payment_date or wage.amount_received_pkr != cash:
            raise InvalidRequest()

    async def _owned[T: BaseModel](self, model: type[T], uid: str, collection: str, key: str) -> T | None:
        data = await self.repo.get_doc(uid, collection, key)
        return model.model_validate(data) if data is not None else None

    async def _local_data(self, uid: str, collection: str) -> list[Data]:
        if not isinstance(self.repo, LocalDevRepository):
            raise TypeError("Local repository required.")
        async with self.repo._lock:
            return list(self.repo._users.get(uid, {}).get(collection, {}).values())

    @storage_errors
    async def list_terms(self, user_id: str, employment_id: str) -> list[EmploymentTerms]:
        if isinstance(self.repo, FirestoreRepository):
            query = self.repo._collection(user_id, "terms").where(
                filter=FieldFilter("employment_id", "==", employment_id)
            )
            data = [snap.to_dict() async for snap in query.order_by("effective_from").stream()]
        else:
            data = [row for row in await self._local_data(user_id, "terms") if row["employment_id"] == employment_id]
        return sorted(map(EmploymentTerms.model_validate, data), key=lambda term: term.effective_from)

    async def add_terms(self, terms: EmploymentTerms) -> EmploymentTerms:
        async def apply(tx: _Transaction) -> EmploymentTerms:
            await self._consent(tx)
            await self.require_writable_job(tx, terms.employment_id)
            return await self.stage_terms(tx, terms)

        return await self._atomic(terms.user_id, apply)

    async def stage_terms(self, tx: _Transaction, terms: EmploymentTerms) -> EmploymentTerms:
        head_key = f"terms-{terms.employment_id}"
        head = await tx.read("sync", head_key)
        existing = await tx.read("terms", terms.terms_id)
        if existing is not None:
            old = EmploymentTerms.model_validate(existing)
            excluded = {"created_at", "effective_to"}
            if old.model_dump(exclude=excluded) != terms.model_dump(exclude=excluded):
                raise IdempotencyConflict()
            return old
        if head is not None:
            previous = EmploymentTerms.model_validate(await tx.read("terms", head["terms_id"]))
            if terms.effective_from <= previous.effective_from:
                raise Conflict()
            if previous.effective_to is None:
                tx.write("terms", previous.terms_id, previous.model_copy(update={"effective_to": terms.effective_from}))
            elif previous.effective_to > terms.effective_from:
                raise Conflict()
        tx.write("terms", terms.terms_id, terms)
        if head is not None:
            tx.write("sync", f"term-parent-{terms.terms_id}", head)
        tx.write("sync", head_key, {"terms_id": terms.terms_id})
        await self.stage_monitoring(tx, terms.user_id, terms.employment_id)
        return terms

    @staticmethod
    async def _terms_at(tx: _Transaction, record: DiaryRecord) -> str | None:
        day = record.work_date or record.payment_date
        if day is None:
            return None
        index = await tx.read("sync", f"terms-{record.employment_id}")
        while index is not None:
            term = EmploymentTerms.model_validate(await tx.read("terms", index["terms_id"]))
            if term.effective_from <= day:
                return term.terms_id if term.effective_to is None or day < term.effective_to else None
            index = await tx.read("sync", f"term-parent-{term.terms_id}")
        return None

    async def create_record(self, record: DiaryRecord, *, bind_primary: bool = False) -> tuple[DiaryRecord, bool]:
        return await self._create_record(record, require_same_record_id=False, bind_primary=bind_primary)

    async def create_records(self, records: list[DiaryRecord]) -> list[tuple[DiaryRecord, bool]]:
        if not records:
            return []
        user_id = records[0].user_id
        if any(record.user_id != user_id for record in records):
            raise InvalidRequest()

        async def apply(tx: _Transaction) -> list[tuple[DiaryRecord, bool]]:
            await self._consent(tx)
            return [await self._stage_record(tx, record, require_same_record_id=False) for record in records]

        return await self._atomic(user_id, apply)

    async def create_sync_record(self, record: DiaryRecord, *, bind_primary: bool = False) -> tuple[DiaryRecord, bool]:
        return await self._create_record(record, require_same_record_id=True, bind_primary=bind_primary)

    async def _create_record(
        self, record: DiaryRecord, *, require_same_record_id: bool, bind_primary: bool = False
    ) -> tuple[DiaryRecord, bool]:
        async def apply(tx: _Transaction) -> tuple[DiaryRecord, bool]:
            await self._consent(tx)
            return await self._stage_record(
                tx, record, require_same_record_id=require_same_record_id, bind_primary=bind_primary
            )

        return await self._atomic(record.user_id, apply)

    async def _stage_record(
        self, tx: _Transaction, record: DiaryRecord, *, require_same_record_id: bool, bind_primary: bool = False
    ) -> tuple[DiaryRecord, bool]:
        digest = key_digest(record.idempotency_key)
        key_id = f"diary-key-{digest}"
        index_id = f"diary-id-{record.record_id}"
        mutation = await tx.read("sync", f"mutation-{digest}")
        by_key = await tx.read("sync", key_id)
        by_id = await tx.read("sync", index_id)
        if mutation is not None:
            raise RecordKeyConflict(None)
        if by_key or by_id:
            index = by_key or by_id
            stored = DiaryRecord.model_validate(await tx.read("diary", index["document_id"]))
            replay = record.model_copy(update={"employment_id": stored.employment_id}) if bind_primary else record
            fingerprint = _fingerprint(DiaryRecordInput.model_validate(_record_payload(replay)))
            if (
                (by_key and by_id and by_key["document_id"] != by_id["document_id"])
                or index["fingerprint"] != fingerprint
                or (require_same_record_id and stored.record_id != record.record_id)
            ):
                raise RecordKeyConflict(stored)
            if by_key is None:
                # A second key for the same client ID must also be reserved.
                tx.write("sync", key_id, index)
            return stored, False
        if bind_primary:
            pointer = await tx.read("sync", "employment-primary")
            job = (
                pointer["employment_id"]
                if pointer
                else primary_employment_id(await tx.list("employment"), record.user_id)
            )
            record = record.model_copy(update={"employment_id": job})
        fingerprint = _fingerprint(DiaryRecordInput.model_validate(_record_payload(record)))
        await self.require_writable_job(tx, record.employment_id)
        await self.stage_monitoring(tx, record.user_id, record.employment_id)
        links = await self._evidence_links(tx, record.user_id, record.record_id, [], record.evidence_ids)
        stored = _normalize_payment_date(record)
        await self._check_wage_link(tx, stored)
        if stored.terms_id is None:
            stored = stored.model_copy(update={"terms_id": await self._terms_at(tx, stored)})
        if not stored.history:
            stored = stored.model_copy(
                update={
                    "history": [RecordRevision(version=stored.version, changed_at=stored.created_at, change="created")]
                }
            )
        index = {"document_id": digest, "fingerprint": fingerprint}
        for item in links:
            tx.write("evidence", item.evidence_id, item)
        tx.write("diary", digest, stored)
        tx.write("sync", index_id, index)
        tx.write("sync", key_id, index)
        return stored, True

    async def get_record(self, user_id: str, record_id: str) -> DiaryRecord | None:
        index = await self.repo.get_doc(user_id, "sync", f"diary-id-{record_id}")
        return await self._owned(DiaryRecord, user_id, "diary", index["document_id"]) if index else None

    async def list_records(
        self,
        user_id: str,
        *,
        employment_id: str | None = None,
        start: date | None = None,
        end: date | None = None,
        kinds: set[RecordKind] | None = None,
        include_deleted: bool = False,
        limit: int = 500,
    ) -> list[DiaryRecord]:
        return await self.list_records_page(
            user_id,
            employment_id=employment_id,
            start=start,
            end=end,
            kinds=kinds,
            include_deleted=include_deleted,
            limit=limit,
        )

    @storage_errors
    async def list_records_page(
        self,
        user_id: str,
        *,
        employment_id: str | None = None,
        start: date | None = None,
        end: date | None = None,
        kinds: set[RecordKind] | None = None,
        include_deleted: bool = False,
        limit: int = 500,
        after: RecordPosition | None = None,
    ) -> list[DiaryRecord]:
        if limit <= 0 or kinds == set():
            return []
        if isinstance(self.repo, FirestoreRepository):
            query = self.repo._collection(user_id, "diary")
            if not include_deleted:
                query = query.where(filter=FieldFilter("status", "==", RecordStatus.ACTIVE.value))
            if employment_id is not None:
                query = query.where(filter=FieldFilter("employment_id", "==", employment_id))
            if kinds is not None:
                query = query.where(filter=FieldFilter("kind", "in", sorted(kinds)))

            async def by_date(base: Any, field: str) -> list[DiaryRecord]:
                if start is not None or end is not None or field == "work_date":
                    base = base.where(filter=FieldFilter(field, ">=", (start or date.min).isoformat()))
                if end is not None:
                    base = base.where(filter=FieldFilter(field, "<=", end.isoformat()))
                ordered = base.order_by(field).order_by("created_at").order_by("record_id").limit(limit)
                if after is not None:
                    day, created_at, record_id = after
                    if day is not None or (field == "payment_date" and start is None and end is None):
                        ordered = ordered.start_after(
                            {
                                field: day.isoformat() if day is not None else None,
                                "created_at": created_at,
                                "record_id": record_id,
                            }
                        )
                return [DiaryRecord.model_validate(snap.to_dict()) async for snap in ordered.stream()]

            dated = await by_date(query, "work_date")
            undated = await by_date(query.where(filter=FieldFilter("work_date", "==", None)), "payment_date")
            return sorted(dated + undated, key=_record_order)[:limit]
        rows = map(DiaryRecord.model_validate, await self._local_data(user_id, "diary"))
        return sorted(
            (
                record
                for record in rows
                if (include_deleted or record.status == RecordStatus.ACTIVE)
                and (employment_id is None or record.employment_id == employment_id)
                and (kinds is None or record.kind in kinds)
                and (start is None or _sort_date(record) >= start)
                and (end is None or _sort_date(record) <= end)
                and (after is None or _record_order(record) > _ordered_position(after))
                and ((record.work_date or record.payment_date) is not None or (start is None and end is None))
            ),
            key=_record_order,
        )[:limit]

    @storage_errors
    async def list_allocatable_records(
        self,
        user_id: str,
        employment_id: str,
        start: date,
        end: date,
        *,
        limit: int,
        include_coverage: bool = True,
    ) -> list[DiaryRecord]:
        """Find financial records by receipt date or overlapping payment coverage."""
        if limit <= 0:
            return []
        receipt_kinds = (RecordKind.PAYMENT, RecordKind.ADVANCE)
        if isinstance(self.repo, FirestoreRepository):
            query = (
                self.repo._collection(user_id, "diary")
                .where(filter=FieldFilter("employment_id", "==", employment_id))
                .where(filter=FieldFilter("status", "==", RecordStatus.ACTIVE.value))
            )
            covered = (
                query.where(filter=FieldFilter("kind", "==", RecordKind.PAYMENT.value))
                .where(filter=FieldFilter("covers_from", "<=", end.isoformat()))
                .where(filter=FieldFilter("covers_to", ">=", start.isoformat()))
                .order_by("covers_from")
                .order_by("covers_to")
            )
            receipts = (
                query.where(filter=FieldFilter("kind", "in", [kind.value for kind in receipt_kinds]))
                .where(filter=FieldFilter("payment_date", ">=", start.isoformat()))
                .where(filter=FieldFilter("payment_date", "<=", end.isoformat()))
                .order_by("payment_date")
            )
            records = {}
            for query in (covered, receipts) if include_coverage else (receipts,):
                async for snap in query.limit(limit).stream():
                    record = DiaryRecord.model_validate(snap.to_dict())
                    records[record.record_id] = record
                    if len(records) >= limit:
                        return list(records.values())
            return list(records.values())
        rows = map(DiaryRecord.model_validate, await self._local_data(user_id, "diary"))
        return [
            record
            for record in rows
            if record.employment_id == employment_id
            and record.status == RecordStatus.ACTIVE
            and (
                (
                    include_coverage
                    and record.kind == RecordKind.PAYMENT
                    and record.covers_from is not None
                    and record.covers_to is not None
                    and record.covers_from <= end
                    and record.covers_to >= start
                )
                or (
                    record.kind in receipt_kinds
                    and record.payment_date is not None
                    and start <= record.payment_date <= end
                )
            )
        ][:limit]

    async def list_receipt_records(
        self, user_id: str, employment_id: str, day: date, *, limit: int
    ) -> list[DiaryRecord]:
        return await self.list_allocatable_records(
            user_id, employment_id, day, day, limit=limit, include_coverage=False
        )

    async def update_record(self, user_id: str, record_id: str, patch: DiaryRecordPatch) -> DiaryRecord:
        record, _ = await self.mutate_record(user_id, record_id, patch, delete=False)
        return record

    async def delete_record(self, user_id: str, record_id: str, base_version: int, reason: str | None) -> DiaryRecord:
        patch = DiaryRecordPatch(base_version=base_version, reason=reason)
        record, _ = await self.mutate_record(user_id, record_id, patch, delete=True)
        return record

    async def mutate_record(
        self,
        user_id: str,
        record_id: str,
        patch: DiaryRecordPatch,
        *,
        delete: bool,
        idempotency_key: str | None = None,
    ) -> tuple[DiaryRecord, bool]:
        # Include presence of each field because an explicit null clears an optional field.
        fingerprint = _fingerprint(patch, record_id=record_id, delete=delete, fields=sorted(patch.model_fields_set))
        digest = key_digest(idempotency_key) if idempotency_key is not None else None

        async def apply(tx: _Transaction) -> tuple[DiaryRecord, bool]:
            await self._consent(tx)
            index = await tx.read("sync", f"diary-id-{record_id}")
            if index is None:
                raise NotFound()
            document_id = index["document_id"]
            current = DiaryRecord.model_validate(await tx.read("diary", document_id))
            if digest is not None:
                if await tx.read("sync", f"diary-key-{digest}") is not None:
                    raise RecordKeyConflict(current)
                replay = await tx.read("sync", f"mutation-{digest}")
                if replay is not None:
                    if replay["fingerprint"] != fingerprint:
                        raise RecordKeyConflict(current)
                    return current, False
            if current.version != patch.base_version or current.status == RecordStatus.DELETED:
                raise VersionConflict(current)
            change = patch.model_dump(exclude_unset=True, exclude={"base_version", "reason"})
            now = utcnow()
            revision = RecordRevision(
                version=current.version + 1,
                changed_at=now,
                change="deleted" if delete else "updated",
                previous=current.model_dump(mode="json", include=_INPUT_FIELDS | {"status", "terms_id"}),
                reason=patch.reason,
            )
            history = [*current.history, revision]
            if len(history) > 50:
                # The first correction retains the originally submitted fields.
                history = [*history[:2], *history[-48:]]
            try:
                record = DiaryRecord.model_validate(
                    {
                        **current.model_dump(),
                        **change,
                        "status": RecordStatus.DELETED if delete else RecordStatus.ACTIVE,
                        "version": revision.version,
                        "history": history,
                        "updated_at": now,
                    }
                )
            except ValidationError:
                raise InvalidRequest() from None
            if (
                {"hours_worked", "overtime_hours"} & change.keys()
                and record.hours_worked is not None
                and record.overtime_hours is not None
                and record.overtime_hours > record.hours_worked
            ):
                raise InvalidRequest()
            record = _normalize_payment_date(record)
            if not delete and {
                "work_date",
                "payment_date",
                "amount_pkr",
                "cash_received_pkr",
                "linked_wage_entry_id",
            } & (change.keys()):
                await self._check_wage_link(tx, record)
            if not delete and ("work_date" in change or "payment_date" in change):
                # A corrected date must not keep an unrelated historical terms reference.
                record = record.model_copy(update={"terms_id": await self._terms_at(tx, record)})
            links = await self._evidence_links(
                tx, user_id, record_id, current.evidence_ids, [] if delete else record.evidence_ids
            )
            await self.stage_monitoring(tx, user_id, record.employment_id, now, reschedule=True)
            for item in links:
                tx.write("evidence", item.evidence_id, item)
            tx.write("diary", document_id, record)
            if digest is not None:
                tx.write("sync", f"mutation-{digest}", {"fingerprint": fingerprint, "record_id": record_id})
            return record, True

        return await self._atomic(user_id, apply)

    async def upsert_alert(self, alert: Alert) -> tuple[Alert, bool]:
        index_id = f"alert-{key_digest(alert.dedupe_key)}"

        async def apply(tx: _Transaction) -> tuple[Alert, bool]:
            index = await tx.read("sync", index_id)
            if index is None:
                if await tx.read("alerts", alert.alert_id) is not None:
                    raise Conflict()
                await self._stage_alert_notification(tx, alert)
                tx.write("alerts", alert.alert_id, alert)
                tx.write("sync", index_id, {"alert_id": alert.alert_id})
                return alert, True
            old = Alert.model_validate(await tx.read("alerts", index["alert_id"]))
            changed = (old.amount_pkr, old.period_start, old.period_end) != (
                alert.amount_pkr,
                alert.period_start,
                alert.period_end,
            )
            status = AlertStatus.ACTIVE if changed or old.status == AlertStatus.RESOLVED else old.status
            updated = alert.model_copy(
                update={
                    "alert_id": old.alert_id,
                    "status": status,
                    "created_at": old.created_at,
                    "updated_at": _next_alert_timestamp(old),
                }
            )
            if status == AlertStatus.ACTIVE:
                await self._stage_alert_notification(tx, updated)
            tx.write("alerts", old.alert_id, updated)
            return updated, False

        return await self._atomic(alert.user_id, apply)

    async def _stage_alert_notification(self, tx: _Transaction, alert: Alert) -> None:
        key = f"alert:{alert.alert_id}"
        digest = key_digest(key)
        if await tx.read("notifications", digest) is not None:
            return
        prefs = await tx.read("preferences", "current")
        if prefs is not None and Preferences.model_validate(prefs).quiet_mode:
            return
        if self.enforce_wage_consent:
            profile = await tx.read("profile", "current")
            if not allows(WorkerProfile.model_validate(profile) if profile else None, Consent.WAGE_RECORDS):
                return
        tx.write(
            "notifications",
            digest,
            Notification(
                notification_id=key_digest(f"{alert.user_id}:{key}"),
                user_id=alert.user_id,
                source="alert",
                source_id=alert.alert_id,
                delivery_key=key,
                message_key=alert.message_key,
                created_at=alert.updated_at,
            ),
        )

    @storage_errors
    async def _recent[T: BaseModel](
        self, model: type[T], uid: str, collection: str, limit: int, *, field: str = "", values: list[Any] | None = None
    ) -> list[T]:
        if limit <= 0 or values == []:
            return []
        if isinstance(self.repo, FirestoreRepository):
            query = self.repo._collection(uid, collection)
            if values is not None:
                query = query.where(filter=FieldFilter(field, "in", values))
            return [
                model.model_validate(snap.to_dict())
                async for snap in query.order_by("created_at", direction="DESCENDING").limit(limit).stream()
            ]
        rows = (row for row in await self._local_data(uid, collection) if values is None or row[field] in values)
        return [
            model.model_validate(row) for row in sorted(rows, key=lambda row: row["created_at"], reverse=True)[:limit]
        ]

    async def list_alerts(
        self, user_id: str, *, statuses: set[AlertStatus] | None = None, limit: int = 50
    ) -> list[Alert]:
        return await self._recent(
            Alert, user_id, "alerts", limit, field="status", values=sorted(statuses) if statuses is not None else None
        )

    async def get_alert(self, user_id: str, alert_id: str) -> Alert | None:
        return await self._owned(Alert, user_id, "alerts", alert_id)

    async def set_alert_status(self, user_id: str, alert_id: str, status: AlertStatus) -> Alert:
        async def apply(tx: _Transaction) -> Alert:
            if status in {AlertStatus.READ, AlertStatus.DISMISSED}:
                await self._consent(tx)
            data = await tx.read("alerts", alert_id)
            if data is None:
                raise NotFound()
            old = Alert.model_validate(data)
            if (
                status == old.status
                or old.status == AlertStatus.RESOLVED
                or (old.status == AlertStatus.DISMISSED and status == AlertStatus.READ)
            ):
                return old
            updated = old.model_copy(update={"status": status, "updated_at": _next_alert_timestamp(old)})
            tx.write("alerts", alert_id, updated)
            return updated

        return await self._atomic(user_id, apply)

    async def resolve_alert_if_unchanged(self, user_id: str, alert_id: str, expected_updated_at: datetime) -> bool:
        async def apply(tx: _Transaction) -> bool:
            data = await tx.read("alerts", alert_id)
            if data is None:
                return False
            old = Alert.model_validate(data)
            if old.updated_at != expected_updated_at or old.status == AlertStatus.RESOLVED:
                return False
            updated = old.model_copy(update={"status": AlertStatus.RESOLVED, "updated_at": _next_alert_timestamp(old)})
            tx.write("alerts", alert_id, updated)
            return True

        return await self._atomic(user_id, apply)

    async def record_monitoring(self, event: MonitoringEvent) -> None:
        await self.repo.put_doc(event.user_id, "monitoring", event.event_id, encode(event))

    @storage_errors
    async def list_reminders(self, user_id: str) -> list[Reminder]:
        if isinstance(self.repo, FirestoreRepository):
            data = [snap.to_dict() async for snap in self.repo._collection(user_id, "reminders").stream()]
        else:
            data = await self._local_data(user_id, "reminders")
        return sorted(map(Reminder.model_validate, data), key=lambda reminder: reminder.next_run_at)

    async def put_reminder(self, reminder: Reminder) -> Reminder:
        async def apply(tx: _Transaction) -> Reminder:
            await self._consent(tx)
            tx.write("reminders", reminder.reminder_id, reminder)
            return reminder

        return await self._atomic(reminder.user_id, apply)

    async def create_reminder_if_absent(self, reminder: Reminder) -> bool:
        async def apply(tx: _Transaction) -> bool:
            await self._consent(tx)
            if await tx.read("reminders", reminder.reminder_id) is not None:
                return False
            tx.write("reminders", reminder.reminder_id, reminder)
            return True

        return await self._atomic(reminder.user_id, apply)

    async def save_reminder(
        self, reminder: Reminder, *, previous: Reminder | None = None, fingerprint: str | None = None
    ) -> Reminder:
        async def apply(tx: _Transaction) -> Reminder:
            await self._consent(tx)
            data = await tx.read("reminders", reminder.reminder_id)
            stored = Reminder.model_validate(data) if data else None
            key = f"reminder-{reminder.reminder_id}"
            if previous is not None:
                if stored is None:
                    raise NotFound()
                if stored != previous:
                    raise Conflict()
            elif stored is not None:
                replay = await tx.read("sync", key)
                if replay is None or replay["fingerprint"] != fingerprint:
                    raise IdempotencyConflict()
                return stored
            tx.write("reminders", reminder.reminder_id, reminder)
            if fingerprint is not None:
                tx.write("sync", key, {"fingerprint": fingerprint})
            return reminder

        return await self._atomic(reminder.user_id, apply)

    async def get_reminder(self, user_id: str, reminder_id: str) -> Reminder | None:
        return await self._owned(Reminder, user_id, "reminders", reminder_id)

    @storage_errors
    async def list_due_reminders(self, now_utc: datetime, *, limit: int = 200) -> list[Reminder]:
        if limit <= 0:
            return []
        if isinstance(self.repo, FirestoreRepository):
            query = (
                self.repo.client.collection_group("reminders")
                .where(filter=FieldFilter("enabled", "==", True))
                .where(filter=FieldFilter("next_run_at", "<=", now_utc))
                .order_by("next_run_at")
                .limit(limit)
            )
            due = []
            async for snap in query.stream():
                reminder = Reminder.model_validate(snap.to_dict())
                expected = f"users/{document_id(reminder.user_id)}/reminders/{reminder.reminder_id}"
                if snap.reference.path == expected:
                    due.append(reminder)
            return due
        if not isinstance(self.repo, LocalDevRepository):
            raise TypeError("Local repository required.")
        async with self.repo._lock:
            rows = [data for user in self.repo._users.values() for data in user.get("reminders", {}).values()]
        reminders = map(Reminder.model_validate, rows)
        due = [r for r in reminders if r.enabled and r.next_run_at <= now_utc]
        return sorted(due, key=lambda r: r.next_run_at)[:limit]

    async def claim_reminder_run(self, reminder: Reminder, delivery_key: str, next_run_at: datetime) -> bool:
        return await self._advance_reminder(reminder, delivery_key, next_run_at, None)

    async def claim_and_notify(
        self, reminder: Reminder, delivery_key: str, next_run_at: datetime, notification: Notification
    ) -> bool:
        if (notification.user_id, notification.source, notification.source_id, notification.delivery_key) != (
            reminder.user_id,
            "reminder",
            reminder.reminder_id,
            delivery_key,
        ):
            raise InvalidRequest()
        return await self._advance_reminder(reminder, delivery_key, next_run_at, notification)

    async def _advance_reminder(
        self, reminder: Reminder, delivery_key: str, next_run_at: datetime, notification: Notification | None
    ) -> bool:
        async def apply(tx: _Transaction) -> bool:
            data = await tx.read("reminders", reminder.reminder_id)
            if data is None:
                return False
            stored = Reminder.model_validate(data)
            if not stored.enabled or stored != reminder:
                return False
            if next_run_at <= stored.next_run_at:
                raise InvalidRequest()
            now = datetime.now(UTC)
            if stored.last_delivery_key == delivery_key:
                # A worker may move a reminder to later on an occurrence already delivered.
                # Advance that schedule without delivering the same occurrence again.
                tx.write(
                    "reminders",
                    stored.reminder_id,
                    stored.model_copy(update={"next_run_at": next_run_at, "updated_at": now}),
                )
                return False
            updated = stored.model_copy(
                update={
                    "last_delivery_key": delivery_key,
                    "last_run_at": now,
                    "next_run_at": next_run_at,
                    "updated_at": now,
                }
            )
            delivery = notification
            if delivery is not None:
                prefs = await tx.read("preferences", "current")
                if prefs is not None and Preferences.model_validate(prefs).quiet_mode:
                    delivery = None
                if self.enforce_wage_consent:
                    profile = await tx.read("profile", "current")
                    if not allows(WorkerProfile.model_validate(profile) if profile else None, Consent.WAGE_RECORDS):
                        delivery = None
            key = key_digest(delivery_key)
            already_notified = delivery is not None and await tx.read("notifications", key) is not None
            tx.write("reminders", stored.reminder_id, updated)
            if delivery is not None and not already_notified:
                tx.write("notifications", key, delivery)
            return notification is None or (delivery is not None and not already_notified)

        return await self._atomic(reminder.user_id, apply)

    async def add_notification(self, notification: Notification) -> bool:
        key = key_digest(notification.delivery_key)

        async def apply(tx: _Transaction) -> bool:
            if await tx.read("notifications", key) is not None:
                return False
            tx.write("notifications", key, notification)
            return True

        return await self._atomic(notification.user_id, apply)

    async def list_notifications(
        self, user_id: str, *, unread_only: bool = False, limit: int = 50
    ) -> list[Notification]:
        return await self._recent(
            Notification, user_id, "notifications", limit, field="read", values=[False] if unread_only else None
        )

    async def read_notification(self, user_id: str, notification_id: str) -> Notification:
        async def apply(tx: _Transaction) -> Notification:
            data = await tx.find("notifications", "notification_id", notification_id)
            if data is None or data.get("user_id") != user_id:
                raise NotFound()
            notification = Notification.model_validate(data)
            if not notification.read:
                notification = notification.model_copy(update={"read": True})
                tx.write("notifications", key_digest(notification.delivery_key), notification)
            return notification

        return await self._atomic(user_id, apply)

    async def put_evidence(self, evidence: Evidence) -> None:
        await self.repo.put_doc(evidence.user_id, "evidence", evidence.evidence_id, encode(evidence))

    async def get_evidence(self, user_id: str, evidence_id: str) -> Evidence | None:
        return await self._owned(Evidence, user_id, "evidence", evidence_id)

    async def put_report(self, meta: ReportMeta) -> None:
        await self.repo.put_doc(meta.user_id, "reports", meta.report_id, encode(meta))

    async def get_report(self, user_id: str, report_id: str) -> ReportMeta | None:
        return await self._owned(ReportMeta, user_id, "reports", report_id)

    @storage_errors
    async def list_reports(self, user_id: str, *, limit: int, after: str | None = None) -> list[ReportMeta]:
        if isinstance(self.repo, FirestoreRepository):
            collection = self.repo._collection(user_id, "reports")
            query = collection.order_by("created_at", direction="DESCENDING").order_by(
                "__name__", direction="DESCENDING"
            )
            if after is not None:
                cursor = await collection.document(document_id(after)).get()
                if not cursor.exists:
                    raise NotFound()
                query = query.start_after(cursor)
            return [ReportMeta.model_validate(item.to_dict()) async for item in query.limit(limit).stream()]
        rows = list(map(ReportMeta.model_validate, await self._local_data(user_id, "reports")))
        rows.sort(key=lambda item: (item.created_at, item.report_id), reverse=True)
        if after is None:
            return rows[:limit]
        for index, item in enumerate(rows):
            if item.report_id == after:
                return rows[index + 1 : index + 1 + limit]
        raise NotFound()

    async def register_evidence(self, evidence: Evidence, key: str) -> Evidence:
        replay_id = f"evidence-{key_digest(key)}"

        async def apply(tx: _Transaction) -> Evidence:
            await self._consent(tx)
            replay = await tx.read("sync", replay_id)
            data = await tx.read("evidence", evidence.evidence_id)
            if replay is not None and (replay["sha256"], replay["kind"]) != (evidence.sha256, evidence.kind):
                raise IdempotencyConflict()
            if data is None:
                tx.write("evidence", evidence.evidence_id, evidence)
            if replay is None:
                tx.write("sync", replay_id, {"sha256": evidence.sha256, "kind": evidence.kind.value})
            return Evidence.model_validate(data) if data is not None else evidence

        return await self._atomic(evidence.user_id, apply)

    async def register_report(self, meta: ReportMeta, fingerprint: str) -> ReportMeta:
        replay_id = f"report-{meta.report_id}"

        async def apply(tx: _Transaction) -> ReportMeta:
            await self._consent(tx)
            data = await tx.read("reports", meta.report_id)
            replay = await tx.read("sync", replay_id)
            if data is not None:
                if replay is None or replay["fingerprint"] != fingerprint:
                    raise IdempotencyConflict()
                return ReportMeta.model_validate(data)
            tx.write("reports", meta.report_id, meta)
            tx.write("sync", replay_id, {"fingerprint": fingerprint})
            return meta

        return await self._atomic(meta.user_id, apply)

    @storage_errors
    async def list_wages_for_job_review(
        self, uid: str, *, after: str | None, limit: int
    ) -> tuple[list[WageEntry], str | None]:
        if isinstance(self.repo, FirestoreRepository):
            collection = self.repo._collection(uid, "wages")
            query = collection.order_by("__name__")
            if after is not None:
                query = query.start_after({"__name__": collection.document(after)})
            rows = [(snap.id, snap.to_dict()) async for snap in query.limit(limit + 1).stream()]
        else:
            assert isinstance(self.repo, LocalDevRepository)
            async with self.repo._lock:
                items = self.repo._users.get(uid, {}).get("wages", {})
                keys = sorted(key for key in items if after is None or key > after)[: limit + 1]
                rows = [(key, items[key]) for key in keys]
        cursor = rows[limit - 1][0] if len(rows) > limit else None
        return [
            WageEntry.model_validate(row)
            for _, row in rows[:limit]
            if row.get("employment_id") is None and row.get("user_id") == uid
        ], cursor

    async def backfill_wage_jobs(self, uid: str, assignments: dict[str, str]) -> list[WageEntry]:
        async def apply(tx: _Transaction) -> list[WageEntry]:
            await self._consent(tx)
            updated = []
            for entry_id, employment_id in assignments.items():
                active = await tx.read("employment", employment_id)
                job = active or await tx.read("archived_employment", employment_id)
                if job is None or job.get("user_id") != uid:
                    raise NotFound()
                row = await tx.read("wages", entry_id)
                if row is None:
                    # Earlier imports could preserve an entry ID differing from the document's key digest.
                    row = await tx.find("wages", "entry_id", entry_id)
                if row is None or row.get("user_id") != uid or row.get("entry_id") != entry_id:
                    raise NotFound()
                entry = WageEntry.model_validate(row)
                if entry.employment_id is not None and entry.employment_id != employment_id:
                    raise Conflict()
                if entry.employment_id is None:
                    entry = entry.model_copy(update={"employment_id": employment_id})
                    tx.write("wages", key_digest(entry.idempotency_key), entry)
                    if active is not None:
                        await self.stage_monitoring(tx, uid, employment_id)
                updated.append(entry)
            return updated

        return await self._atomic(uid, apply)

    async def claim_artifact(
        self, user_id: str, collection: str, artifact_id: str, path: str, meta: BaseModel
    ) -> tuple[str, Data]:
        now = utcnow()
        lease = uuid4().hex
        stage_id = key_digest(path)

        async def apply(tx: _Transaction) -> tuple[str, Data]:
            await self._consent(tx)
            stage = await tx.read("artifact_stages", stage_id)
            if stage is not None and _timestamp(stage["leased_until"]) > now:
                raise Conflict()
            saved = stage["meta"] if stage is not None else encode(meta)
            tx.write(
                "artifact_stages",
                stage_id,
                {
                    "user_id": user_id,
                    "stage_id": stage_id,
                    "collection": collection,
                    "artifact_id": artifact_id,
                    "path": path,
                    "meta": saved,
                    "lease": lease,
                    "leased_until": now + timedelta(minutes=3),
                    "collect_after": now + timedelta(hours=1),
                },
            )
            return lease, saved

        return await self._atomic(user_id, apply)

    async def update_artifact(
        self, uid: str, path: str, lease: str, *, meta: BaseModel | None = None, finished: bool = False
    ) -> None:
        stage_id = key_digest(path)

        async def apply(tx: _Transaction) -> None:
            stage = await tx.read("artifact_stages", stage_id)
            if stage is None or stage.get("lease") != lease:
                raise Conflict()
            if finished:
                tx.delete("artifact_stages", stage_id)
            else:
                if meta is not None:
                    stage["meta"] = encode(meta)
                else:
                    stage["leased_until"] = utcnow()
                tx.write(
                    "artifact_stages",
                    stage_id,
                    {
                        **stage,
                        "leased_until": _timestamp(stage["leased_until"]),
                        "collect_after": _timestamp(stage["collect_after"]),
                    },
                )

        await self._atomic(uid, apply)

    async def claim_expired_artifact(self, uid: str, stage_id: str, now: datetime) -> tuple[str, str] | None:
        lease = uuid4().hex

        async def apply(tx: _Transaction) -> tuple[str, str] | None:
            stage = await tx.read("artifact_stages", stage_id)
            if stage is None or _timestamp(stage["collect_after"]) > now or _timestamp(stage["leased_until"]) > now:
                return None
            path = stage["path"]
            metadata = await tx.read(stage["collection"], stage["artifact_id"])
            if metadata is not None and metadata["storage_path"] == path:
                tx.delete("artifact_stages", stage_id)
                return None
            tx.write(
                "artifact_stages",
                stage_id,
                {
                    **stage,
                    "lease": lease,
                    "leased_until": now + timedelta(minutes=3),
                    "collect_after": _timestamp(stage["collect_after"]),
                },
            )
            return path, lease

        return await self._atomic(uid, apply)

    @storage_errors
    async def list_expired_artifacts(self, now: datetime, *, limit: int) -> list[tuple[str, str]]:
        rows = await self._list_due("artifact_stages", "collect_after", now, limit=limit)
        return [(row["user_id"], row["stage_id"]) for row in rows]

    @staticmethod
    async def stage_monitoring(
        tx: _Transaction,
        user_id: str,
        employment_id: str,
        due_at: datetime | None = None,
        *,
        reschedule: bool = False,
    ) -> None:
        row = await tx.read("monitoring_deadlines", employment_id)
        if row is None or (
            reschedule and due_at is not None and (row.get("lease") or _timestamp(row["next_run_at"]) > due_at)
        ):
            tx.write(
                "monitoring_deadlines",
                employment_id,
                {
                    "user_id": user_id,
                    "employment_id": employment_id,
                    "next_run_at": due_at or next_monitoring_run(utcnow()),
                },
            )

    async def seed_monitoring_job(self, user_id: str, employment_id: str, now: datetime) -> None:
        async def apply(tx: _Transaction) -> None:
            await self.require_writable_job(tx, employment_id)
            await self.stage_monitoring(tx, user_id, employment_id, now)

        await self._atomic(user_id, apply)

    async def _list_due(self, collection: str, field: str, now: datetime, *, limit: int) -> list[Data]:
        if isinstance(self.repo, FirestoreRepository):
            query = (
                self.repo.client.collection_group(collection)
                .where(filter=FieldFilter(field, "<=", now))
                .order_by(field)
                .limit(limit)
            )
            return [snap.to_dict() async for snap in query.stream()]
        assert isinstance(self.repo, LocalDevRepository)
        async with self.repo._lock:
            rows = [
                row
                for data in self.repo._users.values()
                for row in data.get(collection, {}).values()
                if _timestamp(row[field]) <= now
            ]
        return sorted(rows, key=lambda row: row[field])[:limit]

    @storage_errors
    async def list_due_monitoring(self, now: datetime, *, limit: int) -> list[tuple[str, str]]:
        rows = await self._list_due("monitoring_deadlines", "next_run_at", now, limit=limit)
        return [(row["user_id"], row["employment_id"]) for row in rows]

    async def claim_monitoring(self, uid: str, job: str, now: datetime) -> str | None:
        lease = uuid4().hex

        async def apply(tx: _Transaction) -> str | None:
            row = await tx.read("monitoring_deadlines", job)
            if row is None or _timestamp(row["next_run_at"]) > now:
                return None
            tx.write("monitoring_deadlines", job, {**row, "lease": lease, "next_run_at": now + timedelta(minutes=5)})
            return lease

        return await self._atomic(uid, apply)

    async def finish_monitoring(self, uid: str, job: str, lease: str, now: datetime) -> None:
        async def apply(tx: _Transaction) -> None:
            row = await tx.read("monitoring_deadlines", job)
            if row is not None and row.get("lease") == lease:
                tx.write(
                    "monitoring_deadlines",
                    job,
                    {
                        "user_id": uid,
                        "employment_id": job,
                        "next_run_at": next_monitoring_run(now),
                    },
                )

        await self._atomic(uid, apply)

    async def start_account_deletion(self, user_id: str) -> None:
        await self.repo.start_account_deletion(user_id)

    @storage_errors
    async def export_phase3(self, user_id: str, collections: tuple[str, ...]) -> dict[str, list[Data]]:
        if isinstance(self.repo, FirestoreRepository):
            return {
                collection: [
                    encode(snap.to_dict()) async for snap in self.repo._collection(user_id, collection).stream()
                ]
                for collection in collections
            }
        return {collection: await self._local_data(user_id, collection) for collection in collections}


def build_diary_store(repo: Repository, *, enforce_wage_consent: bool = False) -> DiaryStore:
    return DiaryRepository(getattr(repo, "diary_backend", repo), enforce_wage_consent=enforce_wage_consent)
