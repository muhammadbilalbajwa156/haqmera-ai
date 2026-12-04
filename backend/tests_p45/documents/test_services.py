"""Version history, approval, handoff, integration seams and generated PDF contents."""

import asyncio
import subprocess
import sys
from shutil import which

import pytest

from haqmera.cases.service import CaseService
from haqmera.complaints.service import ComplaintService
from haqmera.contracts.service import ContractService
from haqmera.contracts.versioning import content_hash
from haqmera.reports.legal_pdf import render_case_report, render_complaint, render_contract
from haqmera.runtime.errors import Conflict, Forbidden, IdempotencyConflict, InvalidRequest, NotFound, Unavailable
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.common import utcnow
from haqmera.schemas.rights import Case, CaseEvent, CaseExternalStatus, ContractInput, Fact, Provenance
from haqmera.storage.objects import LocalObjectStore

from .support import (
    AUTHORITY,
    CONTRACT_FIELDS,
    DAY,
    EVIDENCE,
    JOB,
    OTHER,
    UNVERIFIED,
    USER,
    FixtureRegistry,
    MemoryRightsStore,
    evidence,
    ledger,
    module,
)
from .test_investigation import extraction, field, review


@pytest.fixture
def context(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "haqmera.cases.service", None)
    monkeypatch.setitem(sys.modules, "haqmera.evidence.vault", None)
    store = MemoryRightsStore()
    registry = FixtureRegistry()
    objects = LocalObjectStore(tmp_path)
    return store, registry, ContractService(store, objects), ComplaintService(store, objects, registry)


@pytest.fixture
def investigation():
    return review(
        ledger=ledger(),
        profile=EmploymentProfile(user_id=USER, employment_id=JOB, employer_name="Sample Employer", province="punjab"),
        user_account="A payment was smaller than the agreed amount.",
    )


async def generate(service, investigation, *, key="document-key", **overrides):
    return await service.generate(
        USER,
        investigation,
        language="en",
        authority_id=None,
        idempotency_key=key,
        overrides={"worker_name": "Sample Worker", "requested_resolution": "Please review the payment.", **overrides},
    )


async def approve(service, row):
    selected = row.versions[-1]
    return await service.approve(
        USER, row.complaint_id, version=selected.version, content_sha256=selected.content_sha256
    )


async def action(service, row, requested, *, authority=AUTHORITY, ref=None, note=None):
    selected = row.versions[-1]
    return await service.handoff(
        USER,
        row.complaint_id,
        action=requested,
        authority_id=authority,
        official_reference=ref,
        note=note,
        version=selected.version,
        content_sha256=selected.content_sha256,
    )


async def test_contract_versions_hash_content_without_timestamps_or_decimal_spelling(context):
    _, _, service, _ = context
    first = await service.generate(USER, ContractInput.model_validate(CONTRACT_FIELDS), language="en")
    second = await service.generate(USER, {**CONTRACT_FIELDS, "rate_pkr": "1250.0"}, language="en")
    assert first.versions[0].content_sha256 == second.versions[0].content_sha256
    assert first.contract_id != second.contract_id
    updated = await service.update(USER, first.contract_id, {"rate_pkr": "1250.01"}, base_version=1)
    assert updated.current_version == 2
    assert updated.versions[0] == first.versions[0]
    assert updated.versions[1].content_sha256 != first.versions[0].content_sha256
    assert await service.get(USER, first.contract_id) == updated
    assert await service.list(OTHER) == []


@pytest.mark.parametrize(
    "bad_fields",
    [
        {"worker_name": ""},
        {"worker_cnic_last4": "123-456"},
        {"rate_pkr": "0"},
        {"rate_pkr": "1.003"},
        {"days_per_week": 8},
        {"additional_terms": ["x" * 601]},
        {"user_id": OTHER},
    ],
)
async def test_contract_rejects_invalid_fields_and_forged_identity(context, bad_fields):
    _, _, service, _ = context
    with pytest.raises(InvalidRequest):
        await service.generate(USER, {**CONTRACT_FIELDS, **bad_fields}, language="en")


