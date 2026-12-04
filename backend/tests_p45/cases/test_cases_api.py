import sys
from datetime import timedelta
from types import ModuleType

import pytest

from haqmera.cases.service import CaseService
from haqmera.contracts.versioning import content_hash
from haqmera.runtime.errors import Conflict, InvalidRequest, NotFound
from haqmera.schemas.common import pakistan_today
from haqmera.schemas.rights import ComplaintStatus
from haqmera.storage.rights_store import build_rights_store
from tests_p45.vault.fixtures import app as app
from tests_p45.vault.support import OTHER, PREFIX, UID, auth, complaint, grant, upload

BASE = f"{PREFIX}/cases"


@pytest.fixture
def tracked(app):
    client, repo, objects = app
    store = build_rights_store(repo)
    service = CaseService(store, objects)
    c = complaint(UID)
    c.versions[0].content_sha256 = c.approval.content_sha256 = content_hash(c.versions[0].content)
    client.portal.call(store.create_complaint, c)
    case = client.portal.call(service.create_from_complaint, UID, c.complaint_id)
    return c, case, service


@pytest.mark.parametrize(
    "status", [ComplaintStatus.DRAFT, ComplaintStatus.AWAITING_REVIEW, ComplaintStatus.PORTAL_OPENED]
)
def test_case_creation_requires_approved_current_version(app, status):
    client, repo, objects = app
    store = build_rights_store(repo)
    c = complaint(UID, status=status)
    client.portal.call(store.create_complaint, c)
    with pytest.raises(Conflict):
        client.portal.call(CaseService(store, objects).create_from_complaint, UID, c.complaint_id)


def test_stale_approval_hash_fails_case_creation_even_with_approved_status(app):
    client, repo, objects = app
    store = build_rights_store(repo)
    c = complaint(UID)
    c.approval.content_sha256 = "0" * 64
    client.portal.call(store.create_complaint, c)
    service = CaseService(store, objects)
    with pytest.raises(Conflict):
        client.portal.call(service.create_from_complaint, UID, c.complaint_id)
    with pytest.raises(NotFound):
        client.portal.call(service.create_from_complaint, OTHER, c.complaint_id)


@pytest.mark.parametrize(
    ("verb", "route", "body"),
    (
        ("GET", "", None),
        ("POST", "/evidence", {"evidence_id": "another-evidence"}),
        ("POST", "/follow-up", {"note": "Check paperwork"}),
        ("POST", "/status", {"status": "resolved"}),
        ("POST", "/external", {"status": "under_review", "note": "Reported by worker"}),
        ("GET", "/report", None),
        ("DELETE", "", None),
    ),
)
def test_other_users_cannot_use_any_case_route(app, tracked, verb, route, body):
    client, _, _ = app
    _, case, _ = tracked
    grant(client, OTHER)
    assert (
        client.request(
            verb, f"{BASE}/{case.case_id}{route}", headers={**auth(OTHER), "Idempotency-Key": "follow-up"}, json=body
        ).status_code
        == 404
    )
    assert client.get(BASE, headers=auth(OTHER)).json()["data"] == []
    assert client.get(f"{BASE}/{case.case_id}", headers=auth()).status_code == 200


def test_case_may_attach_only_active_worker_evidence_once(app, tracked):
    client, _, _ = app
    _, case, _ = tracked
    grant(client, OTHER)
    other_id = upload(client, OTHER).json()["data"]["evidence_id"]
    own = upload(client).json()["data"]["evidence_id"]
    path = f"{BASE}/{case.case_id}"
    assert client.post(f"{path}/evidence", headers=auth(), json={"evidence_id": other_id}).status_code == 404
    for _ in range(2):
        assert client.post(f"{path}/evidence", headers=auth(), json={"evidence_id": own}).json()["data"][
            "evidence_ids"
        ] == [own]
    assert [e["kind"] for e in client.get(path, headers=auth()).json()["data"]["timeline"]] == [
        "created",
        "evidence_attached",
    ]


