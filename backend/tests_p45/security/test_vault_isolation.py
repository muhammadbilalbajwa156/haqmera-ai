import sys
from datetime import timedelta
from types import ModuleType

import pytest

from haqmera.evidence import vault as vault_module
from haqmera.schemas.common import utcnow
from haqmera.schemas.rights import ExtractedField
from haqmera.storage.rights_store import build_rights_store
from tests_p45.vault.fixtures import app as app
from tests_p45.vault.support import OTHER, PDF, PREFIX, UID, auth, grant, pdf, upload

BASE = f"{PREFIX}/evidence"


@pytest.fixture
def extraction(app, monkeypatch):
    client, repo, _ = app
    eid = upload(client).json()["data"]["evidence_id"]
    model = ModuleType("haqmera.automation.evidence_ai")
    calls = []

    async def extract_document(llm, data, content_type, category, language, ctx=None):
        calls.append((data, content_type, category, language))
        ctx.charge_model_call()
        return (
            [
                ExtractedField(name="worker_name", value="Worker", confidence="low", review="confirmed"),
                ExtractedField(name="payment_date", confidence="low", readable=False),
                ExtractedField(name="statement", value="Quoted statement", confidence="high"),
            ],
            ["field_unreadable"],
            1,
        )

    model.extract_document = extract_document
    monkeypatch.setitem(sys.modules, model.__name__, model)
    response = client.post(f"{BASE}/analyse", headers=auth(), json={"evidence_id": eid})
    assert response.status_code == 201, response.text
    return eid, response.json()["data"], calls, repo


@pytest.mark.parametrize(
    ("verb", "route"),
    (
        ("GET", "/{id}"),
        ("GET", "/{id}/url"),
        ("GET", "/{id}/download"),
        ("DELETE", "/{id}"),
        ("POST", "/{id}/extract"),
        ("POST", "/analyse"),
        ("POST", "/extractions/{xid}/review"),
    ),
)
def test_cross_user_idor_is_uniform_and_does_not_access_model_or_delete(extraction, app, verb, route):
    client, _, _ = app
    eid, proposal, calls, _ = extraction
    grant(client, OTHER)
    url = client.get(f"{BASE}/{eid}/url", headers=auth()).json()["data"]["url"]
    path = f"{BASE}{route.format(id=eid, xid=proposal['extraction_id'])}"
    if route.endswith("/download"):
        path = url
    body = {"evidence_id": eid} if route == "/analyse" else None
    if route.endswith("/review"):
        body = {"fields": [{"field_index": 0, "decision": "confirmed"}]}
    assert client.request(verb, path, json=body, headers=auth(OTHER)).status_code == 404
    assert len(calls) == 1
    assert client.get(f"{BASE}/{eid}", headers=auth()).status_code == 200


@pytest.mark.parametrize("attack", ["forged", "expired", "wrong-id", "anonymous"])
def test_download_tokens_are_expiring_signed_and_evidence_bound(app, monkeypatch, attack):
    client, _, _ = app
    now = utcnow()
    monkeypatch.setattr(vault_module, "utcnow", lambda: now)
    eid = upload(client).json()["data"]["evidence_id"]
    url = client.get(f"{BASE}/{eid}/url", headers=auth()).json()["data"]["url"]
    headers = auth()
    expected = 404
    if attack == "forged":
        url = url[:-1] + ("0" if url[-1] != "0" else "1")
    elif attack == "expired":
        monkeypatch.setattr(vault_module, "utcnow", lambda: now + timedelta(minutes=5))
    elif attack == "wrong-id":
        other_id = upload(client, data=pdf(b"new")).json()["data"]["evidence_id"]
        url = url.replace(eid, other_id)
    elif attack == "anonymous":
        headers, expected = {}, 401
    assert client.get(url, headers=headers).status_code == expected


@pytest.mark.parametrize(
    ("decisions", "expected"),
    (
        ([{"field_index": 1, "decision": "confirmed"}], 422),
        ([{"field_index": 1, "decision": "corrected"}], 422),
        ([{"field_index": 0, "decision": "confirmed", "corrected_value": "extra"}], 422),
        ([{"field_index": 9, "decision": "confirmed"}], 422),
        ([{"field_index": 0, "decision": "confirmed"}, {"field_index": 0, "decision": "rejected"}], 422),
    ),
)
def test_review_rejects_unreadable_conflicting_or_incomplete_choices(extraction, app, decisions, expected):
    client, _, _ = app
    _, proposal, _, _ = extraction
    path = f"{BASE}/extractions/{proposal['extraction_id']}/review"
    assert client.post(path, headers=auth(), json={"fields": decisions}).status_code == expected


def test_model_cannot_confirm_fields_and_worker_can_review_independently(extraction, app):
    client, _, _ = app
    eid, proposal, calls, repo = extraction
    assert proposal["status"] == "proposed" and all(f["review"] == "proposed" for f in proposal["fields"])
    assert proposal["fields"][0]["confidence"] == "low"
    assert calls[0][0] == PDF
    route = f"{BASE}/extractions/{proposal['extraction_id']}/review"
    first = {"fields": [{"field_index": 0, "decision": "confirmed"}]}
    partly = client.post(route, headers=auth(), json=first).json()["data"]
    assert partly["status"] == "proposed" and partly["fields"][0]["review"] == "confirmed"
    assert client.post(route, headers=auth(), json=first).json()["data"] == partly
    response = client.post(
        route,
        headers=auth(),
        json={
            "fields": [
                {"field_index": 1, "decision": "corrected", "corrected_value": "2026-11-01"},
                {"field_index": 2, "decision": "rejected"},
            ]
        },
    )
    assert response.status_code == 200
    assert response.json()["data"]["status"] == "reviewed"
    assert response.json()["data"]["fields"][1]["corrected_value"] == "2026-11-01"
    assert (
        client.post(route, headers=auth(), json={"fields": [{"field_index": 0, "decision": "rejected"}]}).status_code
        == 409
    )
    assert client.portal.call(build_rights_store(repo).get_evidence_item, UID, eid).extraction_ids == [
        proposal["extraction_id"]
    ]
    assert len(calls) == 1


def test_revoked_consent_blocks_analysis_and_review(extraction, app):
    client, _, _ = app
    eid, proposal, calls, _ = extraction
    grant(client, enabled=False)
    assert client.post(f"{BASE}/analyse", headers=auth(), json={"evidence_id": eid}).status_code == 403
    assert (
        client.post(
            f"{BASE}/extractions/{proposal['extraction_id']}/review",
            headers=auth(),
            json={
                "fields": [{"field_index": 0, "decision": "confirmed"}],
            },
        ).status_code
        == 403
    )
    assert len(calls) == 1


@pytest.mark.parametrize("result", [None, ([], [], -1), ([{"name": "unknown"}], [], 1)])
def test_invalid_extraction_is_never_persisted(app, monkeypatch, result):
    api, repo, _ = app
    eid = upload(api).json()["data"]["evidence_id"]
    module = ModuleType("haqmera.automation.evidence_ai")

    async def extract_document(*args, **kwargs):
        return result

    module.extract_document = extract_document
    monkeypatch.setitem(sys.modules, module.__name__, module)
    response = api.post(f"{BASE}/analyse", headers=auth(), json={"evidence_id": eid})
    assert response.json()["error"]["code"] == "INVALID_MODEL_OUTPUT"
    assert api.portal.call(build_rights_store(repo).list_extractions, UID) == []
