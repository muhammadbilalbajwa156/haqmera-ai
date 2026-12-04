"""Worker-owned case transitions and append-only timeline entries."""

import asyncio
from datetime import UTC, date, datetime
from functools import partial
from typing import Literal
from uuid import uuid4

from anyio.to_thread import run_sync

from haqmera.automation.case_reminders import KARACHI, REMINDER_TIME
from haqmera.contracts.versioning import content_hash
from haqmera.core.phase3 import ObjectStore
from haqmera.core.phase45 import RightsStore
from haqmera.runtime.errors import Conflict, InvalidRequest, NotFound, NotImplementedFeature
from haqmera.runtime.idempotency import validate_key
from haqmera.schemas.common import pakistan_today, utcnow
from haqmera.schemas.diary import ReminderKind
from haqmera.schemas.rights import Case, CaseEvent, CaseExternalStatus, CaseInternalStatus
from haqmera.storage.rights_store import ACTIVE_CASES, RESOLVED_CASES, approved_version, case_id_for

_INTERNAL_TRANSITIONS = {
    CaseInternalStatus.OPEN: {
        CaseInternalStatus.AWAITING_USER,
        CaseInternalStatus.WAITING_AUTHORITY,
        CaseInternalStatus.RESOLVED,
    },
    CaseInternalStatus.AWAITING_USER: {
        CaseInternalStatus.OPEN,
        CaseInternalStatus.WAITING_AUTHORITY,
        CaseInternalStatus.RESOLVED,
    },
    CaseInternalStatus.WAITING_AUTHORITY: {
        CaseInternalStatus.OPEN,
        CaseInternalStatus.AWAITING_USER,
        CaseInternalStatus.RESOLVED,
    },
    CaseInternalStatus.RESOLVED: {CaseInternalStatus.CLOSED, CaseInternalStatus.OPEN},
    CaseInternalStatus.CLOSED: set(),
}