def test_internal_state_machine_and_lists_do_not_infer_official_status(app, tracked):
    client, _, _ = app
    _, case, _ = tracked
    path = f"{BASE}/{case.case_id}/status"
    assert client.post(path, headers=auth(), json={"status": "closed"}).status_code == 409
    waiting = client.post(path, headers=auth(), json={"status": "waiting_authority"}).json()["data"]
    assert waiting["external_status"] == "not_submitted" and waiting["external_status_source"] == "none"
    assert [row["case_id"] for row in client.get(BASE, params={"status": "active"}, headers=auth()).json()["data"]] == [
        case.case_id,
    ]
    done = client.post(path, headers=auth(), json={"status": "resolved", "resolution": "Worker recorded a resolution"})
    assert done.json()["data"]["resolution"]
    assert client.get(BASE, params={"status": "active"}, headers=auth()).json()["data"] == []
    assert client.get(BASE, params={"status": "resolved"}, headers=auth()).json()["data"][0]["case_id"] == case.case_id
    assert client.post(path, headers=auth(), json={"status": "closed"}).status_code == 200
    assert client.post(path, headers=auth(), json={"status": "open"}).status_code == 409


def test_external_status_accepts_user_provenance_and_keeps_internal_status(app, tracked):
    client, _, _ = app
    c, case, service = tracked
    path = f"{BASE}/{case.case_id}"
    body = {
        "status": "reference_received",
        "note": "I received a reference",
        "official_reference": "REF-TEST",
        "version": 1,
        "content_sha256": c.versions[0].content_sha256,
    }
    assert client.post(f"{path}/external", headers=auth(), json={**body, "source": "integration"}).status_code == 422
    saved = client.post(f"{path}/external", headers=auth(), json=body).json()["data"]
    assert saved["external_status_source"] == "user" and saved["internal_status"] == "open"
    assert [e["kind"] for e in client.get(path, headers=auth()).json()["data"]["timeline"]] == [
        "created",
        "external_status_recorded",
        "reference_recorded",
    ]
    from functools import partial

    with pytest.raises(InvalidRequest):
        client.portal.call(
            partial(
                service.record_external,
                UID,
                case.case_id,
                "under_review",
                note="Synthetic",
                source="integration",
            )
        )


def test_report_passes_approved_snapshot_to_lazy_pdf_renderer(app, tracked, monkeypatch):
    client, _, _ = app
    c, case, _ = tracked
    module = ModuleType("haqmera.reports.legal_pdf")
    calls = []

    def render_case_report(case, events, complaint, *, language, evidence):
        calls.append((case, events, complaint, language))
        return b"%PDF-1.7\nCase report fixture"

    module.render_case_report = render_case_report
    monkeypatch.setitem(sys.modules, module.__name__, module)
    path = f"{BASE}/{case.case_id}"
    response = client.get(f"{path}/report", headers=auth(), params={"language": "ur"})
    assert response.status_code == 200 and response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")
    assert calls[0][2].current_version == c.current_version and calls[0][3] == "ur"
    assert client.get(path, headers=auth()).json()["data"]["timeline"][-1]["kind"] == "report_generated"


def test_past_follow_up_rejected_without_writing_notes(app, tracked):
    client, _, _ = app
    _, case, _ = tracked
    path = f"{BASE}/{case.case_id}"
    past = (pakistan_today() - timedelta(days=1)).isoformat()
    assert (
        client.post(
            f"{path}/follow-up",
            headers={**auth(), "Idempotency-Key": "follow-up"},
            json={
                "note": "Follow-up",
                "follow_up_date": past,
            },
        ).status_code
        == 422
    )
    assert len(client.get(path, headers=auth()).json()["data"]["timeline"]) == 1


def test_case_delete_is_idempotent_and_case_is_not_recreated(app, tracked):
    client, _, _ = app
    complaint, case, service = tracked
    path = f"{BASE}/{case.case_id}"
    assert client.delete(path, headers=auth()).status_code == 200
    assert client.delete(path, headers=auth()).status_code == 200
    assert client.get(path, headers=auth()).status_code == 404
    with pytest.raises(NotFound):
        client.portal.call(service.create_from_complaint, UID, complaint.complaint_id)
