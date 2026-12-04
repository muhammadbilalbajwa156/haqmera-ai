"""Complaint portal routes on the bundled registry: listing or opening a portal never submits anything."""

import sys

import pytest

from haqmera.legal.portals import official_url
from haqmera.legal.registry import load_registry as bundled_registry

from .support import module
from .test_api import BASE, api, auth, data, make_complaint  # noqa: F401 — `api` is a pytest fixture


@pytest.fixture
def real_api(api, monkeypatch):  # noqa: F811
    monkeypatch.setitem(
        sys.modules, "haqmera.legal.registry", module("haqmera.legal.registry", load_registry=bundled_registry)
    )
    return api


@pytest.mark.parametrize(
    ("issue", "portals", "contacts"),
    [
        ("wages", ["pk-citizen-portal"], []),
        ("harassment", ["fospah"], ["punjab-ombudsperson", "punjab-women-helpline"]),
        ("social_security", ["pk-citizen-portal", "pb-ombudsman", "pk-wafaqi-mohtasib"], []),
    ],
)
def test_portal_list_returns_verified_official_destinations(real_api, issue, portals, contacts):
    client, store = real_api
    body = data(
        client.get(
            f"{BASE}/complaints/portals",
            headers=auth(),
            params={"issue": issue, "jurisdiction": "punjab", "language": "ur", "script": "roman"},
        )
    )
    assert body["locale"] == "ur-roman"
    assert [item["authority"]["authority_id"] for item in body["portals"]] == portals
    assert [item["authority"]["authority_id"] for item in body["other_contacts"]] == contacts
    for item in body["portals"]:
        assert item["authority"]["verification_status"] == "verified"
        assert official_url(item["authority"]["portal_url"])
        assert item["needs_native_review"] is True
    assert not store.handoffs and not store.audit


def test_portal_list_requires_auth_and_a_known_issue(real_api):
    client, _ = real_api
    assert client.get(f"{BASE}/complaints/portals", params={"issue": "wages"}).status_code == 401
    assert client.get(f"{BASE}/complaints/portals", headers=auth(), params={"issue": "lottery"}).status_code == 422


def test_wage_complaint_gets_verified_portal_and_opening_records_no_submission(real_api):
    client, store = real_api
    data(client.post(f"{BASE}/employment", headers=auth(), json={"occupation": "Packer", "province": "punjab"}), 201)
    complaint = make_complaint(client)
    assert complaint["versions"][0]["content"]["authority_id"] == "pk-citizen-portal"
    assert [item["authority_id"] for item in complaint["portal_options"]] == ["pk-citizen-portal"]
    path = f"{BASE}/complaints/{complaint['complaint_id']}"
    version = complaint["versions"][0]
    binding = {"version": 1, "content_sha256": version["content_sha256"]}
    approved = data(client.post(f"{path}/approve", headers=auth(), json=binding))
    assert approved["authority"]["portal_url"] == "https://web.citizenportal.gov.pk/"

    # Reading the portal list or the complaint is not a worker action and writes nothing.
    data(client.get(f"{BASE}/complaints/portals", headers=auth(), params={"issue": "wages", "jurisdiction": "punjab"}))
    assert data(client.get(path, headers=auth()))["status"] == "approved"
    assert not store.handoffs

    opened = data(
        client.post(
            f"{path}/handoff",
            headers=auth(),
            json={**binding, "authority_id": "pk-citizen-portal", "action": "portal_opened"},
        )
    )
    assert opened["status"] == "portal_opened"
    assert opened["official_reference"] is None and opened["submitted_version"] is None
    assert [event["action"] for event in store.handoffs.values()] == ["portal_opened"]
    # A reference can only follow the worker's explicit submission confirmation.
    reference = {**binding, "authority_id": "pk-citizen-portal", "official_reference": "PCP-1"}
    assert client.post(f"{path}/reference", headers=auth(), json=reference).status_code == 409
    confirmed = data(
        client.post(
            f"{path}/handoff",
            headers=auth(),
            json={**binding, "authority_id": "pk-citizen-portal", "action": "submission_confirmed_by_user"},
        )
    )
    assert confirmed["status"] == "submission_confirmed"


def test_unofficial_or_unknown_authority_cannot_be_chosen(real_api):
    client, _ = real_api
    data(client.post(f"{BASE}/employment", headers=auth(), json={"occupation": "Packer", "province": "punjab"}), 201)
    complaint = make_complaint(client)
    path = f"{BASE}/complaints/{complaint['complaint_id']}"
    for authority_id in ("labour-portal-unverified", "punjab-police"):
        response = client.patch(
            path, headers=auth(), json={"base_lock": complaint["version_lock"], "patch": {"authority_id": authority_id}}
        )
        assert response.status_code == 422


def test_submission_and_reference_default_to_the_complaints_own_portal(real_api):
    """Production E2E 2026-12-02: clients that omit authority_id got 422 once complaints carried a portal."""
    client, store = real_api
    data(client.post(f"{BASE}/employment", headers=auth(), json={"occupation": "Packer", "province": "punjab"}), 201)
    complaint = make_complaint(client)
    path = f"{BASE}/complaints/{complaint['complaint_id']}"
    binding = {"version": 1, "content_sha256": complaint["versions"][0]["content_sha256"]}
    data(client.post(f"{path}/approve", headers=auth(), json=binding))
    confirmed = data(
        client.post(f"{path}/handoff", headers=auth(), json={**binding, "action": "submission_confirmed_by_user"})
    )
    assert confirmed["status"] == "submission_confirmed"
    recorded = data(client.post(f"{path}/reference", headers=auth(), json={**binding, "official_reference": "PCP-9"}))
    assert recorded["official_reference"] == "PCP-9"
    assert {event["authority_id"] for event in store.handoffs.values()} == {"pk-citizen-portal"}
