"""Complaint drafts, explicit approvals and worker-initiated handoff events."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime
from functools import partial
from importlib import import_module
from typing import Literal
from uuid import uuid4

from anyio.to_thread import run_sync
from pydantic import ValidationError

from haqmera.complaints.legal import (
    ISSUE_TOPICS,
    Registry,
    jurisdiction_for_province,
    relevant_citations,
    verified_authority,
)
from haqmera.contracts.service import DocumentLanguage
from haqmera.contracts.versioning import check_document_size, content_hash, select_version
from haqmera.core.phase3 import ObjectStore
from haqmera.core.phase45 import RightsStore
from haqmera.legal.portals import suggested_authority
from haqmera.runtime.errors import Conflict, Forbidden, IdempotencyConflict, InvalidRequest, NotFound
from haqmera.runtime.idempotency import validate_key
from haqmera.schemas.common import utcnow
from haqmera.schemas.rights import (
    COMPLAINT_HANDOFF_STATUSES,
    COMPLAINT_TRANSITIONS,
    AuditEvent,
    Authority,
    Complaint,
    ComplaintApproval,
    ComplaintContent,
    ComplaintStatus,
    ComplaintVersion,
    EvidenceItem,
    ExtractedFieldName,
    Fact,
    HandoffEvent,
    Investigation,
    IssueCategory,
    Jurisdiction,
    Provenance,
)
from haqmera.storage.records import key_digest

type HandoffAction = Literal["portal_opened", "handoff_attempted", "submission_confirmed_by_user"]
type RecordedHandoffAction = HandoffAction | Literal["reference_recorded"]

_EDITABLE = {
    "worker_name",
    "worker_contact",
    "employer_name",
    "employer_address",
    "description",
    "requested_resolution",
    "evidence_ids",
    "authority_id",
}
_DATES = {
    name.value
    for name in (
        ExtractedFieldName.PAYMENT_DATE,
        ExtractedFieldName.RELEVANT_DATE,
        ExtractedFieldName.SALARY_PERIOD_FROM,
        ExtractedFieldName.SALARY_PERIOD_TO,
    )
}


class NoVerifiedPortal(InvalidRequest):
    message = "No verified portal is available for this complaint."


def _content(data: dict) -> ComplaintContent:
    try:
        return ComplaintContent.model_validate(data)
    except ValidationError:
        raise InvalidRequest() from None


def _version(number: int, content: ComplaintContent, investigation_id: str | None) -> ComplaintVersion:
    return ComplaintVersion(
        version=number, content=content, investigation_id=investigation_id, content_sha256=content_hash(content)
    )


def matching_approval(complaint: Complaint, version: ComplaintVersion) -> ComplaintApproval | None:
    approval = complaint.approval
    if (
        approval is not None
        and approval.version == version.version == complaint.current_version
        and approval.content_sha256 == version.content_sha256 == content_hash(version.content)
    ):
        return approval
    return None


def handoff_approval(complaint: Complaint, version: ComplaintVersion) -> ComplaintApproval | None:
    tracked = complaint.tracked_version
    if tracked is None:
        return matching_approval(complaint, version)
    if tracked != version.version or version.content_sha256 != content_hash(version.content):
        return None
    return next(
        (
            approval
            for approval in [complaint.approval, *complaint.approvals_history]
            if approval is not None
            and (approval.version, approval.content_sha256) == (version.version, version.content_sha256)
        ),
        None,
    )


def _reported(key: str, value: str, *, confirmed: bool) -> Fact:
    return Fact(key=key, value=value, provenance=Provenance.USER_REPORTED, confirmed=confirmed)


def _jurisdiction(facts: Sequence[Fact]) -> Jurisdiction | None:
    province = next((fact.value for fact in facts if fact.key == "province"), None)
    return jurisdiction_for_province(province)


def _filter_removed_facts(content: dict, selected_ids: list[str]) -> None:
    selected = set(selected_ids)
    for group in ("employment_summary", "relevant_dates", "payment_history", "calculations"):
        content[group] = [fact for fact in content[group] if set(fact.evidence_ids).issubset(selected)]


class ComplaintService:
    def __init__(self, store: RightsStore, objects: ObjectStore, registry: Registry | None) -> None:
        self.store = store
        self.objects = objects
        self.registry = registry

    async def get(self, user_id: str, complaint_id: str) -> Complaint:
        complaint = await self.store.get_complaint(user_id, complaint_id)
        if complaint is None or complaint.user_id != user_id:
            raise NotFound()
        return complaint

    async def list(self, user_id: str, *, limit: int = 50) -> list[Complaint]:
        return [item for item in await self.store.list_complaints(user_id, limit=limit) if item.user_id == user_id]

    async def evidence(self, user_id: str, evidence_ids: Sequence[str], *, require_active: bool) -> list[EvidenceItem]:
        loaded = await asyncio.gather(
            *(self.store.get_evidence_item(user_id, identifier) for identifier in dict.fromkeys(evidence_ids))
        )
        items = [
            item
            for item in loaded
            if item is not None
            and item.user_id == user_id
            and item.status == "active"
            and item.scan_status != "infected"
        ]
        if require_active and len(items) != len(loaded):
            raise NotFound()
        return items

    async def investigation(self, user_id: str, investigation_id: str) -> Investigation:
        investigation = await self.store.get_investigation(user_id, investigation_id)
        if investigation is None or investigation.user_id != user_id:
            raise NotFound()
        return investigation

    def _select_authority(
        self, issue: IssueCategory, jurisdiction: Jurisdiction | None, requested: str | None, *, suggest: bool
    ) -> Authority | None:
        topic = ISSUE_TOPICS[issue]

        def suitable(item: Authority | None) -> bool:
            return (
                item is not None
                and topic in item.topics
                and (item.jurisdiction == Jurisdiction.FEDERAL or item.jurisdiction == jurisdiction)
            )

        if requested is not None:
            if not isinstance(requested, str):
                raise InvalidRequest()
            item = verified_authority(self.registry, requested)
            if not suitable(item):
                raise InvalidRequest()
            return item
        if suggest and self.registry is not None and jurisdiction is not None:
            curated = suggested_authority(self.registry, issue, jurisdiction)
            if suitable(curated):
                return curated
            for entry in self.registry.authorities(jurisdiction=jurisdiction, topic=topic, verified_only=True):
                item = verified_authority(self.registry, entry.authority_id)
                if suitable(item) and (item.portal_url or item.address or item.phone):
                    return item
        return None

    async def generate(
        self,
        user_id: str,
        investigation: Investigation | str,
        *,
        language: DocumentLanguage | None,
        authority_id: str | None,
        overrides: Mapping[str, object],
        idempotency_key: str,
        default_language: Callable[[], Awaitable[DocumentLanguage]] | None = None,
    ) -> Complaint:
        if isinstance(investigation, Investigation) and investigation.user_id != user_id:
            raise NotFound()
        if set(overrides) - (_EDITABLE - {"authority_id"}):
            raise InvalidRequest()
        key = key_digest(validate_key(idempotency_key))
        investigation_id = investigation if isinstance(investigation, str) else investigation.investigation_id
        fingerprint = content_hash(
            {
                "investigation_id": investigation_id,
                "language": language,
                "authority_id": authority_id,
                "overrides": dict(overrides),
            }
        )
        replay = await self.store.lookup_complaint_generation(user_id, key, fingerprint)
        if replay is not None and replay[1]:
            return replay[0]

        if isinstance(investigation, str):
            investigation = await self.investigation(user_id, investigation)
        reported = {
            fact.key: fact.value for fact in investigation.unverified if fact.provenance == Provenance.USER_REPORTED
        }
        identifiers = _evidence_ids(overrides.get("evidence_ids", investigation.evidence_ids))
        editable = {
            "worker_name": reported.get("worker_name", ""),
            "worker_contact": None,
            "employer_name": reported.get("employer_name", ""),
            "employer_address": None,
            "description": investigation.user_account or "",
            "requested_resolution": "",
            **{name: value for name, value in overrides.items() if name != "evidence_ids"},
            "evidence_ids": identifiers,
        }
        if replay is not None:
            # Legacy operations stored the resolved document but no original request fingerprint.
            stored = replay[0]
            initial = select_version(stored.versions, stored.current_version, 1)
            if (
                initial.investigation_id != investigation_id
                or (language is not None and initial.content.language != language)
                or (authority_id is not None and initial.content.authority_id != authority_id)
                or any(getattr(initial.content, name) != value for name, value in editable.items())
            ):
                raise IdempotencyConflict()
            return stored
        if language is None:
            if default_language is None:
                raise InvalidRequest()
            language = await default_language()
        jurisdiction = investigation.jurisdiction or _jurisdiction(investigation.unverified)
        authority = self._select_authority(investigation.issue, jurisdiction, authority_id, suggest=True)
        confirmed = [
            fact
            for fact in investigation.confirmed
            if fact.confirmed and fact.provenance == Provenance.DOCUMENT_EXTRACTED and fact.evidence_ids
        ]
        calculations = [fact for fact in investigation.calculations if fact.provenance == Provenance.SYSTEM_CALCULATED]
        data = {
            "language": language,
            **editable,
            "employment_summary": [
                fact
                for fact in investigation.unverified
                if fact.provenance == Provenance.USER_REPORTED
                and fact.key not in {"worker_account", "worker_name", "employer_name", "recorded_received_pkr"}
            ]
            + [fact for fact in confirmed if fact.key not in _DATES | {"payment_amount", "transaction_reference"}],
            "issue": investigation.issue,
            "relevant_dates": [
                _reported("period_start", investigation.period_start.isoformat(), confirmed=False),
                _reported("period_end", investigation.period_end.isoformat(), confirmed=False),
                *[fact for fact in confirmed if fact.key in _DATES],
            ],
            "calculations": [fact for fact in calculations if not fact.key.startswith("received_on:")],
            "payment_history": [
                *[fact for fact in calculations if fact.key.startswith("received_on:")],
                *[fact for fact in confirmed if fact.key in {"payment_amount", "transaction_reference"}],
            ],
            "legal_references": relevant_citations(
                self.registry,
                investigation.legal_references,
                investigation.period_start,
                investigation.period_end,
                jurisdiction,
            )[:10],
            "authority_id": authority.authority_id if authority else None,
        }
        _filter_removed_facts(data, identifiers)
        content = _content(data)
        candidate = Complaint(
            complaint_id=uuid4().hex,
            user_id=user_id,
            employment_id=investigation.employment_id,
            status=ComplaintStatus.AWAITING_REVIEW,
            current_version=1,
            versions=[_version(1, content, investigation.investigation_id)],
            authority_id=content.authority_id,
            idempotency_key=key,
        )
        check_document_size(candidate)
        stored, _ = await self.store.create_complaint(candidate, request_fingerprint=fingerprint)
        return stored

    async def update(
        self, user_id: str, complaint_id: str, patch: Mapping[str, object], *, base_lock: int
    ) -> Complaint:
        current = await self.get(user_id, complaint_id)
        if current.version_lock != base_lock or current.status == ComplaintStatus.CLOSED or len(current.versions) >= 50:
            raise Conflict()
        if not patch or set(patch) - (_EDITABLE | {"language"}):
            raise InvalidRequest()
        previous = select_version(current.versions, current.current_version, None)
        changes = dict(patch)
        if "authority_id" in changes and changes["authority_id"] is not None:
            self._select_authority(
                previous.content.issue,
                _jurisdiction(previous.content.employment_summary),
                changes["authority_id"],
                suggest=False,
            )
        if "evidence_ids" in changes:
            ids = _evidence_ids(changes["evidence_ids"])
            await self.evidence(user_id, ids, require_active=True)
            changes["evidence_ids"] = ids
        edited = {field: getattr(previous.content, field) for field in ComplaintContent.model_fields}
        edited.update(changes)
        _filter_removed_facts(edited, edited["evidence_ids"])
        content = _content(edited)
        version = _version(current.current_version + 1, content, previous.investigation_id)
        tracked = current.tracked_version
        history = current.approvals_history
        if current.approval is not None and current.approval not in history:
            history = [*history, current.approval]
        revised = current.model_copy(
            update={
                "current_version": version.version,
                "versions": [*current.versions, version],
                "status": current.status if tracked else ComplaintStatus.AWAITING_REVIEW,
                "submitted_version": tracked,
                "approval": None,
                "approvals_history": history,
                "authority_id": current.authority_id if tracked else content.authority_id,
                "official_reference": current.official_reference if tracked else None,
            }
        )
        check_document_size(revised)
        return await self.store.update_complaint(revised, expected_lock=base_lock)

    async def approve(self, user_id: str, complaint_id: str, *, version: int, content_sha256: str) -> Complaint:
        current = await self.get(user_id, complaint_id)
        selected = select_version(current.versions, current.current_version, None)
        if (
            version != selected.version
            or content_sha256 != selected.content_sha256
            or content_hash(selected.content) != content_sha256
        ):
            raise Conflict()
        if matching_approval(current, selected) and current.status != ComplaintStatus.CLOSED:
            return await self._finish_approval(current)
        amendment = current.tracked_version is not None and current.status != ComplaintStatus.CLOSED
        if (not amendment and ComplaintStatus.APPROVED not in COMPLAINT_TRANSITIONS[current.status]) or len(
            current.approvals_history
        ) >= 50:
            raise Conflict()
        if not selected.content.worker_name.strip() or not selected.content.employer_name.strip():
            raise InvalidRequest()
        await self.evidence(user_id, selected.content.evidence_ids, require_active=True)
        approval = ComplaintApproval(version=version, content_sha256=content_sha256, approved_at=utcnow())
        revised = current.model_copy(
            update={
                "status": current.status if amendment else ComplaintStatus.APPROVED,
                "submitted_version": current.tracked_version,
                "approval": approval,
                "approvals_history": [*current.approvals_history, approval],
            }
        )
        check_document_size(revised)
        saved = await self.store.update_complaint(revised, expected_lock=current.version_lock)
        return await self._finish_approval(saved)

    async def _finish_approval(self, current: Complaint) -> Complaint:
        approval = current.approval
        if approval is None:
            raise Conflict()
        await self._audit(current, "complaint_approved", f"approval:{approval.version}", at=approval.approved_at)
        service = self._case_service()
        if service is None or current.case_id is not None or current.tracked_version is not None:
            return current
        case = await service.create_from_complaint(current.user_id, current.complaint_id)
        if case.user_id != current.user_id or case.complaint_id != current.complaint_id:
            raise Conflict()
        latest = await self.get(current.user_id, current.complaint_id)
        if latest.case_id == case.case_id:
            return latest
        if latest.version_lock != current.version_lock:
            raise Conflict()
        return await self.store.update_complaint(
            current.model_copy(update={"case_id": case.case_id}), expected_lock=current.version_lock
        )

    def _case_service(self):
        try:
            module = import_module("haqmera.cases.service")
        except ModuleNotFoundError as exc:
            if exc.name in {"haqmera.cases", "haqmera.cases.service"}:
                return None
            raise
        return module.CaseService(self.store, self.objects)

    async def _audit(self, complaint: Complaint, action: str, uniqueness: str, *, at: datetime) -> None:
        identifier = content_hash({"complaint_id": complaint.complaint_id, "event": uniqueness})
        try:
            await self.store.add_audit(
                AuditEvent(
                    audit_id=identifier,
                    user_id=complaint.user_id,
                    action=action,
                    target_kind="complaint",
                    target_id=complaint.complaint_id,
                    at=at,
                )
            )
        except Conflict:
            # IDs encode the exact approval or handoff event and are generated only here.
            pass

    async def handoff(
        self,
        user_id: str,
        complaint_id: str,
        *,
        action: RecordedHandoffAction,
        authority_id: str | None,
        official_reference: str | None,
        note: str | None,
        version: int,
        content_sha256: str,
    ) -> Complaint:
        current = await self.get(user_id, complaint_id)
        if action not in COMPLAINT_HANDOFF_STATUSES or len(note or "") > 500:
            raise InvalidRequest()
        reference = official_reference.strip() if official_reference is not None else None
        if (action == "reference_recorded") != (official_reference is not None) or (
            reference is not None and (not reference or len(reference) > 80)
        ):
            raise InvalidRequest()
        tracked = current.tracked_version
        if version != (tracked or current.current_version):
            raise Conflict()
        selected = select_version(current.versions, current.current_version, version)
        if content_sha256 != selected.content_sha256:
            raise Conflict()
        if handoff_approval(current, selected) is None:
            if tracked is None:
                raise Forbidden()
            raise Conflict()

        if authority_id is None:
            # Omitted by the client: record against the complaint's own destination (the reviewed version's).
            authority_id = current.authority_id
        authority = verified_authority(self.registry, authority_id)
        if authority_id != current.authority_id or authority_id != selected.content.authority_id:
            raise InvalidRequest()
        if action == "portal_opened" and (authority is None or authority.portal_url is None):
            raise NoVerifiedPortal()
        if authority is None and (authority_id is not None or action in {"portal_opened", "handoff_attempted"}):
            raise InvalidRequest()
        target = COMPLAINT_HANDOFF_STATUSES[action]
        if target != current.status and target not in COMPLAINT_TRANSITIONS[current.status]:
            raise Conflict()
        if current.status == ComplaintStatus.APPROVED and current.case_id is None:
            current = await self._finish_approval(current)
        lock = current.version_lock if target == current.status else current.version_lock + 1
        event = HandoffEvent(
            handoff_id=content_hash({"complaint_id": complaint_id, "lock": lock, "action": action}),
            user_id=user_id,
            complaint_id=complaint_id,
            complaint_version=version,
            content_sha256=content_sha256,
            authority_id=authority_id or "",
            action=action,
            official_reference=reference,
            note=(note or "").strip() or None,
        )
        return await self.store.commit_handoff(event, target=target, expected_lock=current.version_lock)

    async def render_pdf(self, user_id: str, complaint_id: str, version: int | None = None) -> bytes:
        from haqmera.reports.legal_pdf import _render_complaint_with_evidence

        complaint = await self.get(user_id, complaint_id)
        selected = select_version(complaint.versions, complaint.current_version, version)
        evidence = await self.evidence(user_id, selected.content.evidence_ids, require_active=False)
        authority = verified_authority(self.registry, selected.content.authority_id)
        return await run_sync(
            partial(_render_complaint_with_evidence, complaint, selected, authority=authority, evidence=evidence),
            abandon_on_cancel=True,
        )


def _evidence_ids(value: object) -> list[str]:
    import re

    from haqmera.contracts.versioning import DOCUMENT_ID

    if (
        not isinstance(value, list)
        or len(value) > 50
        or any(not isinstance(identifier, str) or not re.fullmatch(DOCUMENT_ID, identifier) for identifier in value)
    ):
        raise InvalidRequest()
    return list(dict.fromkeys(value))
