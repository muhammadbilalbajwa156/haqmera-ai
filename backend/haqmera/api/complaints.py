"""Authenticated investigation, complaint and worker-initiated handoff routes."""

import asyncio
from datetime import date
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Request, Response
from pydantic import Field

from haqmera.api.contracts import (
    PDF_RESPONSES,
    DocumentExplanation,
    DocumentId,
    DocumentLimit,
    DocumentVersionNumber,
    IdValue,
    explanation,
    explanation_locale,
    owned_job,
    pdf_response,
    rights_store,
)
from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.ledger_api import load_ledger_inputs
from haqmera.api.phase3_common import diary_store, integration, worker_locale
from haqmera.api.routes import Caller, IdempotencyKey, ok, services
from haqmera.complaints.copy import copy
from haqmera.complaints.investigation import investigate
from haqmera.complaints.legal import Registry, verified_authority
from haqmera.complaints.service import ComplaintService, HandoffAction, handoff_approval, matching_approval
from haqmera.complaints.service import _jurisdiction as complaint_jurisdiction
from haqmera.contracts.service import DocumentLanguage
from haqmera.contracts.versioning import check_document_size, select_version
from haqmera.legal.portals import PortalIssue, PortalOption, complaint_portals, destinations, localize, portal_issue
from haqmera.runtime.errors import InvalidRequest, NotFound, NotImplementedFeature
from haqmera.runtime.idempotency import validate_key
from haqmera.schemas.common import ApiResponse, Language, Script, StrictModel, utcnow
from haqmera.schemas.diary import AlertStatus
from haqmera.schemas.rights import (
    AssessmentSnapshot,
    Authority,
    Complaint,
    ComplaintVersion,
    Fact,
    Investigation,
    IssueCategory,
    Jurisdiction,
    Provenance,
)
from haqmera.security.consent import Consent, allows, require_consent

router = APIRouter(
    responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}, 409: {"model": ApiResponse[None]}}
)


class InvestigationRequest(StrictModel):
    employment_id: IdValue | None = None
    issue: IssueCategory
    start: date
    end: date
    evidence_ids: list[IdValue] | None = Field(default=None, max_length=50)
    assessment_id: IdValue | None = None
    user_account: str | None = Field(default=None, max_length=2000)


class ComplaintFields(StrictModel):
    worker_name: str | None = Field(default=None, max_length=120)
    worker_contact: str | None = Field(default=None, max_length=120)
    employer_name: str | None = Field(default=None, max_length=160)
    employer_address: str | None = Field(default=None, max_length=300)
    description: str | None = Field(default=None, max_length=4000)
    requested_resolution: str | None = Field(default=None, max_length=1000)
    evidence_ids: list[IdValue] | None = Field(default=None, max_length=50)


class ComplaintGenerate(StrictModel):
    investigation_id: IdValue
    language: DocumentLanguage | None = None
    authority_id: IdValue | None = None
    overrides: ComplaintFields = Field(default_factory=ComplaintFields)


class ComplaintEditFields(ComplaintFields):
    authority_id: IdValue | None = None
    language: DocumentLanguage | None = None


class ComplaintEdit(StrictModel):
    base_lock: int = Field(ge=0)
    patch: ComplaintEditFields


class ComplaintApprove(StrictModel):
    version: int = Field(ge=1)
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class HandoffRequest(ComplaintApprove):
    action: Annotated[HandoffAction, Field(description="An action explicitly reported by the worker.")]
    authority_id: IdValue | None = None
    note: str | None = Field(default=None, max_length=500)


class ReferenceRequest(ComplaintApprove):
    authority_id: IdValue | None = None
    official_reference: str = Field(min_length=1, max_length=80)
    note: str | None = Field(default=None, max_length=500)


class ComplaintPublicVersion(ComplaintVersion):
    pdf_path: str | None = Field(default=None, exclude=True)


class ComplaintView(Complaint):
    versions: list[ComplaintPublicVersion] = Field(min_length=1, max_length=50)
    idempotency_key: str | None = Field(default=None, exclude=True)
    authority: Authority | None = None
    # Verified official portals for this complaint's issue and jurisdiction. Listing them changes nothing.
    portal_options: list[Authority] = Field(default_factory=list, max_length=10)


