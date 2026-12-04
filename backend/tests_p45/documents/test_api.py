"""Document routers using the application's real bearer authentication and request boundary."""

import sys
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from haqmera.api.complaints import router as complaint_router
from haqmera.api.contracts import router as contract_router
from haqmera.config import Settings
from haqmera.main import create_app
from haqmera.schemas.common import pakistan_today
from haqmera.security.dev_tokens import mint_token
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.objects import LocalObjectStore

from .support import (
    AUTHORITY,
    CONTRACT_FIELDS,
    DAY,
    EVIDENCE,
    JOB,
    OTHER,
    USER,
    FixtureRegistry,
    MemoryRightsStore,
    evidence,
    module,
)

SIGNING_KEY = "fixture-use-only-not-a-production-key"
KEY = {"Idempotency-Key": "complaint-test-request"}
BASE = "/api/v1"
BINDING = {"version": 1, "content_sha256": "a" * 64}
PERIOD = {"issue": "unpaid_wages", "start": DAY.isoformat(), "end": DAY.isoformat()}


def auth(user=USER):
    return {"Authorization": f"Bearer {mint_token(user, SIGNING_KEY)}"}


def data(response, expected=200):
    assert response.status_code == expected, response.text
    return response.json()["data"]


@pytest.fixture
def api(monkeypatch, tmp_path):
    store = MemoryRightsStore()
    registry = FixtureRegistry()
    monkeypatch.setitem(
        sys.modules,
        "haqmera.storage.rights_store",
        module("haqmera.storage.rights_store", build_rights_store=lambda _: store),
    )
    monkeypatch.setitem(
        sys.modules, "haqmera.legal.registry", module("haqmera.legal.registry", load_registry=lambda: registry)
    )
    monkeypatch.setitem(sys.modules, "haqmera.legal.assessment", None)
    monkeypatch.setitem(sys.modules, "haqmera.cases.service", None)
    monkeypatch.setitem(sys.modules, "haqmera.evidence.vault", None)
    # A regression that touches the model seam fails immediately.
    monkeypatch.setattr(
        "haqmera.models.factory.build_llm_client",
        lambda *args, **kwargs: pytest.fail("A document route attempted to construct an LLM client"),
    )
    settings = Settings(
        environment="test",
        ai_provider="disabled",
        storage_backend="local-dev",
        auth_mode="dev",
        dev_auth_secret=SIGNING_KEY,
        rate_limit_per_minute=200,
    )
    app = create_app(settings, repo=LocalDevRepository())
    app.state.services.objects = LocalObjectStore(tmp_path)
    app.include_router(contract_router, prefix=BASE)
    app.include_router(complaint_router, prefix=BASE)
    with TestClient(app) as client:
        for uid in (USER, OTHER):
            response = client.patch(
                f"{BASE}/profile/consents",
                headers=auth(uid),
                json={
                    "consents": {
                        "store_wage_records": True,
                        "store_employment_details": True,
                        "store_profile_details": True,
                    }
                },
            )
            assert response.status_code == 200
        yield client, store


def make_contract(client):
    return data(
        client.post(f"{BASE}/contracts/generate", headers=auth(), json={"fields": CONTRACT_FIELDS, "language": "en"}),
        201,
    )


def make_investigation(client, **changes):
    return data(client.post(f"{BASE}/complaints/investigate", headers=auth(), json={**PERIOD, **changes}), 201)