async def test_contract_rejects_stale_update_archived_edit_and_unknown_versions(context):
    store, _, service, _ = context
    row = await service.generate(USER, CONTRACT_FIELDS, language="en")
    with pytest.raises(Conflict):
        await service.update(USER, row.contract_id, {"job_title": "Changed"}, base_version=2)
    with pytest.raises(NotFound):
        await service.render_pdf(USER, row.contract_id, 3)
    store.contracts[USER, row.contract_id] = row.model_copy(update={"status": "archived"})
    with pytest.raises(Conflict):
        await service.update(USER, row.contract_id, {"job_title": "Changed"}, base_version=1)


async def test_contract_attachment_uses_vault_when_available(context, monkeypatch):
    store, _, service, _ = context
    own = await service.generate(USER, CONTRACT_FIELDS, language="ur")
    calls = []
    attached = evidence(category="employment_contract")

    class Vault:
        def __init__(self, rights, objects, settings):
            assert rights is store
            assert objects is service.objects
            assert settings is flags

        async def upload(self, user_id, data, content_type, category, *, title, request_id):
            assert data.startswith(b"%PDF-")
            calls.append((user_id, content_type, category, title, request_id))
            await store.put_evidence_item(attached)
            return attached, True

    flags = object()
    monkeypatch.setitem(sys.modules, "haqmera.evidence.vault", module("haqmera.evidence.vault", EvidenceVault=Vault))
    result = await service.to_evidence(USER, own.contract_id, settings=flags, request_id="request-1")
    assert result.evidence_id == attached.evidence_id
    await service.to_evidence(USER, own.contract_id, settings=flags)
    assert calls == [(USER, "application/pdf", "employment_contract", "Employment contract draft", "request-1")]


@pytest.mark.parametrize("language", ["en", "ur"])
async def test_contract_pdf_is_repeatable_and_prominently_a_draft(context, language, tmp_path):
    _, _, service, _ = context
    row = await service.generate(USER, CONTRACT_FIELDS, language=language)
    first = await service.render_pdf(USER, row.contract_id)
    assert first == await service.render_pdf(USER, row.contract_id)
    assert first == render_contract(row, row.versions[-1])
    assert first.startswith(b"%PDF-") and first.rstrip().endswith(b"%%EOF")
    out = pdf_text(first, tmp_path)
    assert out.lstrip().splitlines()[0].strip("\u202b\u202c") in {"DRAFT", "مسودہ"}
    if language == "en":
        assert "Creating it does not sign it or establish its legal validity" in " ".join(out.split())
    else:
        assert "DRAFT" in out


async def test_complaint_uses_reported_names_and_deterministic_calculations(context, investigation):
    _, _, _, service = context
    row = await generate(service, investigation, employer_name="Corrected Workplace")
    version = row.versions[-1]
    assert row.status == "awaiting_review"
    assert version.content.description == investigation.user_account
    assert version.content.employer_name == "Corrected Workplace"
    assert version.content.authority_id == AUTHORITY
    assert version.content_sha256 == content_hash(version.content)
    assert any(fact.key == "outstanding_pkr" and fact.value == "449.75" for fact in version.content.calculations)
    assert all(fact.provenance == Provenance.SYSTEM_CALCULATED for fact in version.content.calculations)
    assert all(fact.provenance == Provenance.USER_REPORTED for fact in version.content.relevant_dates)


async def test_only_reviewed_evidence_reaches_complaint_and_removal_clears_its_facts(context, investigation):
    store, _, _, service = context
    item = evidence()
    await store.put_evidence_item(item)
    investigation = review(
        profile=EmploymentProfile(user_id=USER, employment_id=JOB, employer_name="Sample Employer", province="punjab"),
        evidence=[item],
        extractions=[
            extraction(
                field("payment_amount", "800.25"),
                field("payment_date", DAY.isoformat()),
                field("statement", "Unconfirmed extraction", review_status="proposed"),
            )
        ],
    )
    first = await generate(service, investigation)
    content = first.versions[-1].content
    assert [fact.value for fact in content.payment_history] == ["800.25"]
    assert any(fact.key == "payment_date" for fact in content.relevant_dates)
    assert "Unconfirmed extraction" not in content.model_dump_json()
    second = await service.update(USER, first.complaint_id, {"evidence_ids": []}, base_lock=first.version_lock)
    after = second.versions[-1].content
    assert after.evidence_ids == after.payment_history == []
    assert all(not fact.evidence_ids for fact in after.relevant_dates)
    assert second.versions[0].content == content