class PortalList(StrictModel):
    issue: PortalIssue
    jurisdiction: Jurisdiction | None = None
    locale: str
    portals: list[PortalOption] = Field(default_factory=list)
    other_contacts: list[PortalOption] = Field(default_factory=list)


def _registry() -> Registry | None:
    try:
        load = integration("haqmera.legal.registry", "load_registry")
    except NotImplementedFeature:
        return None
    return load()


def complaint_service(request: Request) -> ComplaintService:
    return ComplaintService(rights_store(request), services(request).objects, _registry())


def _view(service: ComplaintService, complaint: Complaint) -> ComplaintView:
    version = select_version(complaint.versions, complaint.current_version, complaint.tracked_version)
    authority = (
        verified_authority(service.registry, version.content.authority_id)
        if handoff_approval(complaint, version)
        else None
    )
    current = select_version(complaint.versions, complaint.current_version, None).content
    options = complaint_portals(
        service.registry, portal_issue(current.issue), complaint_jurisdiction(current.employment_summary)
    )
    return ComplaintView.model_validate(
        {
            **complaint.model_dump(),
            "authority": authority,
            "submitted_version": complaint.tracked_version,
            "portal_options": options,
        }
    )


@router.post("/complaints/investigate", response_model=ApiResponse[Investigation], status_code=201)
async def investigate_complaint(
    request: Request, principal: Caller, body: InvestigationRequest
) -> ApiResponse[Investigation]:
    svc = services(request)
    uid = principal.user_id
    await require_consent(svc.repo, uid, Consent.WAGE_RECORDS)
    service = complaint_service(request)
    inputs = await load_ledger_inputs(request, principal, body.start, body.end, body.employment_id)
    ledger = inputs.ledger()
    job = await owned_job(svc.repo, principal, inputs.job)
    worker = await svc.repo.get_profile(uid)
    if not allows(worker, Consent.EMPLOYMENT_DETAILS):
        job = None
    if body.evidence_ids is None:
        ledger_ids = set(ledger.record_ids)
        linked = {
            identifier for row in inputs.records if row.record_id in ledger_ids for identifier in row.evidence_ids
        }
        known = await service.store.list_evidence_items(uid, limit=101)
        linked.update(
            item.evidence_id
            for item in known
            if item.user_id == uid and ledger_ids.intersection(item.linked_record_ids)
        )
        if len(linked) > 50:
            raise InvalidRequest()
        evidence = await service.evidence(uid, sorted(linked), require_active=False)
    else:
        evidence = await service.evidence(uid, body.evidence_ids, require_active=True)
    groups = await asyncio.gather(
        *(service.store.list_extractions(uid, evidence_id=item.evidence_id) for item in evidence)
    )
    alerts = [
        *inputs.detect(ledger),
        *await diary_store(request).list_alerts(uid, statuses={AlertStatus.ACTIVE, AlertStatus.READ}, limit=200),
    ]
    alerts = list({row.alert_id: row for row in alerts}.values())

    historical = None
    if body.assessment_id is not None:
        historical = await service.store.get_assessment(uid, body.assessment_id)
        if historical is None or historical.user_id != uid:
            raise NotFound()
        if (historical.employment_id, historical.period_start, historical.period_end) != (
            inputs.job,
            body.start,
            body.end,
        ):
            raise InvalidRequest()
    assessment = None
    if service.registry is not None:
        try:
            assess = integration("haqmera.legal.assessment", "assess_complete_employment")
        except NotImplementedFeature:
            pass
        else:
            assessment = assess(
                uid,
                inputs.job,
                body.start,
                body.end,
                profile=job,
                terms=inputs.terms,
                ledger=ledger,
                records=inputs.records,
                wage_entries=inputs.wages,
                registry=service.registry,
                today=inputs.today,
            )
    result = investigate(
        uid,
        inputs.job,
        body.issue,
        body.start,
        body.end,
        ledger=ledger,
        alerts=alerts,
        evidence=evidence,
        extractions=[extraction for group in groups for extraction in group],
        terms=inputs.terms,
        profile=job,
        assessment=assessment,
        registry=service.registry,
        user_account=body.user_account,
        today=inputs.today,
    )
    if worker is not None and worker.user_id == uid and worker.display_name and allows(worker, Consent.PROFILE_DETAILS):
        result = result.model_copy(
            update={
                "unverified": [
                    *result.unverified,
                    Fact(
                        key="worker_name",
                        value=worker.display_name,
                        provenance=Provenance.USER_REPORTED,
                        confirmed=False,
                    ),
                ]
            }
        )
    result = result.model_copy(
        update={
            "investigation_id": uuid4().hex,
            "created_at": utcnow(),
            "historical_assessment": AssessmentSnapshot(
                assessment_id=historical.assessment_id,
                created_at=historical.created_at,
                sourced_facts=historical.sourced_facts
                if allows(worker, Consent.EMPLOYMENT_DETAILS)
                else {
                    key: fact
                    for key, fact in historical.sourced_facts.items()
                    if fact.provenance == Provenance.SYSTEM_CALCULATED
                },
            )
            if historical is not None
            else None,
        }
    )
    check_document_size(result)
    await service.store.put_investigation(result)
    return ok(request, result)


