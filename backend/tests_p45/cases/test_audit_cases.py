from datetime import timedelta
from functools import partial

from haqmera.cases.service import CaseService
from haqmera.schemas.common import pakistan_today
from haqmera.storage.rights_store import build_rights_store
from tests_p45.documents.test_services import pdf_text
from tests_p45.vault.fixtures import app as app
from tests_p45.vault.fixtures import storage as storage
from tests_p45.vault.support import PREFIX, UID, auth, complaint, evidence


def test_follow_up_retry_returns_original_after_case_resolves(app):
    client, repo, objects = app
    store = build_rights_store(repo)
    c = complaint(UID)
    client.portal.call(store.create_complaint, c)
    case = client.portal.call(CaseService(store, objects).create_from_complaint, UID, c.complaint_id)
    path = f"{PREFIX}/cases/{case.case_id}"
    body = {"note": "I was asked for papers", "documents_requested": True, "follow_up_date": str(pakistan_today())}
    headers = {**auth(), "Idempotency-Key": "operation-1"}
    first = client.post(f"{path}/follow-up", headers=headers, json=body)
    assert first.is_success
    retry = client.post(f"{path}/follow-up", headers=headers, json=body)
    assert retry.json()["data"] == first.json()["data"]
    assert client.post(f"{path}/follow-up", headers=headers, json={**body, "note": "Different"}).status_code == 409
    second = client.post(f"{path}/follow-up", headers={**headers, "Idempotency-Key": "operation-2"}, json=body)
    assert second.is_success
    assert client.post(f"{path}/status", headers=auth(), json={"status": "resolved"}).is_success
    assert client.post(f"{path}/follow-up", headers=headers, json=body).json()["data"] == first.json()["data"]
    reminders = client.portal.call(partial(repo.list_docs, UID, "reminders", limit=100))
    assert sum(item["kind"] == "documents_requested" for item in reminders) == 2
    detail = client.get(path, headers=auth()).json()["data"]
    assert sum(event["kind"] == "note_added" for event in detail["timeline"]) == 2


async def test_follow_up_replay_survives_date_rollover_and_new_store(storage, tmp_path, monkeypatch):
    from haqmera.storage.objects import LocalObjectStore

    store, repo, uid = storage
    c, _ = await store.create_complaint(complaint(uid))
    objects = LocalObjectStore(tmp_path)
    service = CaseService(store, objects)
    case = await service.create_from_complaint(uid, c.complaint_id)
    today = pakistan_today()
    body = {"follow_up_date": today, "documents_requested": True, "idempotency_key": "follow-up-1"}
    first = await service.add_note(uid, case.case_id, "Review requested documents", **body)
    monkeypatch.setattr("haqmera.cases.service.pakistan_today", lambda: today + timedelta(days=1))
    rebuilt = CaseService(build_rights_store(repo), objects)
    assert await rebuilt.add_note(uid, case.case_id, "Review requested documents", **body) == first
    assert len(await rebuilt.timeline(uid, case.case_id)) == 3


def test_case_pdf_lists_pinned_and_case_attachments_and_timeline_parameters(app, tmp_path):
    client, repo, objects = app
    store = build_rights_store(repo)
    pinned = evidence(UID, eid="pinned-receipt", data=b"pinned")
    attached = evidence(UID, eid="case-receipt", data=b"attached")
    for item in (pinned, attached):
        client.portal.call(store.put_evidence_item, item)
    c = complaint(UID, evidence_ids=[pinned.evidence_id, "missing-receipt"])
    client.portal.call(store.create_complaint, c)
    service = CaseService(store, objects)
    case = client.portal.call(service.create_from_complaint, UID, c.complaint_id)
    client.portal.call(service.attach_evidence, UID, case.case_id, attached.evidence_id)
    report = client.get(f"{PREFIX}/cases/{case.case_id}/report", headers=auth())
    assert report.is_success
    plain = pdf_text(report.content, tmp_path)
    complaint_part, remainder = plain.split("Case attachments", 1)
    case_part, timeline = remainder.split("Case timeline", 1)
    assert "Complaint attachments" in complaint_part
    assert pinned.evidence_id in complaint_part and pinned.sha256[:12] in complaint_part
    assert "missing-receipt" in complaint_part and "Metadata unavailable" in complaint_part
    assert attached.evidence_id in case_part and attached.sha256[:12] in case_part
    assert attached.evidence_id in timeline