async def test_cross_user_evidence_cannot_be_added_during_generation_or_patch(context, investigation):
    store, _, _, service = context
    await store.put_evidence_item(evidence(user_id=OTHER))
    first = await generate(service, investigation)
    with pytest.raises(NotFound):
        await service.update(USER, first.complaint_id, {"evidence_ids": [EVIDENCE]}, base_lock=first.version_lock)
    with pytest.raises(NotFound):
        await generate(service, investigation, key="other-evidence", evidence_ids=[EVIDENCE])
    with pytest.raises(NotFound):
        await service.generate(
            OTHER,
            investigation,
            language="en",
            authority_id=None,
            overrides={},
            idempotency_key="different",
        )


async def test_idempotent_generate_replays_after_edit_and_rejects_different_payload(context, investigation):
    store, _, _, service = context
    first, replay = await asyncio.gather(generate(service, investigation), generate(service, investigation))
    assert first == replay
    assert len(store.complaints) == 1
    edited = await service.update(
        USER, first.complaint_id, {"description": "Correction."}, base_lock=first.version_lock
    )
    assert await generate(service, investigation) == edited
    with pytest.raises(IdempotencyConflict):
        await generate(service, investigation, description="Different request.")


@pytest.mark.parametrize(
    "patch",
    [
        {},
        {"calculations": []},
        {"status": "approved"},
        {"user_id": OTHER},
        {"description": None},
        {"authority_id": UNVERIFIED},
    ],
)
async def test_patch_cannot_change_protected_or_invalid_content(context, investigation, patch):
    _, _, _, service = context
    row = await generate(service, investigation)
    with pytest.raises(InvalidRequest):
        await service.update(USER, row.complaint_id, patch, base_lock=row.version_lock)


async def test_edit_after_approval_clears_authorization_and_preserves_history(context, investigation):
    store, _, _, service = context
    draft = await generate(service, investigation)
    accepted = await approve(service, draft)
    assert accepted.approval is not None
    with pytest.raises(Conflict):
        await service.update(USER, draft.complaint_id, {"description": "Stale."}, base_lock=draft.version_lock)
    edited = await service.update(
        USER, accepted.complaint_id, {"description": "Corrected."}, base_lock=accepted.version_lock
    )
    assert edited.approval is None and edited.status == "awaiting_review"
    assert edited.approvals_history == [accepted.approval]
    with pytest.raises(Conflict):
        await approve(service, draft)
    with pytest.raises(Forbidden):
        await action(service, edited, "handoff_attempted")
    accepted_again = await approve(service, edited)
    assert accepted_again.approvals_history[0] == accepted.approval
    assert accepted_again.approval.version == 2
    assert len(store.audit) == 2


async def test_approval_is_exact_and_retry_is_idempotent(context, investigation):
    store, _, _, service = context
    row = await generate(service, investigation)
    with pytest.raises(Conflict):
        await service.approve(USER, row.complaint_id, version=1, content_sha256="f" * 64)
    first = await approve(service, row)
    assert first.approval.content_sha256 == first.versions[-1].content_sha256
    assert first == await approve(service, row)
    assert len(store.audit) == 1


async def test_approval_requires_both_names_and_active_evidence(context, investigation):
    store, _, _, service = context
    row = await generate(service, investigation, worker_name="")
    with pytest.raises(InvalidRequest):
        await approve(service, row)
    item = evidence()
    await store.put_evidence_item(item)
    row = await generate(service, investigation, key="new", evidence_ids=[EVIDENCE])
    store.evidence[USER, EVIDENCE] = item.model_copy(update={"status": "deleted"})
    with pytest.raises(NotFound):
        await approve(service, row)


