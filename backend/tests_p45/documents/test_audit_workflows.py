"""Regression coverage for complaint generation and version-bound worker actions."""

import pytest

from haqmera.complaints.service import ComplaintService
from haqmera.contracts.versioning import content_hash
from haqmera.runtime.errors import Conflict, Unavailable
from haqmera.storage.objects import LocalObjectStore
from tests_p45.vault.fixtures import app as app
from tests_p45.vault.fixtures import storage as storage
from tests_p45.vault.support import PREFIX, UID, auth, evidence

from .test_investigation import review


async def approved_draft(store, uid, tmp_path):
    service = ComplaintService(store, LocalObjectStore(tmp_path), None)
    draft = await service.generate(
        uid,
        review().model_copy(update={"user_id": uid}),
        language="en",
        authority_id=None,
        idempotency_key="generate-workflow",
        overrides={"worker_name": "Worker", "employer_name": "Employer"},
    )
    approved = await service.approve(
        uid, draft.complaint_id, version=1, content_sha256=draft.versions[0].content_sha256
    )
    return service, approved


def submit(service, row, *, action="submission_confirmed_by_user", reference=None):
    version = row.versions[-1]
    return service.handoff(
        row.user_id,
        row.complaint_id,
        action=action,
        authority_id=None,
        official_reference=reference,
        note=None,
        version=version.version,
        content_sha256=version.content_sha256,
    )


async def test_stale_handoff_and_reference_cannot_change_the_reapproved_case(storage, tmp_path):
    store, _, uid = storage
    service, first = await approved_draft(store, uid, tmp_path)
    edit = await service.update(uid, first.complaint_id, {"description": "Amended"}, base_lock=first.version_lock)
    second = await service.approve(uid, first.complaint_id, version=2, content_sha256=edit.versions[-1].content_sha256)
    with pytest.raises(Conflict):
        await submit(service, first)
    submitted = await submit(service, second)
    with pytest.raises(Conflict):
        await submit(service, first, action="reference_recorded", reference="Old client")
    assert await submit(service, second) == submitted
    case = await store.get_case(uid, first.case_id)
    assert (case.complaint_version, case.external_status) == (2, "submission_confirmed")
    handoffs = await store.list_handoffs(uid, first.complaint_id)
    assert [(event.complaint_version, event.action) for event in handoffs] == [(2, "submission_confirmed_by_user")]
    events = await store.list_case_events(uid, case.case_id)
    assert [event.complaint_version for event in events if event.kind == "handoff"] == [2]


async def test_failed_handoff_transaction_leaves_no_partial_projection(storage, tmp_path, monkeypatch):
    store, repo, uid = storage
    service, row = await approved_draft(store, uid, tmp_path)
    atomic = store._diary._atomic

    async def fail_before_commit(user, operation):
        async def apply(tx):
            await operation(tx)
            raise Unavailable()

        return await atomic(user, apply)

    monkeypatch.setattr(store._diary, "_atomic", fail_before_commit)
    with pytest.raises(Unavailable):
        await submit(service, row)
    assert await service.get(uid, row.complaint_id) == row
    assert await store.list_handoffs(uid, row.complaint_id) == []
    assert (await store.get_case(uid, row.case_id)).external_status == "not_submitted"
    assert all(event.kind != "handoff" for event in await store.list_case_events(uid, row.case_id))
    assert all(event["action"] != "submission_confirmed_by_user" for event in await repo.list_docs(uid, "audit"))
    monkeypatch.setattr(store._diary, "_atomic", atomic)
    assert (await submit(service, row)).status == "submission_confirmed"


async def test_submitted_status_and_reference_survive_amendment_and_follow_case_progress(storage, tmp_path):
    from haqmera.cases.service import CaseService

    store, _, uid = storage
    service, approved = await approved_draft(store, uid, tmp_path)
    await submit(service, approved)
    recorded = await submit(service, approved, action="reference_recorded", reference="WORKER-REF")
    with pytest.raises(Conflict):
        await store.update_complaint(
            recorded.model_copy(update={"status": "awaiting_review"}), expected_lock=recorded.version_lock
        )
    amended = await service.update(
        uid, approved.complaint_id, {"description": "Amended"}, base_lock=recorded.version_lock
    )
    assert (amended.status, amended.submitted_version, amended.current_version) == ("reference_received", 1, 2)
    assert amended.official_reference == "WORKER-REF"
    assert amended.approval is None
    await service.approve(uid, approved.complaint_id, version=2, content_sha256=amended.versions[-1].content_sha256)
    assert (await store.get_case(uid, amended.case_id)).complaint_version == 1
    cases = CaseService(store, service.objects)
    for status in ("under_review", "resolved"):
        await cases.record_external(uid, amended.case_id, status, note="Progress reported by worker")
        assert (await service.get(uid, approved.complaint_id)).status == status
    await cases.set_internal_status(uid, amended.case_id, "resolved")
    await cases.set_internal_status(uid, amended.case_id, "closed")
    assert (await service.get(uid, approved.complaint_id)).status == "closed"