def make_complaint(client, investigation=None, **changes):
    investigation = investigation or make_investigation(client)
    return data(
        client.post(
            f"{BASE}/complaints/generate",
            headers={**auth(), **KEY},
            json={
                "investigation_id": investigation["investigation_id"],
                "language": "en",
                "overrides": {"worker_name": "Sample Worker", "employer_name": "Sample Employer"},
                **changes,
            },
        ),
        201,
    )


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("POST", "/contracts/generate", {"fields": CONTRACT_FIELDS}),
        ("GET", "/contracts", None),
        ("GET", "/contracts/contract-fixture", None),
        ("PATCH", "/contracts/contract-fixture", {"base_version": 1, "fields": {"job_title": "Updated"}}),
        ("GET", "/contracts/contract-fixture/pdf", None),
        ("POST", "/contracts/contract-fixture/to-evidence", None),
        ("GET", "/contracts/contract-fixture/explanation", None),
        ("POST", "/complaints/investigate", PERIOD),
        ("POST", "/complaints/generate", {"investigation_id": "investigation-fixture"}),
        ("GET", "/complaints", None),
        ("GET", "/complaints/complaint-fixture", None),
        ("PATCH", "/complaints/complaint-fixture", {"base_lock": 0, "patch": {"description": "Changed"}}),
        ("POST", "/complaints/complaint-fixture/approve", {"version": 1, "content_sha256": "a" * 64}),
        (
            "POST",
            "/complaints/complaint-fixture/handoff",
            {**BINDING, "authority_id": AUTHORITY, "action": "portal_opened"},
        ),
        (
            "POST",
            "/complaints/complaint-fixture/reference",
            {**BINDING, "authority_id": AUTHORITY, "official_reference": "Ref-1"},
        ),
        ("GET", "/complaints/complaint-fixture/pdf", None),
        ("GET", "/complaints/complaint-fixture/explanation", None),
    ],
)
def test_every_route_requires_valid_auth(api, method, path, body):
    client, _ = api
    for header in ({}, {"Authorization": "Bearer invalid"}):
        assert client.request(method, BASE + path, headers={**header, **KEY}, json=body).status_code == 401


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [
        ("GET", "", None),
        ("PATCH", "", {"base_version": 1, "fields": {"job_title": "Updated"}}),
        ("GET", "/pdf", None),
        ("POST", "/to-evidence", None),
        ("GET", "/explanation", None),
    ],
)
def test_each_contract_resource_rejects_other_owner(api, method, suffix, body):
    client, _ = api
    owner = make_contract(client)
    path = f"{BASE}/contracts/{owner['contract_id']}{suffix}"
    assert client.request(method, path, headers=auth(OTHER), json=body).status_code == 404
    assert data(client.get(f"{BASE}/contracts/{owner['contract_id']}", headers=auth()))["current_version"] == 1


@pytest.mark.parametrize(
    ("method", "suffix", "body"),
    [
        ("GET", "", None),
        ("PATCH", "", {"base_lock": 0, "patch": {"description": "Changed"}}),
        ("POST", "/approve", {"version": 1, "content_sha256": "a" * 64}),
        ("POST", "/handoff", {**BINDING, "authority_id": AUTHORITY, "action": "portal_opened"}),
        ("POST", "/reference", {**BINDING, "authority_id": AUTHORITY, "official_reference": "Ref-1"}),
        ("GET", "/pdf", None),
        ("GET", "/explanation", None),
    ],
)
def test_each_complaint_resource_rejects_other_owner(api, method, suffix, body):
    client, _ = api
    owner = make_complaint(client)
    path = f"{BASE}/complaints/{owner['complaint_id']}{suffix}"
    assert client.request(method, path, headers=auth(OTHER), json=body).status_code == 404


@pytest.mark.parametrize(("path", "create"), [("contracts", make_contract), ("complaints", make_complaint)])
def test_collection_results_are_owner_scoped(api, path, create):
    client, _ = api
    create(client)
    assert len(data(client.get(f"{BASE}/{path}", headers=auth()))) == 1
    assert data(client.get(f"{BASE}/{path}", headers=auth(OTHER))) == []


def test_cross_user_contract_generation_cannot_use_employment_id(api):
    client, _ = api
    employment = data(client.post(f"{BASE}/employment", headers=auth(), json={"occupation": "Packer"}), 201)
    response = client.post(
        f"{BASE}/contracts/generate",
        headers=auth(OTHER),
        json={"fields": CONTRACT_FIELDS, "employment_id": employment["employment_id"]},
    )
    assert response.status_code == 404


