"""Smoke test for the document services with the shared vault, case and storage modules."""

import os
from uuid import uuid4

import pytest
from google.cloud.firestore_v1.async_client import AsyncClient

from haqmera.complaints.service import ComplaintService
from haqmera.config import Settings
from haqmera.contracts.service import ContractService
from haqmera.runtime.writes import set_consents
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.domain import ProfilePatch
from haqmera.security.consent import Consent
from haqmera.storage.firestore import FirestoreRepository
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.objects import LocalObjectStore

from .support import AUTHORITY, CONTRACT_FIELDS, JOB, OTHER, USER, FixtureRegistry
from .test_investigation import review


@pytest.mark.parametrize("backend", ["local", "firestore"])
async def test_documents_with_shared_store_vault_and_cases(backend, tmp_path):
    modules = ("haqmera.storage.rights_store", "haqmera.evidence.vault", "haqmera.cases.service")
    storage, _, _ = [pytest.importorskip(name) for name in modules]
    if backend == "firestore":
        endpoint = os.environ.get("FIRESTORE_EMULATOR_HOST", "")
        if not endpoint.startswith("127.0.0.1:"):
            pytest.skip("Requires a loopback Firestore emulator")
        repo = FirestoreRepository(AsyncClient(project=f"demo-documents-{uuid4().hex[:12]}"))
    else:
        repo = LocalDevRepository()
    await _document_flow(repo, storage.build_rights_store(repo), tmp_path)


async def _document_flow(repo, store, tmp_path):
    objects = LocalObjectStore(tmp_path)
    await repo.patch_profile(USER, ProfilePatch())
    await set_consents(repo, USER, {Consent.WAGE_RECORDS: True})
    settings = Settings(environment="test", ai_provider="disabled", storage_backend="local-dev")
    contracts = ContractService(store, objects)
    original = await contracts.generate(USER, CONTRACT_FIELDS, language="en")
    attachment = await contracts.to_evidence(USER, original.contract_id, settings=settings)
    assert await objects.get(attachment.storage_path) == await contracts.render_pdf(USER, original.contract_id)
    assert await contracts.to_evidence(USER, original.contract_id, settings=settings) == attachment
    amended = await contracts.update(USER, original.contract_id, {"job_title": "Updated"}, base_version=1)
    assert amended.evidence_id is None
    assert (await contracts.get(USER, original.contract_id)).evidence_id is None
    assert await store.get_contract(OTHER, original.contract_id) is None

    investigation = review(
        evidence=[attachment],
        profile=EmploymentProfile(user_id=USER, employment_id=JOB, province="punjab", employer_name="Sample Workplace"),
    )
    await store.put_investigation(investigation)
    assert await store.get_investigation(USER, investigation.investigation_id) == investigation
    complaints = ComplaintService(store, objects, FixtureRegistry())
    body = {
        "language": "en",
        "authority_id": AUTHORITY,
        "idempotency_key": "fixture-key",
        "overrides": {"worker_name": "Sample Worker", "requested_resolution": "Please review the record."},
    }
    draft = await complaints.generate(USER, investigation, **body)
    assert await complaints.generate(USER, investigation, **body) == draft
    approved = await complaints.approve(
        USER, draft.complaint_id, version=1, content_sha256=draft.versions[0].content_sha256
    )
    assert approved.case_id
    case = await store.get_case(USER, approved.case_id)
    assert case.external_status == "not_submitted"
    for action, status in (
        ("portal_opened", "portal_opened"),
        ("submission_confirmed_by_user", "submission_confirmed"),
        ("reference_recorded", "reference_received"),
    ):
        reference = "Fixture Reference" if action == "reference_recorded" else None
        state = await complaints.handoff(
            USER,
            draft.complaint_id,
            action=action,
            authority_id=AUTHORITY,
            official_reference=reference,
            note=None,
            version=1,
            content_sha256=draft.versions[0].content_sha256,
        )
        assert state.status == status
    assert len(await store.list_handoffs(USER, draft.complaint_id)) == 3
    assert len(await repo.list_docs(USER, "audit", limit=20)) >= 4
    case = await store.get_case(USER, approved.case_id)
    assert case.external_status == "reference_received"
    assert case.external_status_source == "user"
    assert case.official_reference == "Fixture Reference"
    assert (await complaints.render_pdf(USER, draft.complaint_id)).startswith(b"%PDF-")
    assert await store.get_complaint(OTHER, draft.complaint_id) is None