def test_generation_replays_before_evidence_and_profile_defaults_change(app):
    client, repo, objects = app
    from haqmera.storage.rights_store import build_rights_store

    store = build_rights_store(repo)
    item = evidence(UID)
    client.portal.call(store.put_evidence_item, item)
    client.portal.call(objects.put, item.storage_path, b"fixture", item.content_type)
    investigation = review().model_copy(update={"user_id": UID, "evidence_ids": [item.evidence_id]})
    client.portal.call(store.put_investigation, investigation)
    path = f"{PREFIX}/complaints/generate"
    headers = {**auth(), "Idempotency-Key": "generate-retry"}
    body = {"investigation_id": investigation.investigation_id}
    first = client.post(path, headers=headers, json=body)
    assert first.status_code == 201
    assert client.delete(f"{PREFIX}/evidence/{item.evidence_id}", headers=auth()).is_success
    assert client.patch(f"{PREFIX}/preferences", headers=auth(), json={"language": "en"}).is_success
    retry = client.post(path, headers=headers, json=body)
    assert retry.status_code == 201, retry.text
    assert retry.json()["data"] == first.json()["data"]
    assert client.post(path, headers=headers, json={**body, "language": "en"}).status_code == 409
    assert client.post(path, headers={**headers, "Idempotency-Key": "fresh"}, json=body).status_code == 404


def test_openapi_handoff_only_advertises_supported_actions_and_requires_approval_binding(app):
    spec = app[0].get("/openapi.json").json()
    schema = spec["components"]["schemas"]
    handoff = schema["HandoffRequest"]
    action = handoff["properties"]["action"]
    if "$ref" in action:
        action = schema[action["$ref"].split("/")[-1]]
    assert set(action["enum"]) == {"portal_opened", "handoff_attempted", "submission_confirmed_by_user"}
    for name in ("HandoffRequest", "ReferenceRequest"):
        assert {"version", "content_sha256"} <= set(schema[name]["required"])


def test_binding_cannot_be_omitted_or_forged_on_http_route(app):
    client, repo, _ = app
    from haqmera.storage.rights_store import build_rights_store
    from tests_p45.vault.support import complaint

    row = complaint(UID)
    version = row.versions[0]
    version.content_sha256 = row.approval.content_sha256 = content_hash(version.content)
    store = build_rights_store(repo)
    client.portal.call(store.create_complaint, row)
    path = f"{PREFIX}/complaints/{row.complaint_id}/handoff"
    body = {"action": "submission_confirmed_by_user"}
    assert client.post(path, headers=auth(), json=body).status_code == 422
    assert client.post(path, headers=auth(), json={**body, "version": 1, "content_sha256": "0" * 64}).status_code == 409
    assert client.post(
        path, headers=auth(), json={**body, "version": 1, "content_sha256": version.content_sha256}
    ).is_success


async def test_legacy_generation_replays_with_initial_defaults_and_removed_evidence(storage, tmp_path):
    from functools import partial

    from haqmera.runtime.errors import IdempotencyConflict
    from haqmera.schemas.rights import Complaint, ComplaintContent, ComplaintVersion
    from haqmera.storage.records import key_digest

    store, _, uid = storage
    item = evidence(uid)
    await store.put_evidence_item(item)
    investigation = review().model_copy(update={"user_id": uid, "evidence_ids": [item.evidence_id]})
    await store.put_investigation(investigation)
    initial = ComplaintContent(
        language="ur",
        worker_name="Worker",
        employer_name="",
        description="",
        requested_resolution="",
        issue=investigation.issue,
        evidence_ids=[item.evidence_id],
    )
    legacy = Complaint(
        complaint_id="legacy-complaint",
        user_id=uid,
        status="awaiting_review",
        current_version=1,
        idempotency_key=key_digest("legacy-generation"),
        versions=[
            ComplaintVersion(
                version=1,
                content=initial,
                investigation_id=investigation.investigation_id,
                content_sha256=content_hash(initial),
            )
        ],
    )
    await store.create_complaint(legacy)
    await store.soft_delete_evidence(uid, item.evidence_id, None)
    service = ComplaintService(store, LocalObjectStore(tmp_path), None)

    async def default_language():
        pytest.fail("Retry should use the initial language")

    generate = partial(
        service.generate,
        uid,
        investigation.investigation_id,
        language=None,
        authority_id=None,
        idempotency_key="legacy-generation",
        default_language=default_language,
    )
    assert await generate(overrides={"worker_name": "Worker"}) == legacy
    with pytest.raises(IdempotencyConflict):
        await generate(overrides={"worker_name": "Someone else"})


async def test_preexisting_submitted_record_keeps_its_reference_when_amended(storage, tmp_path):
    from haqmera.schemas.rights import ComplaintStatus, HandoffEvent
    from tests_p45.vault.support import complaint

    store, _, uid = storage
    legacy = complaint(uid)
    version = legacy.versions[0]
    version.content_sha256 = legacy.approval.content_sha256 = content_hash(version.content)
    legacy.status = ComplaintStatus.REFERENCE_RECEIVED
    legacy.official_reference = "LEGACY-REF"
    await store.create_complaint(legacy)
    await store.add_handoff(
        HandoffEvent(
            handoff_id=content_hash({"complaint_id": legacy.complaint_id, "lock": 0, "action": "reference_recorded"}),
            user_id=uid,
            complaint_id=legacy.complaint_id,
            complaint_version=1,
            authority_id="",
            action="reference_recorded",
            official_reference=legacy.official_reference,
        )
    )
    service = ComplaintService(store, LocalObjectStore(tmp_path), None)
    amended = await service.update(uid, legacy.complaint_id, {"description": "An amendment"}, base_lock=0)
    assert amended.status == ComplaintStatus.REFERENCE_RECEIVED
    assert amended.official_reference == legacy.official_reference
    assert amended.submitted_version == 1 and amended.current_version == 2
    assert amended.approvals_history == [legacy.approval]
