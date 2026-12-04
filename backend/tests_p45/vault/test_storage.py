import asyncio
from datetime import date
from uuid import uuid4

import pytest

from haqmera.cases.service import CaseService
from haqmera.runtime.errors import Conflict, IdempotencyConflict, InvalidRequest, NotFound
from haqmera.schemas.common import utcnow
from haqmera.schemas.diary import Evidence, EvidenceKind
from haqmera.schemas.rights import (
    CaseInternalStatus,
    ComplaintStatus,
    EmploymentAssessment,
    EvidenceExtraction,
    ExtractedField,
    HandoffEvent,
    Investigation,
)
from haqmera.storage.diary import DiaryRepository
from haqmera.storage.objects import LocalObjectStore, user_prefix
from haqmera.storage.rights_store import evidence_access
from tests_p45.vault.fixtures import storage as storage
from tests_p45.vault.support import PDF, complaint, evidence

DAY = date(2026, 11, 30)


async def test_assessment_is_immutable_and_private(storage):
    store, _, uid = storage
    item = EmploymentAssessment(
        assessment_id="assessment-one",
        user_id=uid,
        employment_id=None,
        period_start=DAY,
        period_end=DAY,
        jurisdiction=None,
    )
    await store.put_assessment(item)
    await store.put_assessment(item)
    assert await store.get_assessment(uid, item.assessment_id) == item
    assert await store.get_assessment(f"{uid}-other", item.assessment_id) is None
    with pytest.raises(Conflict):
        await store.put_assessment(item.model_copy(update={"missing": ["pay"]}))


async def test_investigation_creates_one_durable_reminder(storage):
    store, repo, uid = storage
    inv = Investigation(
        investigation_id="investigation-one",
        user_id=uid,
        employment_id=None,
        issue="unpaid_wages",
        period_start=DAY,
        period_end=DAY,
        missing_evidence=["bank_record"],
    )
    await store.put_investigation(inv)
    await store.put_investigation(inv)
    assert await store.get_investigation(uid, inv.investigation_id) == inv
    reminders = await DiaryRepository(repo).list_reminders(uid)
    assert [r.kind.value for r in reminders] == ["evidence_missing"]
    assert await store.get_investigation(f"{uid}-other", inv.investigation_id) is None


async def test_evidence_hash_dedupe_under_concurrency_scoped_by_worker(storage):
    store, _, uid = storage
    proposals = [evidence(uid) for _ in range(20)]
    result = await asyncio.gather(*(store.put_evidence_item(item) for item in proposals))
    assert sum(created for _, created in result) == 1
    assert len({item.evidence_id for item, _ in result}) == 1
    assert (await store.put_evidence_item(evidence(f"{uid}-other")))[1]
    assert len(await store.list_evidence_items(uid)) == 1


async def test_concurrent_case_creation_has_one_case_event_and_audit(storage, tmp_path):
    store, repo, uid = storage
    c, _ = await store.create_complaint(complaint(uid))
    service = CaseService(store, LocalObjectStore(tmp_path))
    results = await asyncio.gather(*(service.create_from_complaint(uid, c.complaint_id) for _ in range(20)))
    assert len({result.case_id for result in results}) == 1
    assert await store.list_cases(uid, active=True) == [results[0]]
    assert [e.kind for e in await service.timeline(uid, results[0].case_id)] == ["created"]
    audits = await repo.list_docs(uid, "audit")
    assert [a["action"] for a in audits] == ["case_created"]


async def test_case_cas_rejects_stale_writes(storage, tmp_path):
    store, _, uid = storage
    c, _ = await store.create_complaint(complaint(uid))
    service = CaseService(store, LocalObjectStore(tmp_path))
    case = await service.create_from_complaint(uid, c.complaint_id)
    first = await store.update_case(
        case.model_copy(update={"internal_status": CaseInternalStatus.AWAITING_USER}),
        expected_updated_at=case.updated_at,
    )
    assert first.updated_at > case.updated_at
    with pytest.raises(Conflict):
        await store.update_case(case, expected_updated_at=case.updated_at)
    assert await store.get_case(uid, case.case_id) == first


async def test_complaint_idempotency_checks_payload_and_returns_committed_version(storage):
    store, _, uid = storage
    c = complaint(uid, status=ComplaintStatus.DRAFT, key="write-once")
    assert (await store.create_complaint(c))[1]
    updated = await store.update_complaint(
        c.model_copy(update={"status": ComplaintStatus.AWAITING_REVIEW}),
        expected_lock=0,
    )
    assert updated.version_lock == 1
    retry = c.model_copy(update={"complaint_id": uuid4().hex})
    assert await store.create_complaint(retry) == (updated, False)
    different = c.model_copy(update={"employment_id": "other-job"})
    with pytest.raises(IdempotencyConflict):
        await store.create_complaint(different)
    with pytest.raises(Conflict):
        await store.update_complaint(c, expected_lock=0)