@pytest.mark.parametrize("target", ["employment", "evidence", "investigation"])
def test_cross_user_investigation_and_generation_inputs(api, target):
    client, store = api
    if target == "employment":
        employment = data(client.post(f"{BASE}/employment", headers=auth(), json={"occupation": "Packer"}), 201)
        path = "/complaints/investigate"
        body = {**PERIOD, "employment_id": employment["employment_id"]}
    elif target == "evidence":
        store.evidence[USER, EVIDENCE] = evidence()
        path = "/complaints/investigate"
        body = {**PERIOD, "evidence_ids": [EVIDENCE]}
    else:
        path = "/complaints/generate"
        body = {"investigation_id": make_investigation(client)["investigation_id"]}
    assert client.post(BASE + path, headers={**auth(OTHER), **KEY}, json=body).status_code == 404


@pytest.mark.parametrize("path", ["contracts", "complaints"])
@pytest.mark.parametrize(
    ("language", "script", "direction"),
    [
        ("ur", "native", "rtl"),
        ("ur", "roman", "ltr"),
        ("pa", "roman", "rtl"),
        ("en", "native", "ltr"),
    ],
)
def test_explanations_render_four_locales(api, path, language, script, direction):
    client, _ = api
    if path == "contracts":
        identifier = make_contract(client)["contract_id"]
    else:
        identifier = make_complaint(client)["complaint_id"]
    result = data(
        client.get(
            f"{BASE}/{path}/{identifier}/explanation", headers=auth(), params={"language": language, "script": script}
        )
    )
    assert result["language"] == language
    assert result["direction"] == direction
    assert result["script"] == ("native" if language == "pa" else script)
    assert bool(result["text"].isascii()) is False if direction == "rtl" else len(result["text"]) > 30


def test_contract_prefill_uses_owned_consented_profile_and_terms(api):
    client, _ = api
    data(client.patch(f"{BASE}/profile", headers=auth(), json={"display_name": "Sample Worker"}))
    job = data(
        client.post(
            f"{BASE}/employment",
            headers=auth(),
            json={
                "occupation": "Packer",
                "employer_name": "Sample Workplace",
                "province": "punjab",
                "start_date": DAY.isoformat(),
                "wage_amount_pkr": "1250.00",
                "wage_period": "daily",
                "payment_schedule": "daily",
                "hours_per_day": 8,
            },
        ),
        201,
    )
    result = data(
        client.post(
            f"{BASE}/contracts/generate", headers=auth(), json={"fields": {"rate_pkr": "1300.25"}, "language": "en"}
        ),
        201,
    )
    fields = result["versions"][0]["fields"]
    assert result["employment_id"] == job["employment_id"]
    assert fields["worker_name"] == "Sample Worker"
    assert fields["employer_name"] == "Sample Workplace"
    assert fields["job_title"] == "Packer"
    assert fields["payment_schedule"] == "Daily"
    assert fields["rate_pkr"] == "1300.25"


def test_contract_attachment_remains_private_and_updates_only_current_version(api):
    client, _ = api
    contract = make_contract(client)
    url = f"{BASE}/contracts/{contract['contract_id']}"
    first = data(client.post(f"{url}/to-evidence", headers=auth()))
    assert first == data(client.post(f"{url}/to-evidence", headers=auth()))
    saved = data(client.get(url, headers=auth()))
    assert saved["evidence_id"] == first["evidence_id"]
    assert "pdf_path" not in saved["versions"][0]
    revised = data(client.patch(url, headers=auth(), json={"base_version": 1, "fields": {"job_title": "Office clerk"}}))
    assert revised["evidence_id"] is None
    second = data(client.post(f"{url}/to-evidence", headers=auth()))
    assert first["evidence_id"] != second["evidence_id"]
    history = client.get(f"{url}/pdf?version=1", headers=auth())
    assert history.headers["content-type"] == "application/pdf"
    assert history.headers["cache-control"] == "no-store"
    assert history.content.startswith(b"%PDF-")