@pytest.mark.parametrize(
    ("action_name", "authority", "ref", "error"),
    [
        ("reference_recorded", AUTHORITY, "ref-100", Conflict),
        ("reference_recorded", AUTHORITY, None, InvalidRequest),
        ("portal_opened", AUTHORITY, "ref-100", InvalidRequest),
        ("portal_opened", UNVERIFIED, None, InvalidRequest),
        ("portal_opened", "absent-authority", None, InvalidRequest),
        ("submission_confirmed", AUTHORITY, None, InvalidRequest),
    ],
)
async def test_handoff_validates_transition_reference_authority_and_explicit_action(
    context,
    investigation,
    action_name,
    authority,
    ref,
    error,
):
    store, _, _, service = context
    row = await approve(service, await generate(service, investigation))
    with pytest.raises(error):
        await action(service, row, action_name, authority=authority, ref=ref)
    assert not store.handoffs
    assert len(store.audit) == 1
    assert (await service.get(USER, row.complaint_id)).status == "approved"


async def test_handoff_cas_allows_one_of_two_competing_actions(context, investigation, monkeypatch):
    store, _, _, service = context
    row = await approve(service, await generate(service, investigation))
    original = store.commit_handoff
    both_entered = asyncio.Event()
    contenders = []

    async def hold(event, *, target, expected_lock):
        contenders.append(target)
        if len(contenders) == 2:
            both_entered.set()
        await asyncio.wait_for(both_entered.wait(), timeout=2)
        return await original(event, target=target, expected_lock=expected_lock)

    monkeypatch.setattr(store, "commit_handoff", hold)
    results = await asyncio.gather(
        action(service, row, "portal_opened"),
        action(service, row, "handoff_attempted"),
        return_exceptions=True,
    )
    assert sum(isinstance(value, Conflict) for value in results) == 1
    assert len(store.handoffs) == 1
    assert len(store.audit) == 2


async def test_handoff_retry_after_failed_transaction_writes_one_event(context, investigation, monkeypatch):
    store, _, _, service = context
    row = await approve(service, await generate(service, investigation))
    original = store.commit_handoff

    async def unavailable(event, *, target, expected_lock):
        raise Unavailable()

    monkeypatch.setattr(store, "commit_handoff", unavailable)
    with pytest.raises(Unavailable):
        await action(service, row, "portal_opened", note="Worker opened the portal.")
    assert await service.get(USER, row.complaint_id) == row
    monkeypatch.setattr(store, "commit_handoff", original)
    repaired = await action(service, row, "portal_opened", note="Worker opened the portal.")
    assert repaired.status == "portal_opened"
    await action(service, row, "portal_opened", note="Worker opened the portal.")
    assert len(store.handoffs) == 1
    assert len(store.audit) == 2
    with pytest.raises(Conflict):
        await action(service, row, "portal_opened", note="A different report.")


async def test_case_is_created_after_approval_and_externals_move_only_on_explicit_input(
    context, investigation, monkeypatch
):
    store, _, _, service = context
    monkeypatch.setitem(sys.modules, "haqmera.cases.service", module("haqmera.cases.service", CaseService=CaseService))
    draft = await generate(service, investigation)
    assert not await store.list_cases(USER)
    row = await approve(service, draft)
    assert row.case_id
    assert (await approve(service, draft)).case_id == row.case_id
    await action(service, row, "portal_opened")
    await action(service, row, "handoff_attempted")
    assert (await store.get_case(USER, row.case_id)).external_status == CaseExternalStatus.NOT_SUBMITTED
    await action(service, row, "submission_confirmed_by_user")
    assert (await store.get_case(USER, row.case_id)).external_status == CaseExternalStatus.SUBMISSION_CONFIRMED
    await action(service, row, "reference_recorded", ref="Sample Ref-1")
    await action(service, row, "reference_recorded", ref="Sample Ref-1")
    assert (await store.get_case(USER, row.case_id)).external_status == CaseExternalStatus.REFERENCE_RECEIVED