async def test_legacy_mapping_and_dedupe_without_migration(storage):
    store, repo, uid = storage
    item = evidence(uid)
    old = Evidence(
        **item.model_dump(include={"user_id", "evidence_id", "sha256", "storage_path", "size_bytes", "content_type"}),
        kind=EvidenceKind.PAYMENT_SCREENSHOT,
    )
    await DiaryRepository(repo).put_evidence(old)
    found = await store.get_evidence_item(uid, old.evidence_id)
    assert found.category.value == "bank_transfer"
    assert await store.list_evidence_items(uid, category="bank_transfer") == [found]
    assert await store.list_evidence_items(uid, category="document") == []
    assert await store.put_evidence_item(evidence(uid)) == (found, False)
    assert await DiaryRepository(repo).get_evidence(uid, old.evidence_id) == old


async def test_indexed_evidence_pagination_preserves_filter_and_owner(storage):
    store, _, uid = storage
    for eid in ("vault-ddd", "vault-aaa", "vault-ccc", "vault-bbb"):
        item = evidence(uid, eid=eid, data=PDF + eid.encode())
        await store.put_evidence_item(item)
    await store.put_evidence_item(evidence(f"{uid}-other", eid="vault-abc"))
    first = await store.list_evidence_items(uid, category="document", limit=2)
    rest = await store.list_evidence_items(uid, category="document", after=first[-1].evidence_id, limit=2)
    assert [item.evidence_id for item in first + rest] == ["vault-aaa", "vault-bbb", "vault-ccc", "vault-ddd"]


async def test_delete_preserves_audit_and_allows_only_new_generation(storage):
    store, _, uid = storage
    item, _ = await store.put_evidence_item(evidence(uid))
    await store.soft_delete_evidence(uid, item.evidence_id, "request-one")
    await store.soft_delete_evidence(uid, item.evidence_id, "request-two")
    assert await store.list_evidence_items(uid) == []
    deleted = (await store.list_evidence_items(uid, include_deleted=True))[0]
    assert deleted.status == "deleted" and deleted.deleted_at is not None
    replacement, created = await store.put_evidence_item(evidence(uid))
    assert created and replacement.evidence_id != item.evidence_id
    log = await store.list_evidence_access(uid, item.evidence_id)
    assert [(entry.action, entry.request_id) for entry in log] == [("delete", "request-one"), ("upload", None)]


async def test_extraction_write_fences_deleted_or_cross_owner_evidence(storage):
    store, _, uid = storage
    item, _ = await store.put_evidence_item(evidence(uid))
    extraction = EvidenceExtraction(
        extraction_id="extraction-one", user_id=uid, evidence_id=item.evidence_id, model_calls=0
    )
    with pytest.raises(NotFound):
        await store.put_extraction(extraction.model_copy(update={"user_id": f"{uid}-other"}))
    await store.put_extraction(extraction)
    assert await store.list_extractions(uid, evidence_id=item.evidence_id) == [extraction]
    assert (await store.get_evidence_item(uid, item.evidence_id)).extraction_ids == [extraction.extraction_id]
    await store.soft_delete_evidence(uid, item.evidence_id, None)
    assert await store.list_extractions(uid, evidence_id=item.evidence_id) == []
    with pytest.raises(NotFound):
        await store.put_extraction(extraction.model_copy(update={"extraction_id": "another-extraction"}))


async def test_extraction_cannot_start_reviewed(storage):
    store, _, uid = storage
    item, _ = await store.put_evidence_item(evidence(uid))
    ready = EvidenceExtraction(
        extraction_id="extraction-one",
        user_id=uid,
        evidence_id=item.evidence_id,
        model_calls=0,
        status="reviewed",
        fields=[
            ExtractedField(
                name="worker_name", value="Worker", confidence="high", review="confirmed", reviewed_at=utcnow()
            )
        ],
    )
    with pytest.raises(InvalidRequest):
        await store.put_extraction(ready)


async def test_handoff_and_access_filters_are_bounded(storage):
    store, _, uid = storage
    c, _ = await store.create_complaint(complaint(uid))
    event = HandoffEvent(
        handoff_id="handoff-one",
        user_id=uid,
        complaint_id=c.complaint_id,
        complaint_version=1,
        authority_id="authority-one",
        action="portal_opened",
    )
    await store.add_handoff(event)
    await store.add_handoff(event)
    assert await store.list_handoffs(uid, c.complaint_id) == [event]
    item, _ = await store.put_evidence_item(evidence(uid))
    for _ in range(3):
        await store.add_evidence_access(evidence_access(uid, item.evidence_id, "view_metadata"))
    assert len(await store.list_evidence_access(uid, item.evidence_id, limit=2)) == 2
    assert await store.list_evidence_access(f"{uid}-other", item.evidence_id) == []


