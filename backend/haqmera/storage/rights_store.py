"""Transactional Phase 4/5 persistence on the existing per-worker repositories."""

from datetime import datetime, timedelta
from typing import Any
from uuid import uuid4

from google.cloud.firestore_v1 import FieldFilter
from pydantic import BaseModel

from haqmera.complaints.service import handoff_approval
from haqmera.contracts.versioning import content_hash, select_version
from haqmera.core.interfaces import Repository
from haqmera.runtime.errors import Conflict, IdempotencyConflict, InvalidRequest, NotFound
from haqmera.schemas.common import utcnow
from haqmera.schemas.diary import Evidence, EvidenceKind, ReminderKind
from haqmera.schemas.rights import (
    COMPLAINT_HANDOFF_STATUSES,
    COMPLAINT_TRANSITIONS,
    SUBMITTED_COMPLAINT_STATUSES,
    AuditEvent,
    Case,
    CaseEvent,
    CaseExternalStatus,
    CaseInternalStatus,
    Complaint,
    ComplaintStatus,
    Contract,
    EmploymentAssessment,
    EvidenceAccess,
    EvidenceCategory,
    EvidenceExtraction,
    EvidenceItem,
    HandoffEvent,
    Investigation,
)
from haqmera.storage.diary import DiaryRepository, _Transaction
from haqmera.storage.firestore import FirestoreRepository, storage_errors
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.records import document_id, encode, key_digest

LEGACY_CATEGORIES = {
    EvidenceKind.SALARY_RECEIPT: EvidenceCategory.SALARY_RECEIPT,
    EvidenceKind.PAYMENT_SCREENSHOT: EvidenceCategory.BANK_TRANSFER,
    EvidenceKind.BANK_TRANSFER: EvidenceCategory.BANK_TRANSFER,
    EvidenceKind.EMPLOYMENT_AGREEMENT: EvidenceCategory.EMPLOYMENT_CONTRACT,
    EvidenceKind.PHOTO: EvidenceCategory.PHOTO,
}
ACTIVE_CASES = {CaseInternalStatus.OPEN, CaseInternalStatus.AWAITING_USER, CaseInternalStatus.WAITING_AUTHORITY}
RESOLVED_CASES = {CaseInternalStatus.RESOLVED, CaseInternalStatus.CLOSED}
_MAX_QUERY = 200

_EXTERNAL_TARGETS = {
    CaseExternalStatus.SUBMISSION_CONFIRMED: ComplaintStatus.SUBMISSION_CONFIRMED,
    CaseExternalStatus.REFERENCE_RECEIVED: ComplaintStatus.REFERENCE_RECEIVED,
    CaseExternalStatus.UNDER_REVIEW: ComplaintStatus.UNDER_REVIEW,
    CaseExternalStatus.RESOLVED: ComplaintStatus.RESOLVED,
}
_EXTERNAL_ORDER = tuple(CaseExternalStatus)


def evidence_from_record(row: dict[str, Any]) -> EvidenceItem:
    if "kind" not in row:
        return EvidenceItem.model_validate(row)
    old = Evidence.model_validate(row)
    return EvidenceItem(
        **old.model_dump(exclude={"kind", "extraction_status", "schema_version"}),
        category=LEGACY_CATEGORIES[old.kind],
    )


def approved_version(complaint: Complaint):
    approval = complaint.approval
    version = next((v for v in complaint.versions if v.version == complaint.current_version), None)
    if (
        complaint.status != ComplaintStatus.APPROVED
        or approval is None
        or version is None
        or (approval.version, approval.content_sha256) != (version.version, version.content_sha256)
    ):
        raise Conflict()
    return version


def _legacy_tombstone_id(evidence_id: str) -> str:
    return f"#legacy-evidence-deleted:{evidence_id}"


def case_id_for(complaint_id: str) -> str:
    return key_digest(f"case:{complaint_id}")


def evidence_access(user_id: str, evidence_id: str, action: str, request_id: str | None = None) -> EvidenceAccess:
    return EvidenceAccess(
        access_id=uuid4().hex, user_id=user_id, evidence_id=evidence_id, action=action, request_id=request_id
    )


def audit_event(user_id: str, action: str, kind: str, target_id: str, request_id: str | None = None) -> AuditEvent:
    return AuditEvent(
        audit_id=uuid4().hex,
        user_id=user_id,
        action=action,
        target_kind=kind,
        target_id=target_id,
        request_id=request_id,
    )


def _owned[T: BaseModel](model: type[T], row: dict | None, uid: str) -> T | None:
    return model.model_validate(row) if row is not None and row.get("user_id") == uid else None


class _NoActiveEvidence(NotFound):
    pass