@router.get("/complaints/investigations/{investigation_id}", response_model=ApiResponse[Investigation])
async def get_investigation(
    request: Request, principal: Caller, investigation_id: DocumentId
) -> ApiResponse[Investigation]:
    uid = principal.user_id
    await require_consent(services(request).repo, uid, Consent.WAGE_RECORDS)
    return ok(request, await complaint_service(request).investigation(uid, investigation_id))


@router.post("/complaints/generate", response_model=ApiResponse[ComplaintView], status_code=201)
async def generate_complaint(
    request: Request, principal: Caller, body: ComplaintGenerate, idempotency_key: IdempotencyKey
) -> ApiResponse[ComplaintView]:
    service = complaint_service(request)
    uid = principal.user_id
    key = validate_key(idempotency_key)

    async def default_language() -> DocumentLanguage:
        locale = await worker_locale(services(request).repo, uid)
        return "en" if locale.language == Language.ENGLISH else "ur"

    row = await service.generate(
        uid,
        body.investigation_id,
        language=body.language,
        authority_id=body.authority_id,
        overrides=body.overrides.model_dump(exclude_unset=True),
        idempotency_key=key,
        default_language=default_language,
    )
    return ok(request, _view(service, row))


@router.get("/complaints", response_model=ApiResponse[list[ComplaintView]])
async def list_complaints(
    request: Request, principal: Caller, limit: DocumentLimit = 50
) -> ApiResponse[list[ComplaintView]]:
    service = complaint_service(request)
    rows = await service.list(principal.user_id, limit=limit)
    return ok(request, [_view(service, row) for row in rows])


@router.get("/complaints/portals", response_model=ApiResponse[PortalList])
async def list_complaint_portals(
    request: Request,
    principal: Caller,
    issue: PortalIssue,
    jurisdiction: Jurisdiction | None = None,
    language: Language | None = None,
    script: Script | None = None,
) -> ApiResponse[PortalList]:
    """Verified official destinations only. HaqMera never submits, fills in or contacts the authority."""
    locale = await explanation_locale(request, principal, language, script)
    found = destinations(_registry(), issue, jurisdiction)
    options = [localize(item, locale.key) for item in found]
    return ok(
        request,
        PortalList(
            issue=issue,
            jurisdiction=jurisdiction,
            locale=locale.key,
            portals=[item for item in options if item.authority.portal_url is not None],
            other_contacts=[item for item in options if item.authority.portal_url is None],
        ),
    )


@router.get("/complaints/{complaint_id}", response_model=ApiResponse[ComplaintView])
async def get_complaint(request: Request, principal: Caller, complaint_id: DocumentId) -> ApiResponse[ComplaintView]:
    service = complaint_service(request)
    return ok(request, _view(service, await service.get(principal.user_id, complaint_id)))