class CaseService:
    def __init__(self, store: RightsStore, objects: ObjectStore) -> None:
        self.store = store
        self.objects = objects

    async def create_from_complaint(self, user_id: str, complaint_id: str) -> Case:
        case_id = case_id_for(complaint_id)
        find = getattr(self.store, "get_case_for_complaint", None)
        existing = await find(user_id, complaint_id) if find else await self.store.get_case(user_id, case_id)
        if existing is not None and existing.user_id == user_id:
            return existing
        complaint = await self.store.get_complaint(user_id, complaint_id)
        if complaint is None or complaint.user_id != user_id:
            raise NotFound()
        version = approved_version(complaint)
        case = Case(
            case_id=case_id,
            user_id=user_id,
            complaint_id=complaint_id,
            complaint_version=version.version,
            category=version.content.issue,
            employment_id=complaint.employment_id,
            investigation_id=version.investigation_id,
            authority_id=complaint.authority_id or version.content.authority_id,
            evidence_ids=version.content.evidence_ids,
        )
        case, _ = await self.store.create_case(case)
        return case

    async def get(self, user_id: str, case_id: str) -> Case:
        case = await self.store.get_case(user_id, case_id)
        if case is None or case.user_id != user_id:
            raise NotFound()
        return case

    async def timeline(self, user_id: str, case_id: str) -> list[CaseEvent]:
        await self.get(user_id, case_id)
        return await self.store.list_case_events(user_id, case_id)

    @staticmethod
    def _event(
        case: Case,
        kind: str,
        *,
        note: str | None = None,
        actor: Literal["user", "system"] = "user",
        **params: str,
    ) -> CaseEvent:
        return CaseEvent(
            event_id=uuid4().hex,
            user_id=case.user_id,
            case_id=case.case_id,
            complaint_version=case.complaint_version,
            kind=kind,
            actor=actor,
            detail_key=f"case_{kind}",
            note=note,
            params=params,
        )

    async def _update(
        self,
        old: Case,
        changes: dict,
        events: tuple[CaseEvent, ...],
        *,
        attach: str | None = None,
        reminders: tuple[tuple[ReminderKind, datetime, str], ...] = (),
        follow_up: tuple[str, str] | None = None,
        approval_binding: tuple[int, str] | None = None,
    ) -> Case:
        new = Case.model_validate({**old.model_dump(), **changes, "updated_at": utcnow()})
        return await self.store.update_case(
            new,
            expected_updated_at=old.updated_at,
            events=events,
            attach=attach,
            reminders=reminders,
            follow_up=follow_up,
            approval_binding=approval_binding,
        )

    async def attach_evidence(self, user_id: str, case_id: str, evidence_id: str) -> Case:
        case = await self.get(user_id, case_id)
        item = await self.store.get_evidence_item(user_id, evidence_id)
        if item is None or item.status != "active" or item.user_id != user_id or item.scan_status == "infected":
            raise NotFound()
        if evidence_id in case.evidence_ids:
            return case
        if case.internal_status not in ACTIVE_CASES or len(case.evidence_ids) >= 100:
            raise Conflict()
        return await self._update(
            case,
            {"evidence_ids": [*case.evidence_ids, evidence_id]},
            (self._event(case, "evidence_attached", evidence_id=evidence_id),),
            attach=evidence_id,
        )

    async def add_note(
        self,
        user_id: str,
        case_id: str,
        note: str,
        *,
        follow_up_date: date | None = None,
        documents_requested: bool = False,
        idempotency_key: str | None = None,
    ) -> Case:
        follow_up = None
        if idempotency_key is not None:
            key = validate_key(idempotency_key)
            fingerprint = content_hash(
                {
                    "note": note,
                    "follow_up_date": follow_up_date.isoformat() if follow_up_date else None,
                    "documents_requested": documents_requested,
                }
            )
            replay = await self.store.replay_case_follow_up(user_id, case_id, key, fingerprint)
            if replay is not None:
                return replay
            follow_up = (key, fingerprint)
        case = await self.get(user_id, case_id)
        if case.internal_status not in ACTIVE_CASES:
            raise Conflict()
        if not note.strip() or len(note) > 1000 or (follow_up_date and follow_up_date < pakistan_today()):
            raise InvalidRequest()
        events = [self._event(case, "note_added", note=note)]
        changes = {}
        reminders = []
        if follow_up_date is not None:
            changes["next_follow_up"] = follow_up_date
            events.append(self._event(case, "follow_up_scheduled", date=follow_up_date.isoformat()))
            due = datetime.combine(follow_up_date, REMINDER_TIME, KARACHI).astimezone(UTC)
            reminders.append((ReminderKind.CASE_FOLLOW_UP, max(due, utcnow()), follow_up_date.isoformat()))
        if documents_requested:
            reminders.append((ReminderKind.DOCUMENTS_REQUESTED, utcnow(), events[0].event_id))
        return await self._update(case, changes, tuple(events), reminders=tuple(reminders), follow_up=follow_up)

    async def set_internal_status(
        self,
        user_id: str,
        case_id: str,
        status: CaseInternalStatus,
        *,
        note: str | None = None,
        resolution: str | None = None,
    ) -> Case:
        status = CaseInternalStatus(status)
        case = await self.get(user_id, case_id)
        if status == case.internal_status and note is None and (resolution is None or resolution == case.resolution):
            return case
        if status not in _INTERNAL_TRANSITIONS[case.internal_status]:
            raise Conflict()
        if resolution is not None and status != CaseInternalStatus.RESOLVED:
            raise InvalidRequest()
        changes = {"internal_status": status}
        if status in RESOLVED_CASES:
            changes["next_follow_up"] = None
        if status == CaseInternalStatus.RESOLVED:
            changes["resolution"] = resolution
        elif status == CaseInternalStatus.OPEN:
            changes["resolution"] = None
        return await self._update(case, changes, (self._event(case, "status_changed", note=note, status=status.value),))

    async def record_external(
        self,
        user_id: str,
        case_id: str,
        status: CaseExternalStatus,
        *,
        note: str,
        source: Literal["user"] = "user",
        official_reference: str | None = None,
        version: int | None = None,
        content_sha256: str | None = None,
    ) -> Case:
        status = CaseExternalStatus(status)
        if source != "user" or not note.strip() or len(note) > 1000:
            raise InvalidRequest()
        if status == CaseExternalStatus.REFERENCE_RECEIVED and not official_reference:
            # An earlier report can supply the reference.
            current = await self.get(user_id, case_id)
            if not current.official_reference:
                raise InvalidRequest()
        else:
            current = await self.get(user_id, case_id)
        if current.internal_status == CaseInternalStatus.CLOSED:
            raise Conflict()
        if (version is None) != (content_sha256 is None):
            raise InvalidRequest()
        approval_binding = (version, content_sha256) if version is not None and content_sha256 is not None else None
        changes = {"external_status": status, "external_status_source": "user"}
        events = [self._event(current, "external_status_recorded", note=note, status=status.value, source=source)]
        if official_reference is not None:
            if not official_reference.strip() or status == CaseExternalStatus.NOT_SUBMITTED:
                raise InvalidRequest()
            changes["official_reference"] = official_reference
            events.append(self._event(current, "reference_recorded", source=source))
        if status == CaseExternalStatus.NOT_SUBMITTED:
            changes["official_reference"] = None
        return await self._update(current, changes, tuple(events), approval_binding=approval_binding)

    async def report_pdf(
        self,
        user_id: str,
        case_id: str,
        *,
        language: Literal["ur", "en"] | None = None,
    ) -> bytes:
        case = await self.get(user_id, case_id)
        complaint = await self.store.get_complaint(user_id, case.complaint_id)
        if complaint is None or complaint.user_id != user_id:
            raise NotFound()
        version = next((v for v in complaint.versions if v.version == case.complaint_version), None)
        if version is None:
            raise NotFound()
        try:
            from haqmera.reports.legal_pdf import render_case_report
        except ModuleNotFoundError as exc:
            if exc.name == "haqmera.reports.legal_pdf":
                raise NotImplementedFeature() from None
            raise

        # The report uses the version the case currently tracks.
        snapshot = complaint.model_copy(update={"versions": [version]})
        ids = dict.fromkeys([*version.content.evidence_ids, *case.evidence_ids])
        events, evidence = await asyncio.gather(
            self.store.list_case_events(user_id, case_id),
            asyncio.gather(*(self.store.get_evidence_item(user_id, identifier) for identifier in ids)),
        )
        data = await run_sync(
            partial(
                render_case_report,
                case,
                events,
                snapshot,
                language=language or version.content.language,
                evidence=[item for item in evidence if item is not None],
            ),
            abandon_on_cancel=True,
        )
        await self.store.add_case_event(self._event(case, "report_generated", actor="system"))
        return data

    async def delete(self, user_id: str, case_id: str) -> None:
        await self.store.delete_case(user_id, case_id)