def test_complaint_flow_handoff_and_reference_from_explicit_actions(api):
    client, store = api
    job = data(
        client.post(f"{BASE}/employment", headers=auth(), json={"occupation": "Packer", "province": "punjab"}), 201
    )
    assert len(job["employment_id"]) >= 8
    complaint = make_complaint(client)
    path = f"{BASE}/complaints/{complaint['complaint_id']}"
    assert complaint["status"] == "awaiting_review"
    assert complaint["authority"] is None
    version = complaint["versions"][0]
    assert "pdf_path" not in version
    assert "idempotency_key" not in complaint
    binding = {"version": 1, "content_sha256": version["content_sha256"]}
    handoff = {**binding, "authority_id": AUTHORITY, "action": "portal_opened"}
    assert client.post(f"{path}/handoff", headers=auth(), json=handoff).status_code == 403
    approved = data(
        client.post(
            f"{path}/approve",
            headers=auth(),
            json={
                "version": 1,
                "content_sha256": version["content_sha256"],
            },
        )
    )
    assert approved["authority"]["portal_url"] == "https://portal.invalid/"
    reference = {**binding, "authority_id": AUTHORITY, "official_reference": "Sample Ref-1"}
    assert client.post(f"{path}/reference", headers=auth(), json=reference).status_code == 409
    for action, status in [
        ("portal_opened", "portal_opened"),
        ("handoff_attempted", "handoff_attempted"),
        ("submission_confirmed_by_user", "submission_confirmed"),
    ]:
        result = data(client.post(f"{path}/handoff", headers=auth(), json={**handoff, "action": action}))
        assert result["status"] == status
        assert result["official_reference"] is None
    received = data(client.post(f"{path}/reference", headers=auth(), json=reference))
    assert received["status"] == "reference_received"
    assert received["official_reference"] == reference["official_reference"]
    assert len(store.handoffs) == 4
    assert len(store.audit) == 5
    response = client.get(f"{path}/pdf", headers=auth())
    assert response.status_code == 200
    assert response.content.startswith(b"%PDF-")


@pytest.mark.parametrize(
    "body",
    [
        {"start": (DAY + timedelta(days=1)).isoformat()},
        {"end": (pakistan_today() + timedelta(days=1)).isoformat()},
        {"user_id": OTHER},
    ],
)
def test_investigation_rejects_invalid_period_and_injected_identity(api, body):
    client, _ = api
    assert client.post(f"{BASE}/complaints/investigate", headers=auth(), json={**PERIOD, **body}).status_code == 422


def test_investigation_consent_is_required(api):
    client, _ = api
    data(client.patch(f"{BASE}/profile/consents", headers=auth(), json={"consents": {"store_wage_records": False}}))
    response = client.post(f"{BASE}/complaints/investigate", headers=auth(), json=PERIOD)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "CONSENT_REQUIRED"


def test_generation_requires_idempotency_key_and_rejects_internal_fields(api):
    client, _ = api
    inv = make_investigation(client)
    route = f"{BASE}/complaints/generate"
    base = {"investigation_id": inv["investigation_id"]}
    assert client.post(route, headers=auth(), json=base).status_code == 422
    assert (
        client.post(route, headers={**auth(), **KEY}, json={**base, "overrides": {"calculations": []}}).status_code
        == 422
    )


def test_generated_ids_differ_by_worker_even_with_same_key(api):
    client, _ = api
    own = make_complaint(client)
    inv = data(client.post(f"{BASE}/complaints/investigate", headers=auth(OTHER), json=PERIOD), 201)
    other = data(
        client.post(
            f"{BASE}/complaints/generate",
            headers={**auth(OTHER), **KEY},
            json={"investigation_id": inv["investigation_id"]},
        ),
        201,
    )
    assert other["complaint_id"] != own["complaint_id"]
    assert other["user_id"] == OTHER
    assert inv["employment_id"] == JOB