async def test_case_attachment_updates_both_records_and_timeline(storage, tmp_path):
    store, _, uid = storage
    service = CaseService(store, LocalObjectStore(tmp_path))
    c, _ = await store.create_complaint(complaint(uid))
    case = await service.create_from_complaint(uid, c.complaint_id)
    item, _ = await store.put_evidence_item(evidence(uid))
    assert (await service.attach_evidence(uid, case.case_id, item.evidence_id)).evidence_ids == [item.evidence_id]
    await service.attach_evidence(uid, case.case_id, item.evidence_id)
    assert (await store.get_evidence_item(uid, item.evidence_id)).case_ids == [case.case_id]
    assert [e.kind for e in await service.timeline(uid, case.case_id)] == ["created", "evidence_attached"]
    await service.delete(uid, case.case_id)
    assert (await store.get_evidence_item(uid, item.evidence_id)).case_ids == []
    assert await store.list_cases(uid) == []


async def test_contract_versions_compare_and_set_preserves_pdf_metadata(storage):
    from tests_p45.vault.support import contract

    store, _, uid = storage
    c = contract(uid)
    await store.create_contract(c)
    first = c.versions[0].model_copy(update={"pdf_path": f"reports/{uid}/contract-v1"})
    await store.update_contract(c.model_copy(update={"versions": [first]}), expected_version=1)
    next_version = c.versions[0].model_copy(update={"version": 2})
    saved = await store.update_contract(
        c.model_copy(update={"current_version": 2, "versions": [c.versions[0], next_version]}),
        expected_version=1,
    )
    assert saved.versions[0].pdf_path == first.pdf_path
    assert (await store.list_contracts(uid))[0].current_version == 2
    with pytest.raises(Conflict):
        await store.update_contract(c, expected_version=1)
    assert await store.get_contract(f"{uid}-other", c.contract_id) is None


async def test_one_time_reminder_delivery_is_atomic_with_case_and_worker_preferences(storage, tmp_path):
    from datetime import timedelta

    from haqmera.automation.reminders import run_due_reminders
    from haqmera.schemas.common import pakistan_today
    from haqmera.schemas.domain import WorkerProfile

    store, repo, uid = storage
    profile = WorkerProfile(user_id=uid, consents={"store_wage_records": True})
    await repo.upsert_profile(profile, expected_version=None)
    diary = DiaryRepository(repo)
    c, _ = await store.create_complaint(complaint(uid))
    service = CaseService(store, LocalObjectStore(tmp_path))
    case = await service.create_from_complaint(uid, c.complaint_id)
    await service.add_note(uid, case.case_id, "Scheduled by worker", follow_up_date=pakistan_today())
    now = utcnow() + timedelta(days=1)
    first, second = await asyncio.gather(run_due_reminders(diary, repo, now), run_due_reminders(diary, repo, now))
    assert first["notified"] + second["notified"] == 1
    assert [n.message_key for n in await diary.list_notifications(uid)] == ["case_follow_up"]


async def test_legacy_and_modern_transactions_contend_on_same_evidence_digest(storage):
    store, _, uid = storage
    modern = evidence(uid)
    old = Evidence(
        evidence_id=modern.sha256,
        user_id=uid,
        sha256=modern.sha256,
        storage_path=f"{user_prefix('evidence', uid)}{modern.sha256}",
        kind=EvidenceKind.SALARY_RECEIPT,
        size_bytes=modern.size_bytes,
        content_type="application/pdf",
    )
    from haqmera.schemas.domain import WorkerProfile

    await store.repo.upsert_profile(
        WorkerProfile(user_id=uid, consents={"store_wage_records": True}), expected_version=None
    )
    legacy, (vault, _) = await asyncio.gather(
        store.register_legacy_evidence(old, "legacy-key", "synthetic-request"), store.put_evidence_item(modern)
    )
    assert legacy.evidence_id == vault.evidence_id
    assert len(await store.list_evidence_items(uid)) == 1


async def test_recorded_handoff_adds_one_case_timeline_event_without_implying_external_progress(storage, tmp_path):
    store, _, uid = storage
    c, _ = await store.create_complaint(complaint(uid))
    service = CaseService(store, LocalObjectStore(tmp_path))
    case = await service.create_from_complaint(uid, c.complaint_id)
    handoff = HandoffEvent(
        handoff_id="handoff-one",
        user_id=uid,
        complaint_id=c.complaint_id,
        complaint_version=1,
        authority_id="authority-one",
        action="portal_opened",
    )
    await store.add_handoff(handoff)
    await store.add_handoff(handoff)
    assert [row.kind for row in await service.timeline(uid, case.case_id)] == ["created", "handoff"]
    assert (await service.get(uid, case.case_id)).external_status_source == "none"