def pdf_text(data, tmp_path):
    program = which("pdftotext")
    if program is None:
        pytest.skip("pdftotext is required to inspect the rendered text")
    sample = tmp_path / "inspect.pdf"
    sample.write_bytes(data)
    parsed = subprocess.run(  # noqa: S603
        [program, "-layout", str(sample), "-"],
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    assert not parsed.stderr
    return parsed.stdout


async def test_complaint_pdf_labels_provenance_evidence_hash_and_historical_approval(context, investigation, tmp_path):
    store, _, _, service = context
    await store.put_evidence_item(evidence())
    row = await approve(service, await generate(service, investigation, evidence_ids=[EVIDENCE]))
    await service.update(USER, row.complaint_id, {"description": "Update."}, base_lock=row.version_lock)
    history = await service.render_pdf(USER, row.complaint_id, 1)
    plain = pdf_text(history, tmp_path)
    for fragment in (
        "Historical approval for this version",
        "Worker-reported",
        "System-calculated",
        "449.75",
        EVIDENCE,
        "Salary receipt",
        "abababababab",
        "Calculation breakdown",
        "no legal finding",
    ):
        assert fragment in plain
    assert f"evidence/{USER}/" not in plain
    public_only = render_complaint(row, row.versions[-1], authority=None)
    assert public_only.startswith(b"%PDF-")
    assert "Metadata unavailable" in pdf_text(public_only, tmp_path)


async def test_case_pdf_is_pinned_to_original_version_and_filters_foreign_timeline(context, investigation, tmp_path):
    _, _, _, service = context
    row = await approve(service, await generate(service, investigation))
    revised = await service.update(
        USER, row.complaint_id, {"description": "New text after case start."}, base_lock=row.version_lock
    )
    case = Case(
        case_id="case-fixture",
        user_id=USER,
        complaint_id=row.complaint_id,
        complaint_version=1,
        category="unpaid_wages",
    )
    note = CaseEvent(
        event_id="event-fixture",
        user_id=USER,
        case_id=case.case_id,
        kind="note_added",
        actor="user",
        detail_key="case_note",
        note="Owner timeline",
        at=utcnow(),
    )
    foreign = note.model_copy(update={"user_id": OTHER, "note": "Foreign timeline"})
    data = render_case_report(case, [note, foreign], revised, language="en")
    out = pdf_text(data, tmp_path)
    assert "Owner timeline" in out and "Foreign timeline" not in out
    assert "No submission recorded" in out
    assert investigation.user_account in out
    assert "New text" not in out
    with pytest.raises(NotFound):
        render_case_report(case.model_copy(update={"user_id": OTHER}), [], revised, language="ur")


async def test_invalid_report_language_and_invalid_case_version_are_rejected(context, investigation):
    _, _, _, service = context
    row = await generate(service, investigation)
    case = Case(
        case_id="case-fixture",
        user_id=USER,
        complaint_id=row.complaint_id,
        complaint_version=1,
        category="unpaid_wages",
    )
    with pytest.raises(InvalidRequest):
        render_case_report(case, [], row, language="pa")
    with pytest.raises(NotFound):
        render_case_report(case.model_copy(update={"complaint_version": 2}), [], row, language="en")


async def test_multipage_urdu_report_keeps_text_after_mixed_script_page_break(context, investigation, tmp_path):
    _, _, _, service = context
    draft = await service.generate(
        USER,
        investigation,
        language="ur",
        authority_id=None,
        overrides={"worker_name": "نمونہ کارکن", "description": "میرا بیان۔"},
        idempotency_key="urdu-pages",
    )
    version = draft.versions[0]
    facts = [
        Fact(
            key="expected_on",
            value=f"PKR {value}.25",
            provenance=Provenance.SYSTEM_CALCULATED,
            confirmed=True,
            record_ids=["sample-attendance", "sample-payment"],
        )
        for value in range(100, 148)
    ]
    updated = version.model_copy(update={"content": version.content.model_copy(update={"calculations": facts})})
    plain = pdf_text(
        render_complaint(draft.model_copy(update={"versions": [updated]}), updated, authority=None), tmp_path
    )
    assert plain.count("\f") > 1
    assert "147.25" in plain