class BackendRightsStore:
    def __init__(self, repo: Repository) -> None:
        self.repo = getattr(repo, "diary_backend", repo)
        self._diary = DiaryRepository(self.repo)
        self._consented = DiaryRepository(self.repo, enforce_wage_consent=True)

    async def _get[T: BaseModel](self, model: type[T], uid: str, collection: str, key: str) -> T | None:
        return _owned(model, await self.repo.get_doc(uid, collection, key), uid)

    async def _insert(self, collection: str, key: str, item: BaseModel) -> None:
        async def apply(tx: _Transaction) -> None:
            previous = await tx.read(collection, document_id(key))
            if previous is None:
                tx.write(collection, document_id(key), item)
            elif _owned(type(item), previous, item.user_id) != item:
                raise Conflict()

        await self._diary._atomic(item.user_id, apply)

    @storage_errors
    async def _query(
        self,
        uid: str,
        collection: str,
        *,
        limit: int,
        filters: tuple[tuple[str, str, Any], ...] = (),
        order: str = "__name__",
        descending: bool = False,
        after: str | None = None,
    ) -> list[dict]:
        if limit <= 0:
            return []
        limit = min(limit, _MAX_QUERY + 1)
        if isinstance(self.repo, FirestoreRepository):
            ref = self.repo._collection(uid, collection)
            query = ref
            for field, op, value in filters:
                query = query.where(filter=FieldFilter(field, op, value))
            query = query.order_by(order, direction="DESCENDING" if descending else "ASCENDING")
            if after is not None:
                query = query.start_after({order: after})
            return [row for snap in await query.limit(limit).get() if (row := snap.to_dict()).get("user_id") == uid]

        if not isinstance(self.repo, LocalDevRepository):
            raise TypeError("Phase 4/5 queries require a Firestore or local development repository.")
        async with self.repo._lock:
            rows = list(self.repo._users.get(uid, {}).get(collection, {}).items())
        sort_key = (lambda pair: pair[0]) if order == "__name__" else (lambda pair: (pair[1].get(order, ""), pair[0]))
        return [
            row
            for key, row in sorted(rows, key=sort_key, reverse=descending)
            if row.get("user_id") == uid
            and (after is None or row[order] > after)
            and all(row.get(field) == v if op == "==" else row.get(field) in v for field, op, v in filters)
        ][:limit]

    async def _list[T: BaseModel](self, model: type[T], uid: str, coll: str, **kwargs) -> list[T]:
        return [model.model_validate(row) for row in await self._query(uid, coll, **kwargs)]

    async def put_assessment(self, a: EmploymentAssessment) -> None:
        await self._insert("assessments", a.assessment_id, a)

    async def get_assessment(self, user_id: str, assessment_id: str) -> EmploymentAssessment | None:
        return await self._get(EmploymentAssessment, user_id, "assessments", assessment_id)

    async def put_investigation(self, inv: Investigation) -> None:
        from haqmera.automation.case_reminders import stage_case_reminder

        async def apply(tx: _Transaction) -> None:
            key = document_id(inv.investigation_id)
            previous = await tx.read("investigations", key)
            if previous is not None:
                if _owned(Investigation, previous, inv.user_id) != inv:
                    raise Conflict()
                return
            tx.write("investigations", key, inv)
            if inv.missing_evidence:
                await stage_case_reminder(
                    tx,
                    inv.user_id,
                    ReminderKind.EVIDENCE_MISSING,
                    inv.investigation_id,
                    inv.created_at,
                    employment_id=inv.employment_id,
                )

        await self._diary._atomic(inv.user_id, apply)

    async def get_investigation(self, user_id: str, investigation_id: str) -> Investigation | None:
        return await self._get(Investigation, user_id, "investigations", investigation_id)

    async def create_contract(self, c: Contract) -> Contract:
        await self._insert("contracts", c.contract_id, c)
        return c

    async def update_contract(self, c: Contract, *, expected_version: int) -> Contract:
        async def apply(tx: _Transaction) -> Contract:
            key = document_id(c.contract_id)
            current = _owned(Contract, await tx.read("contracts", key), c.user_id)
            if current is None:
                raise NotFound()
            if current.current_version != expected_version:
                raise Conflict()
            # Metadata-only operations can keep the content version. Merge PDF paths and the
            # evidence link so parallel metadata writes cannot erase one another.
            pdfs = {v.version: v.pdf_path for v in current.versions}
            updated = c.model_copy(
                update={
                    "evidence_id": c.evidence_id or current.evidence_id,
                    "versions": [
                        v.model_copy(update={"pdf_path": v.pdf_path or pdfs.get(v.version)}) for v in c.versions
                    ],
                }
            )
            tx.write("contracts", key, updated)
            return updated

        return await self._diary._atomic(c.user_id, apply)

    async def get_contract(self, user_id: str, contract_id: str) -> Contract | None:
        return await self._get(Contract, user_id, "contracts", contract_id)

    async def list_contracts(self, user_id: str, *, limit: int = 50) -> list[Contract]:
        return await self._list(Contract, user_id, "contracts", limit=limit, order="created_at", descending=True)

    @staticmethod
    async def _read_evidence(tx: _Transaction, uid: str, key: str) -> EvidenceItem | None:
        row = await tx.read("evidence", document_id(key))
        if row is None:
            row = await tx.read("evidence", document_id(_legacy_tombstone_id(key)))
        if row is None or row.get("user_id") != uid:
            return None
        item = evidence_from_record(row)
        if "kind" in row:
            links = await tx.read("sync", f"vault-links-{key_digest(key)}") or {}
            item = item.model_copy(update={k: links[k] for k in ("case_ids", "extraction_ids") if k in links})
        return item

    @staticmethod
    async def _write_evidence(tx: _Transaction, item: EvidenceItem) -> None:
        key = document_id(item.evidence_id)
        existing = await tx.read("evidence", key)
        if existing is not None and "kind" in existing and item.status == "active":
            tx.write(
                "sync",
                f"vault-links-{key_digest(item.evidence_id)}",
                {
                    "case_ids": item.case_ids,
                    "extraction_ids": item.extraction_ids,
                },
            )
        else:
            if existing is not None and "kind" in existing:
                # Old diary records can unlink missing evidence and reject attaching it.
                # Keep the tombstone in the evidence collection at a non-diary key.
                tx.delete("evidence", key)
                tx.delete("sync", f"vault-links-{key_digest(item.evidence_id)}")
                key = document_id(_legacy_tombstone_id(item.evidence_id))
            elif existing is None and item.status == "deleted":
                key = document_id(_legacy_tombstone_id(item.evidence_id))
            tx.write("evidence", key, item)

    async def _active_by_hash(self, tx: _Transaction, uid: str, sha256: str) -> EvidenceItem | None:
        index = await tx.read("sync", f"vault-digest-{sha256}")
        if index is not None:
            indexed = await self._read_evidence(tx, uid, index["evidence_id"])
            if indexed is not None and indexed.status == "active" and indexed.sha256 == sha256:
                return indexed
        direct = await self._read_evidence(tx, uid, sha256)
        if direct is not None and direct.status == "active" and direct.sha256 == sha256:
            return direct
        # Phase 3 uploads used the digest as the ID. Also accept imported Phase 3 metadata.
        legacy = await tx.find("evidence", "sha256", sha256)
        if legacy and legacy.get("user_id") == uid:
            matched = await self._read_evidence(tx, uid, legacy["evidence_id"])
            if matched is not None and matched.status == "active":
                return matched
        return None

    async def legacy_upload_id(self, uid: str, digest: str, key: str) -> str:
        existing = await self.get_evidence_item(uid, digest)
        return digest if existing is None else key_digest(f"legacy:{digest}:{key}")

    async def register_legacy_evidence(
        self,
        e: Evidence,
        key: str,
        request_id: str | None,
        *,
        existing_only: bool = False,
    ) -> Evidence | EvidenceItem:
        store = self
        replay_key = f"evidence-{key_digest(key)}"

        class LegacyDiary(DiaryRepository):
            async def _atomic(self, uid, operation):
                async def register(tx: _Transaction):
                    await store._require_wage_consent(tx)
                    replay = await tx.read("sync", replay_key)
                    fingerprint = {"sha256": e.sha256, "kind": e.kind.value}
                    if replay is not None:
                        if any(replay[field] != value for field, value in fingerprint.items()):
                            raise IdempotencyConflict()
                        if (eid := replay.get("evidence_id")) is not None:
                            saved = await store._read_evidence(tx, uid, eid)
                            if saved is None or saved.status != "active":
                                raise NotFound()
                    active = await store._active_by_hash(tx, uid, e.sha256)
                    active_row = await tx.read("evidence", document_id(active.evidence_id)) if active else None
                    if active_row and "kind" in active_row:
                        result = Evidence.model_validate(active_row)
                    elif active is not None:
                        result = active
                    elif existing_only or await tx.read("evidence", document_id(e.evidence_id)):
                        raise NotFound()
                    else:
                        result = await operation(tx)
                        access = evidence_access(uid, result.evidence_id, "upload", request_id)
                        tx.write("evidence_access", access.access_id, access)
                    tx.write("sync", f"vault-digest-{e.sha256}", {"evidence_id": result.evidence_id})
                    tx.write("sync", replay_key, {**fingerprint, "evidence_id": result.evidence_id})
                    return result

                return await super()._atomic(uid, register)

        return await LegacyDiary(self.repo, enforce_wage_consent=True).register_evidence(e, key)

    async def find_active_evidence(self, uid: str, sha256: str) -> EvidenceItem | None:
        return await self._diary._atomic(uid, lambda tx: self._active_by_hash(tx, uid, sha256))

    async def put_evidence_item(
        self,
        e: EvidenceItem,
        *,
        key: str | None = None,
        request_id: str | None = None,
        require_consent: bool = False,
        existing_only: bool = False,
    ) -> tuple[EvidenceItem, bool]:
        if e.status != "active":
            raise InvalidRequest()
        replay_key = f"vault-upload-{key_digest(key)}" if key is not None else None
        fingerprint = key_digest(f"{e.sha256}:{e.category}:{e.content_type}:{e.title or ''}")

        async def apply(tx: _Transaction) -> tuple[EvidenceItem, bool]:
            if require_consent:
                await self._require_wage_consent(tx)
            replay = await tx.read("sync", replay_key) if replay_key else None
            if replay is not None:
                if replay["fingerprint"] != fingerprint:
                    raise IdempotencyConflict()
                stored = await self._read_evidence(tx, e.user_id, replay["evidence_id"])
                if stored is None or stored.status != "active":
                    raise NotFound()
                return stored, False
            existing = await self._active_by_hash(tx, e.user_id, e.sha256)
            if existing is None:
                if existing_only:
                    raise _NoActiveEvidence()
                if await tx.read("evidence", document_id(e.evidence_id)) is not None:
                    raise Conflict()
                tx.write("evidence", document_id(e.evidence_id), e)
                access = evidence_access(e.user_id, e.evidence_id, "upload", request_id)
                tx.write("evidence_access", access.access_id, access)
            result = existing or e
            tx.write("sync", f"vault-digest-{e.sha256}", {"evidence_id": result.evidence_id})
            if replay_key:
                tx.write("sync", replay_key, {"evidence_id": result.evidence_id, "fingerprint": fingerprint})
            return result, existing is None

        return await self._diary._atomic(e.user_id, apply)

    async def replay_evidence_upload(self, item: EvidenceItem, *, key: str | None) -> EvidenceItem | None:
        try:
            existing, _ = await self.put_evidence_item(item, key=key, require_consent=True, existing_only=True)
        except _NoActiveEvidence:
            return None
        return existing

    async def _require_wage_consent(self, tx: _Transaction) -> None:
        await self._consented._consent(tx)

    async def get_evidence_item(self, user_id: str, evidence_id: str) -> EvidenceItem | None:
        row = await self.repo.get_doc(user_id, "evidence", evidence_id)
        if row is None:
            row = await self.repo.get_doc(user_id, "evidence", _legacy_tombstone_id(evidence_id))
        if row is None or row.get("user_id") != user_id:
            return None
        item = evidence_from_record(row)
        if "kind" in row:
            links = await self.repo.get_doc(user_id, "sync", f"vault-links-{key_digest(evidence_id)}") or {}
            item = item.model_copy(update={k: links[k] for k in ("case_ids", "extraction_ids") if k in links})
        return item

    async def list_evidence_items(
        self,
        user_id: str,
        *,
        category: str | None = None,
        include_deleted: bool = False,
        limit: int = 100,
        after: str | None = None,
    ) -> list[EvidenceItem]:
        limit = min(limit, _MAX_QUERY + 1)
        statuses = ("active", "deleted") if include_deleted else ("active",)
        modern = (("status", "in", statuses),)
        if category is not None:
            modern += (("category", "==", category),)
        legacy_kinds = tuple(k.value for k, v in LEGACY_CATEGORIES.items() if category is None or category == v)
        rows = await self._query(
            user_id,
            "evidence",
            limit=limit,
            filters=modern,
            after=after,
            order="evidence_id",
        )
        if legacy_kinds:
            rows += await self._query(
                user_id,
                "evidence",
                limit=limit,
                filters=(("kind", "in", legacy_kinds),),
                after=after,
                order="evidence_id",
            )
        selected = sorted(rows, key=lambda row: row["evidence_id"])[: max(limit, 0)]
        return [evidence_from_record(row) for row in selected]

    async def update_evidence_item(self, e: EvidenceItem) -> EvidenceItem:
        async def apply(tx: _Transaction) -> EvidenceItem:
            current = await self._read_evidence(tx, e.user_id, e.evidence_id)
            if current is None:
                raise NotFound()
            if current.status != "active" or e.status != "active":
                raise Conflict()
            if (current.sha256, current.storage_path) != (e.sha256, e.storage_path):
                raise Conflict()
            updated = e.model_copy(
                update={
                    "case_ids": list(dict.fromkeys(current.case_ids + e.case_ids)),
                    "extraction_ids": list(dict.fromkeys(current.extraction_ids + e.extraction_ids)),
                    "linked_record_ids": list(dict.fromkeys(current.linked_record_ids + e.linked_record_ids)),
                }
            )
            if len(updated.case_ids) > 20 or len(updated.extraction_ids) > 20 or len(updated.linked_record_ids) > 50:
                raise Conflict()
            await self._write_evidence(tx, updated)
            return updated

        return await self._diary._atomic(e.user_id, apply)

    async def soft_delete_evidence(self, uid: str, evidence_id: str, request_id: str | None) -> EvidenceItem:
        async def apply(tx: _Transaction) -> EvidenceItem:
            item = await self._read_evidence(tx, uid, evidence_id)
            if item is None:
                raise NotFound()
            if item.status == "deleted":
                return item
            index = await tx.read("sync", f"vault-digest-{item.sha256}")
            now = utcnow()
            updated = item.model_copy(update={"status": "deleted", "deleted_at": now})
            await self._write_evidence(tx, updated)
            if index is not None and index["evidence_id"] == evidence_id:
                tx.delete("sync", f"vault-digest-{item.sha256}")
            access = evidence_access(uid, evidence_id, "delete", request_id)
            audit = audit_event(uid, "evidence_deleted", "evidence", evidence_id, request_id)
            tx.write("evidence_access", access.access_id, access)
            tx.write("audit", audit.audit_id, audit)
            stage_id = key_digest(item.storage_path)
            tx.write(
                "artifact_stages",
                stage_id,
                {
                    "user_id": uid,
                    "stage_id": stage_id,
                    "collection": "evidence",
                    "artifact_id": f"#vault-deleted-{evidence_id}",
                    "path": item.storage_path,
                    "meta": encode(updated),
                    "lease": uuid4().hex,
                    "leased_until": now,
                    "collect_after": now,
                },
            )
            return updated

        return await self._diary._atomic(uid, apply)

    async def finish_evidence_delete(self, uid: str, item: EvidenceItem) -> None:
        async def apply(tx: _Transaction) -> None:
            stage_id = key_digest(item.storage_path)
            stage = await tx.read("artifact_stages", stage_id)
            if stage is not None and stage["artifact_id"] == f"#vault-deleted-{item.evidence_id}":
                tx.delete("artifact_stages", stage_id)

        await self._diary._atomic(uid, apply)

    async def add_evidence_access(self, a: EvidenceAccess) -> None:
        await self._insert("evidence_access", a.access_id, a)

    async def record_evidence_access(self, a: EvidenceAccess, *, require_consent: bool = False) -> EvidenceItem:
        async def apply(tx: _Transaction) -> EvidenceItem:
            item = await self._read_evidence(tx, a.user_id, a.evidence_id)
            if item is None or item.status != "active":
                raise NotFound()
            if require_consent:
                await self._require_wage_consent(tx)
            tx.write("evidence_access", a.access_id, a)
            return item

        return await self._diary._atomic(a.user_id, apply)

    async def record_evidence_views(self, uid: str, ids: list[str], request_id: str | None) -> list[EvidenceItem]:
        async def apply(tx: _Transaction) -> list[EvidenceItem]:
            results = []
            for eid in ids:
                item = await self._read_evidence(tx, uid, eid)
                if item is not None and item.status == "active":
                    access = evidence_access(uid, eid, "view_metadata", request_id)
                    tx.write("evidence_access", access.access_id, access)
                    results.append(item)
            return results

        return await self._diary._atomic(uid, apply)

    async def list_evidence_access(self, user_id: str, evidence_id: str, *, limit: int = 100) -> list[EvidenceAccess]:
        return await self._list(
            EvidenceAccess,
            user_id,
            "evidence_access",
            limit=limit,
            order="at",
            descending=True,
            filters=(("evidence_id", "==", evidence_id),),
        )

    async def put_extraction(self, x: EvidenceExtraction) -> None:
        await self.save_extraction(x)

    async def save_extraction(
        self,
        x: EvidenceExtraction,
        *,
        previous: EvidenceExtraction | None = None,
        require_consent: bool = False,
    ) -> None:
        async def apply(tx: _Transaction) -> None:
            if require_consent:
                await self._require_wage_consent(tx)
            item = await self._read_evidence(tx, x.user_id, x.evidence_id)
            if item is None or item.status != "active":
                raise NotFound()
            key = document_id(x.extraction_id)
            current = _owned(EvidenceExtraction, await tx.read("extractions", key), x.user_id)
            if current != previous:
                if current == x:
                    return
                raise Conflict()
            if previous is None:
                if x.status == "reviewed" or any(
                    field.review != "proposed" or field.corrected_value is not None or field.reviewed_at is not None
                    for field in x.fields
                ):
                    raise InvalidRequest()
                if len(item.extraction_ids) >= 20:
                    raise Conflict()
                await self._write_evidence(
                    tx, item.model_copy(update={"extraction_ids": [*item.extraction_ids, x.extraction_id]})
                )
            tx.write("extractions", key, x)
            if previous is not None:
                audit = audit_event(x.user_id, "extraction_reviewed", "extraction", x.extraction_id)
                tx.write("audit", audit.audit_id, audit)

        await self._diary._atomic(x.user_id, apply)

    async def get_extraction(self, user_id: str, extraction_id: str) -> EvidenceExtraction | None:
        return await self._get(EvidenceExtraction, user_id, "extractions", extraction_id)

    async def list_extractions(self, user_id: str, *, evidence_id: str | None = None) -> list[EvidenceExtraction]:
        filters = () if evidence_id is None else (("evidence_id", "==", evidence_id),)
        items = await self._list(
            EvidenceExtraction,
            user_id,
            "extractions",
            filters=filters,
            order="created_at",
            descending=True,
            limit=_MAX_QUERY,
        )
        active = {}
        for item in items:
            if item.evidence_id not in active:
                evidence = await self.get_evidence_item(user_id, item.evidence_id)
                active[item.evidence_id] = evidence is not None and evidence.status == "active"
        return [item for item in items if active[item.evidence_id]]

    async def lookup_complaint_generation(
        self, user_id: str, key: str, fingerprint: str
    ) -> tuple[Complaint, bool] | None:
        replay = await self.repo.get_doc(user_id, "sync", f"complaint-{key_digest(key)}")
        if replay is None:
            return None
        recorded = replay.get("request_fingerprint")
        if recorded is not None and fingerprint != recorded:
            raise IdempotencyConflict()
        stored = await self.get_complaint(user_id, replay["target"])
        if stored is None:
            raise NotFound()
        return stored, recorded is not None

    async def create_complaint(self, c: Complaint, *, request_fingerprint: str | None = None) -> tuple[Complaint, bool]:
        key = document_id(c.complaint_id)
        replay_key = f"complaint-{key_digest(c.idempotency_key)}" if c.idempotency_key is not None else None
        version = next((v for v in c.versions if v.version == c.current_version), None)
        if version is None:
            raise InvalidRequest()
        fingerprint = key_digest(
            repr((version.content_sha256, version.investigation_id, c.employment_id, c.authority_id))
        )

        async def apply(tx: _Transaction) -> tuple[Complaint, bool]:
            replay = await tx.read("sync", replay_key) if replay_key else None
            if replay is not None:
                recorded = replay.get("request_fingerprint")
                matches = (
                    recorded == request_fingerprint if recorded is not None else replay["fingerprint"] == fingerprint
                )
                if not matches:
                    raise IdempotencyConflict()
                stored = _owned(Complaint, await tx.read("complaints", replay["target"]), c.user_id)
                if stored is None:
                    raise NotFound()
                return stored, False
            previous = await tx.read("complaints", key)
            if previous is not None:
                raise Conflict()
            if request_fingerprint is not None:
                await self._require_complaint_evidence(tx, c.user_id, version.content.evidence_ids)
            tx.write("complaints", key, c)
            if replay_key is not None:
                tx.write(
                    "sync",
                    replay_key,
                    {
                        "fingerprint": fingerprint,
                        "request_fingerprint": request_fingerprint,
                        "target": key,
                    },
                )
            await self._stage_complaint_reminder(tx, c)
            return c, True

        return await self._diary._atomic(c.user_id, apply)

    async def _require_complaint_evidence(self, tx: _Transaction, uid: str, identifiers: list[str]) -> None:
        for identifier in identifiers:
            item = await self._read_evidence(tx, uid, identifier)
            if item is None or item.status != "active" or item.scan_status == "infected":
                raise NotFound()

    @staticmethod
    async def _stage_complaint_reminder(tx: _Transaction, complaint: Complaint) -> None:
        from haqmera.automation.case_reminders import stage_case_reminder

        kinds = {
            ComplaintStatus.DRAFT: (ReminderKind.COMPLAINT_INCOMPLETE,),
            ComplaintStatus.AWAITING_REVIEW: (ReminderKind.APPROVAL_PENDING, ReminderKind.COMPLAINT_INCOMPLETE),
        }
        for kind in kinds.get(complaint.status, ()):
            await stage_case_reminder(
                tx,
                complaint.user_id,
                kind,
                complaint.complaint_id,
                complaint.updated_at,
                revision=str(complaint.version_lock),
                employment_id=complaint.employment_id,
            )

    async def update_complaint(self, c: Complaint, *, expected_lock: int) -> Complaint:
        async def apply(tx: _Transaction) -> Complaint:
            key = document_id(c.complaint_id)
            current = _owned(Complaint, await tx.read("complaints", key), c.user_id)
            if current is None:
                raise NotFound()
            if current.version_lock != expected_lock:
                raise Conflict()
            updated = self._stage_complaint_update(tx, current, c)
            if c.approval is not None and c.approval != current.approval:
                version = select_version(c.versions, c.current_version, c.approval.version)
                await self._require_complaint_evidence(tx, c.user_id, version.content.evidence_ids)
                if c.status == ComplaintStatus.APPROVED:
                    case = await self._linked_case(tx, c)
                    if case is not None:
                        repinned = await self._stage_case_version(tx, case, c, version.version)
                        if repinned != case:
                            tx.write("cases", document_id(case.case_id), repinned)
            await self._stage_complaint_reminder(tx, updated)
            return updated

        return await self._diary._atomic(c.user_id, apply)

    @staticmethod
    def _stage_complaint_update(
        tx: _Transaction, current: Complaint, updated: Complaint, *, via: tuple[ComplaintStatus, ...] = ()
    ) -> Complaint:
        previous = current.status
        for target in (*via, updated.status):
            if target != previous and target not in COMPLAINT_TRANSITIONS[previous]:
                raise Conflict()
            previous = target
        if current.tracked_version is not None and updated.tracked_version != current.tracked_version:
            raise Conflict()
        saved = updated.model_copy(
            update={
                "version_lock": current.version_lock + 1,
                "updated_at": max(utcnow(), current.updated_at + timedelta(microseconds=1)),
            }
        )
        tx.write("complaints", document_id(saved.complaint_id), saved)
        return saved

    async def get_complaint(self, user_id: str, complaint_id: str) -> Complaint | None:
        return await self._get(Complaint, user_id, "complaints", complaint_id)

    async def list_complaints(self, user_id: str, *, limit: int = 50) -> list[Complaint]:
        return await self._list(Complaint, user_id, "complaints", limit=limit, order="created_at", descending=True)

    async def _linked_case(self, tx: _Transaction, complaint: Complaint) -> Case | None:
        case_id = complaint.case_id
        if case_id is None:
            index = await tx.read("sync", f"case-complaint-{key_digest(complaint.complaint_id)}")
            case_id = index["case_id"] if index else None
        if case_id is None:
            return None
        case = self._case_from_row(await tx.read("cases", document_id(case_id)), complaint.user_id)
        return case if case is not None and case.complaint_id == complaint.complaint_id else None

    @staticmethod
    def _stage_handoff_timeline(tx: _Transaction, h: HandoffEvent, case: Case) -> None:
        event = CaseEvent(
            event_id=key_digest(f"case-handoff:{h.handoff_id}"),
            user_id=h.user_id,
            case_id=case.case_id,
            complaint_version=h.complaint_version,
            kind="handoff",
            actor="user",
            detail_key="case_handoff",
            at=h.at,
            params={"action": h.action, **({"authority_id": h.authority_id} if h.authority_id else {})},
            note=h.note,
        )
        tx.write("case_events", event.event_id, event)

    async def commit_handoff(self, h: HandoffEvent, *, target: ComplaintStatus, expected_lock: int) -> Complaint:
        async def apply(tx: _Transaction) -> Complaint:
            current = _owned(Complaint, await tx.read("complaints", document_id(h.complaint_id)), h.user_id)
            if current is None:
                raise NotFound()
            if (
                target != COMPLAINT_HANDOFF_STATUSES[h.action]
                or h.complaint_version != (current.tracked_version or current.current_version)
                or h.authority_id != (current.authority_id or "")
                or not self._approved_binding(current, h.complaint_version, h.content_sha256)
            ):
                raise Conflict()
            index = f"complaint-handoff-{key_digest(f'{h.complaint_id}:{h.complaint_version}:{h.action}')}"
            same_status = current.status == target
            previous = None
            if same_status:
                operation = await tx.read("sync", index)
                event_id = operation["handoff_id"] if operation else h.handoff_id
                previous = _owned(HandoffEvent, await tx.read("handoffs", document_id(event_id)), h.user_id)
                if previous is not None:
                    if (previous.note, previous.official_reference) != (h.note, h.official_reference):
                        raise Conflict()
                    if operation is not None:
                        return current
                    # Older releases could leave the event saved with no audit or case projection.
                    h_saved = previous.model_copy(update={"content_sha256": h.content_sha256})
                else:
                    h_saved = h.model_copy(update={"at": current.updated_at})
                if h.official_reference is not None and current.official_reference != h.official_reference:
                    raise Conflict()
            else:
                h_saved = h
            if current.version_lock != expected_lock:
                raise Conflict()
            tracked = h.complaint_version if target in SUBMITTED_COMPLAINT_STATUSES else None
            saved = current
            if not same_status or (tracked is not None and current.submitted_version is None):
                saved = self._stage_complaint_update(
                    tx,
                    current,
                    current.model_copy(
                        update={
                            "status": target,
                            "submitted_version": tracked,
                            "official_reference": h.official_reference or current.official_reference,
                        }
                    ),
                )
            if not same_status:
                h_saved = h.model_copy(update={"at": saved.updated_at})
            case = await self._linked_case(tx, current)
            if case is not None:
                projected = await self._stage_case_version(tx, case, saved, h.complaint_version)
                external = CaseExternalStatus(target) if target in SUBMITTED_COMPLAINT_STATUSES else None
                if external is not None and (
                    _EXTERNAL_ORDER.index(external) > _EXTERNAL_ORDER.index(projected.external_status)
                    or (
                        external == projected.external_status
                        and h.official_reference
                        and h.official_reference != projected.official_reference
                    )
                ):
                    projected = projected.model_copy(
                        update={
                            "external_status": external,
                            "external_status_source": "user",
                            "official_reference": h.official_reference or projected.official_reference,
                        }
                    )
                    self._stage_handoff_progress_events(tx, h_saved, projected)
                if previous is None or case.complaint_version != projected.complaint_version:
                    self._stage_handoff_timeline(tx, h_saved, projected)
                timestamp = max(saved.updated_at, projected.updated_at, case.updated_at + timedelta(microseconds=1))
                tx.write("cases", document_id(case.case_id), projected.model_copy(update={"updated_at": timestamp}))
            tx.write("handoffs", document_id(h_saved.handoff_id), h_saved)
            tx.write("sync", index, {"handoff_id": h_saved.handoff_id})
            audit = AuditEvent(
                audit_id=content_hash({"complaint_id": h.complaint_id, "event": h_saved.handoff_id}),
                user_id=h.user_id,
                action=h.action,
                target_kind="complaint",
                target_id=h.complaint_id,
                at=h_saved.at,
            )
            tx.write("audit", audit.audit_id, audit)
            return saved

        return await self._diary._atomic(h.user_id, apply)

    @staticmethod
    def _stage_handoff_progress_events(tx: _Transaction, h: HandoffEvent, case: Case) -> None:
        kinds = ["external_status_recorded"]
        if h.official_reference is not None:
            kinds.append("reference_recorded")
        for offset, kind in enumerate(kinds, 1):
            event = CaseEvent(
                event_id=key_digest(f"{kind}:{h.handoff_id}"),
                user_id=h.user_id,
                case_id=case.case_id,
                complaint_version=h.complaint_version,
                kind=kind,
                actor="user",
                detail_key=f"case_{kind}",
                at=h.at + timedelta(microseconds=offset),
                params={"status": case.external_status.value, "source": "user"},
            )
            tx.write("case_events", event.event_id, event)

    @staticmethod
    def _approved_binding(complaint: Complaint, number: int, digest: str | None) -> bool:
        version = select_version(complaint.versions, complaint.current_version, number)
        return digest == version.content_sha256 and handoff_approval(complaint, version) is not None

    async def add_handoff(self, h: HandoffEvent) -> None:
        async def apply(tx: _Transaction) -> None:
            key = document_id(h.handoff_id)
            previous = await tx.read("handoffs", key)
            if previous is not None:
                if _owned(HandoffEvent, previous, h.user_id) != h:
                    raise Conflict()
                return
            index = await tx.read("sync", f"case-complaint-{key_digest(h.complaint_id)}")
            if index is not None:
                row = await tx.read("cases", document_id(index["case_id"]))
                case = self._case_from_row(row, h.user_id)
                if case is not None and case.complaint_version == h.complaint_version:
                    self._stage_handoff_timeline(tx, h, case)
            tx.write("handoffs", key, h)

        await self._diary._atomic(h.user_id, apply)

    async def list_handoffs(self, user_id: str, complaint_id: str) -> list[HandoffEvent]:
        return await self._list(
            HandoffEvent,
            user_id,
            "handoffs",
            limit=_MAX_QUERY,
            order="at",
            filters=(("complaint_id", "==", complaint_id),),
        )

    async def get_case_for_complaint(self, uid: str, complaint_id: str) -> Case | None:
        index = await self.repo.get_doc(uid, "sync", f"case-complaint-{key_digest(complaint_id)}")
        return await self.get_case(uid, index["case_id"]) if index is not None else None

    async def create_case(self, c: Case) -> tuple[Case, bool]:
        async def apply(tx: _Transaction) -> tuple[Case, bool]:
            index_key = f"case-complaint-{key_digest(c.complaint_id)}"
            index = await tx.read("sync", index_key)
            if index is not None:
                existing = self._case_from_row(await tx.read("cases", document_id(index["case_id"])), c.user_id)
                if existing is None:
                    raise NotFound()
                return existing, False
            key = document_id(c.case_id)
            if await tx.read("cases", key) is not None:
                raise Conflict()
            complaint = _owned(Complaint, await tx.read("complaints", document_id(c.complaint_id)), c.user_id)
            if complaint is None:
                raise NotFound()
            version = approved_version(complaint)
            if c.complaint_version != version.version:
                raise Conflict()
            evidence_ids = []
            for evidence_id in dict.fromkeys(version.content.evidence_ids):
                item = await self._read_evidence(tx, c.user_id, evidence_id)
                if item is not None and item.status == "active":
                    await self._stage_attach(tx, c, item)
                    evidence_ids.append(evidence_id)
                    attachment = CaseEvent(
                        event_id=uuid4().hex,
                        user_id=c.user_id,
                        case_id=c.case_id,
                        complaint_version=c.complaint_version,
                        kind="evidence_attached",
                        actor="system",
                        detail_key="case_evidence_attached",
                        params={"evidence_id": evidence_id},
                    )
                    tx.write("case_events", attachment.event_id, attachment)
            case = c.model_copy(update={"evidence_ids": evidence_ids})
            tx.write("cases", key, case)
            tx.write("sync", index_key, {"case_id": c.case_id})
            event = CaseEvent(
                event_id=uuid4().hex,
                user_id=c.user_id,
                case_id=c.case_id,
                complaint_version=c.complaint_version,
                kind="created",
                actor="user",
                detail_key="case_created",
                at=c.created_at,
            )
            tx.write("case_events", event.event_id, event)
            audit = audit_event(c.user_id, "case_created", "case", c.case_id)
            tx.write("audit", audit.audit_id, audit)
            return case, True

        return await self._diary._atomic(c.user_id, apply)

    @staticmethod
    def _case_from_row(row: dict | None, uid: str) -> Case | None:
        return None if row is None or row.get("deleted_at") is not None else _owned(Case, row, uid)

    async def _stage_case_version(self, tx: _Transaction, case: Case, complaint: Complaint, number: int) -> Case:
        if case.complaint_version == number:
            return case
        old = select_version(complaint.versions, complaint.current_version, case.complaint_version)
        version = select_version(complaint.versions, complaint.current_version, number)
        direct_ids = [identifier for identifier in case.evidence_ids if identifier not in old.content.evidence_ids]
        inherited = []
        for identifier in version.content.evidence_ids:
            item = await self._read_evidence(tx, case.user_id, identifier)
            if item is not None and item.status == "active" and item.scan_status != "infected":
                inherited.append(identifier)
                await self._stage_attach(tx, case, item)
        identifiers = list(dict.fromkeys([*direct_ids, *inherited]))
        for identifier in set(case.evidence_ids) - set(identifiers):
            await self._stage_detach(tx, case, identifier)
        now = max(utcnow(), case.updated_at + timedelta(microseconds=1))
        pinned = Case.model_validate(
            {
                **case.model_dump(),
                "complaint_version": number,
                "evidence_ids": identifiers,
                "authority_id": version.content.authority_id,
                "investigation_id": version.investigation_id,
                "category": version.content.issue,
                "external_status": CaseExternalStatus.NOT_SUBMITTED,
                "external_status_source": "none",
                "official_reference": None,
                "updated_at": now,
            }
        )
        event = CaseEvent(
            event_id=uuid4().hex,
            user_id=case.user_id,
            case_id=case.case_id,
            complaint_version=number,
            kind="complaint_version_changed",
            actor="system",
            detail_key="case_complaint_version_changed",
            params={"previous_version": str(case.complaint_version)},
            at=now,
        )
        tx.write("case_events", event.event_id, event)
        return pinned

    async def _stage_attach(self, tx: _Transaction, c: Case, item: EvidenceItem) -> None:
        if c.case_id not in item.case_ids:
            if len(item.case_ids) >= 20:
                raise Conflict()
            await self._write_evidence(tx, item.model_copy(update={"case_ids": [*item.case_ids, c.case_id]}))
            access = evidence_access(c.user_id, item.evidence_id, "attach")
            tx.write("evidence_access", access.access_id, access)

    async def _stage_detach(self, tx: _Transaction, case: Case, identifier: str) -> None:
        item = await self._read_evidence(tx, case.user_id, identifier)
        if item is not None and case.case_id in item.case_ids:
            await self._write_evidence(
                tx, item.model_copy(update={"case_ids": [key for key in item.case_ids if key != case.case_id]})
            )

    @staticmethod
    def _case_follow_up_key(case_id: str, key: str) -> str:
        return f"case-follow-up-{content_hash({'case_id': case_id, 'key': key})}"

    @staticmethod
    def _follow_up_result(uid: str, replay: dict | None, fingerprint: str) -> Case | None:
        if replay is None:
            return None
        if replay["fingerprint"] != fingerprint:
            raise IdempotencyConflict()
        result = _owned(Case, replay["result"], uid)
        if result is None:
            raise NotFound()
        return result

    async def replay_case_follow_up(self, user_id: str, case_id: str, key: str, fingerprint: str) -> Case | None:
        replay = await self.repo.get_doc(user_id, "sync", self._case_follow_up_key(case_id, key))
        if replay is not None and await self.get_case(user_id, case_id) is None:
            raise NotFound()
        return self._follow_up_result(user_id, replay, fingerprint)

    async def _stage_case_progress(
        self,
        tx: _Transaction,
        case: Case,
        *,
        approval_binding: tuple[int, str] | None,
        external: bool,
    ) -> None:
        current = _owned(
            Complaint,
            await tx.read("complaints", document_id(case.complaint_id)),
            case.user_id,
        )
        if current is None:
            raise NotFound()
        if (external or current.tracked_version is not None) and case.complaint_version != (
            current.tracked_version or current.current_version
        ):
            raise Conflict()
        target = _EXTERNAL_TARGETS.get(case.external_status) if external else ComplaintStatus.CLOSED
        binding_required = (
            external
            and (
                target in {ComplaintStatus.SUBMISSION_CONFIRMED, ComplaintStatus.REFERENCE_RECEIVED}
                or case.official_reference != current.official_reference
            )
            and target is not None
        )
        if binding_required and approval_binding is None:
            raise InvalidRequest()
        if approval_binding is not None and (
            approval_binding[0] != case.complaint_version or not self._approved_binding(current, *approval_binding)
        ):
            raise Conflict()
        if target is None:
            if current.tracked_version is not None:
                raise Conflict()
            return
        via = ()
        if target == ComplaintStatus.REFERENCE_RECEIVED and current.tracked_version is None:
            # A worker reporting receipt of a reference explicitly confirms a prior submission.
            via = (ComplaintStatus.SUBMISSION_CONFIRMED,)
        tracked = case.complaint_version if external else current.tracked_version
        revised = current.model_copy(
            update={
                "status": target,
                "submitted_version": tracked,
                "official_reference": case.official_reference if external else current.official_reference,
            }
        )
        if revised != current:
            self._stage_complaint_update(tx, current, revised, via=via)

    async def update_case(
        self,
        c: Case,
        *,
        expected_updated_at: datetime,
        events: tuple[CaseEvent, ...] = (),
        attach: str | None = None,
        reminders: tuple[tuple[ReminderKind, datetime, str], ...] = (),
        follow_up: tuple[str, str] | None = None,
        approval_binding: tuple[int, str] | None = None,
    ) -> Case:
        from haqmera.automation.case_reminders import stage_case_reminder

        async def apply(tx: _Transaction) -> Case:
            key = document_id(c.case_id)
            existing = self._case_from_row(await tx.read("cases", key), c.user_id)
            if existing is None:
                raise NotFound()
            operation_key = self._case_follow_up_key(c.case_id, follow_up[0]) if follow_up else None
            if operation_key is not None:
                replay = self._follow_up_result(c.user_id, await tx.read("sync", operation_key), follow_up[1])
                if replay is not None:
                    return replay
            if existing.updated_at != expected_updated_at or (c.complaint_id, c.complaint_version) != (
                existing.complaint_id,
                existing.complaint_version,
            ):
                raise Conflict()
            if attach is not None:
                item = await self._read_evidence(tx, c.user_id, attach)
                if item is None or item.status != "active" or item.scan_status == "infected":
                    raise NotFound()
                await self._stage_attach(tx, c, item)
            external_progress = any(event.kind == "external_status_recorded" for event in events)
            if (c.external_status, c.external_status_source, c.official_reference) != (
                existing.external_status,
                existing.external_status_source,
                existing.official_reference,
            ) and not external_progress:
                raise Conflict()
            if external_progress:
                await self._stage_case_progress(tx, c, approval_binding=approval_binding, external=True)
            elif c.internal_status == CaseInternalStatus.CLOSED and existing.internal_status != c.internal_status:
                await self._stage_case_progress(tx, c, approval_binding=None, external=False)
            saved = c.model_copy(
                update={"updated_at": max(c.updated_at, existing.updated_at + timedelta(microseconds=1))}
            )
            tx.write("cases", key, saved)
            for event in events:
                tx.write("case_events", event.event_id, event)
            for kind, when, revision in reminders:
                await stage_case_reminder(
                    tx, c.user_id, kind, c.case_id, when, revision=revision, employment_id=c.employment_id
                )
            if operation_key is not None:
                tx.write("sync", operation_key, {"fingerprint": follow_up[1], "result": encode(saved)})
            return saved

        return await self._diary._atomic(c.user_id, apply)

    async def get_case(self, user_id: str, case_id: str) -> Case | None:
        return self._case_from_row(await self.repo.get_doc(user_id, "cases", case_id), user_id)

    async def list_cases(self, user_id: str, *, active: bool | None = None, limit: int = 50) -> list[Case]:
        states = (
            ACTIVE_CASES if active is True else RESOLVED_CASES if active is False else ACTIVE_CASES | RESOLVED_CASES
        )
        return await self._list(
            Case,
            user_id,
            "cases",
            limit=limit,
            order="updated_at",
            descending=True,
            filters=(("internal_status", "in", tuple(sorted(states))),),
        )

    async def delete_case(self, uid: str, case_id: str) -> None:
        async def apply(tx: _Transaction) -> None:
            key = document_id(case_id)
            row = await tx.read("cases", key)
            case = self._case_from_row(row, uid)
            if case is None:
                if row is not None and row.get("user_id") == uid and row.get("deleted_at"):
                    return
                raise NotFound()
            for evidence_id in case.evidence_ids:
                await self._stage_detach(tx, case, evidence_id)
            tx.write("cases", key, {**encode(case), "internal_status": "deleted", "deleted_at": utcnow().isoformat()})
            audit = audit_event(uid, "case_deleted", "case", case_id)
            tx.write("audit", audit.audit_id, audit)

        await self._diary._atomic(uid, apply)

    async def add_case_event(self, e: CaseEvent) -> None:
        async def apply(tx: _Transaction) -> None:
            if self._case_from_row(await tx.read("cases", document_id(e.case_id)), e.user_id) is None:
                raise NotFound()
            key = document_id(e.event_id)
            previous = await tx.read("case_events", key)
            if previous is None:
                tx.write("case_events", key, e)
            elif _owned(CaseEvent, previous, e.user_id) != e:
                raise Conflict()

        await self._diary._atomic(e.user_id, apply)

    async def list_case_events(self, user_id: str, case_id: str, *, limit: int = 200) -> list[CaseEvent]:
        if await self.get_case(user_id, case_id) is None:
            return []
        events = await self._list(
            CaseEvent,
            user_id,
            "case_events",
            limit=limit,
            order="at",
            descending=True,
            filters=(("case_id", "==", case_id),),
        )
        return list(reversed(events))

    async def add_audit(self, a: AuditEvent) -> None:
        await self._insert("audit", a.audit_id, a)


def build_rights_store(repo: Repository) -> BackendRightsStore:
    return BackendRightsStore(repo)