@router.patch("/complaints/{complaint_id}", response_model=ApiResponse[ComplaintView])
async def update_complaint(
    request: Request, principal: Caller, complaint_id: DocumentId, body: ComplaintEdit
) -> ApiResponse[ComplaintView]:
    service = complaint_service(request)
    row = await service.update(
        principal.user_id,
        complaint_id,
        body.patch.model_dump(exclude_unset=True),
        base_lock=body.base_lock,
    )
    return ok(request, _view(service, row))


@router.post("/complaints/{complaint_id}/approve", response_model=ApiResponse[ComplaintView])
async def approve_complaint(
    request: Request, principal: Caller, complaint_id: DocumentId, body: ComplaintApprove
) -> ApiResponse[ComplaintView]:
    service = complaint_service(request)
    row = await service.approve(
        principal.user_id, complaint_id, version=body.version, content_sha256=body.content_sha256
    )
    return ok(request, _view(service, row))


@router.post("/complaints/{complaint_id}/handoff", response_model=ApiResponse[ComplaintView])
async def record_handoff(
    request: Request, principal: Caller, complaint_id: DocumentId, body: HandoffRequest
) -> ApiResponse[ComplaintView]:
    service = complaint_service(request)
    row = await service.handoff(
        principal.user_id,
        complaint_id,
        action=body.action,
        authority_id=body.authority_id,
        official_reference=None,
        note=body.note,
        version=body.version,
        content_sha256=body.content_sha256,
    )
    return ok(request, _view(service, row))


@router.post("/complaints/{complaint_id}/reference", response_model=ApiResponse[ComplaintView])
async def record_reference(
    request: Request, principal: Caller, complaint_id: DocumentId, body: ReferenceRequest
) -> ApiResponse[ComplaintView]:
    service = complaint_service(request)
    row = await service.handoff(
        principal.user_id,
        complaint_id,
        action="reference_recorded",
        authority_id=body.authority_id,
        official_reference=body.official_reference,
        note=body.note,
        version=body.version,
        content_sha256=body.content_sha256,
    )
    return ok(request, _view(service, row))


@router.get("/complaints/{complaint_id}/pdf", response_class=Response, responses=PDF_RESPONSES)
async def download_complaint(
    request: Request, principal: Caller, complaint_id: DocumentId, version: DocumentVersionNumber = None
) -> Response:
    data = await complaint_service(request).render_pdf(principal.user_id, complaint_id, version)
    return pdf_response(data, f"complaint-{complaint_id}.pdf")


@router.get("/complaints/{complaint_id}/explanation", response_model=ApiResponse[DocumentExplanation])
async def explain_complaint(
    request: Request,
    principal: Caller,
    complaint_id: DocumentId,
    language: Language | None = None,
    script: Script | None = None,
    version: DocumentVersionNumber = None,
) -> ApiResponse[DocumentExplanation]:
    row = await complaint_service(request).get(principal.user_id, complaint_id)
    selected = select_version(row.versions, row.current_version, version)
    locale = await explanation_locale(request, principal, language, script)
    content = selected.content

    def tr(key: str) -> str:
        return copy(locale.key, key)

    earlier = selected.version not in {row.current_version, row.tracked_version}
    lines = [f"{tr('earlier_version')} {selected.version}" if earlier else tr(row.status)]
    if not earlier and row.tracked_version is not None and row.tracked_version != selected.version:
        review_status = "approved" if matching_approval(row, selected) else "awaiting_review"
        lines.append(f"{tr('amendment')} {selected.version} • {tr(review_status)}")
    lines.append(f"{tr('issue')} • {tr(content.issue)}")
    if content.description:
        lines.append(f"{tr('account')} • «{content.description}»")
    balance = next(
        (fact.value for fact in content.calculations if fact.key == "outstanding_pkr" and fact.confirmed), None
    )
    if balance is not None:
        lines.append(f"{tr('balance')} • {balance}")
    if content.requested_resolution:
        lines.append(f"{tr('resolution')} • {content.requested_resolution}")
    lines.append(tr("review"))
    return ok(request, explanation(locale, "\n".join(lines)))
