"""Authenticated employment draft routes. Mount under /api/v1."""

from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Path, Query, Request, Response
from pydantic import Field

from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.phase3_common import diary_store, integration, job_ids, worker_locale
from haqmera.api.routes import Caller, ok, services
from haqmera.assistant.employment import list_employment
from haqmera.contracts.copy import copy, payment_schedule_copy
from haqmera.contracts.service import ContractService, DocumentLanguage
from haqmera.contracts.versioning import DOCUMENT_ID, select_version
from haqmera.core.interfaces import Principal, Repository
from haqmera.core.localization import Locale
from haqmera.core.phase45 import RightsStore
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.common import ApiResponse, Language, Script, StrictModel
from haqmera.schemas.diary import MAX_AMOUNT, EmploymentTerms, PayArrangement
from haqmera.schemas.rights import Contract, ContractVersion, EvidenceCategory
from haqmera.security.consent import Consent, allows, require_consent

router = APIRouter(
    responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}, 409: {"model": ApiResponse[None]}}
)
DocumentId = Annotated[str, Path(pattern=DOCUMENT_ID)]
IdValue = Annotated[str, Field(pattern=DOCUMENT_ID)]
DocumentVersionNumber = Annotated[int | None, Query(ge=1)]
DocumentLimit = Annotated[int, Query(ge=1, le=50)]
PDF_RESPONSES = {200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}}


class ContractFields(StrictModel):
    """Values supplied by the worker. Omitted fields may be filled from their saved job."""

    worker_name: str | None = Field(default=None, min_length=1, max_length=120)
    worker_cnic_last4: str | None = Field(default=None, pattern=r"^\d{4}$")
    worker_phone: str | None = Field(default=None, max_length=20)
    employer_name: str | None = Field(default=None, min_length=1, max_length=160)
    employer_address: str | None = Field(default=None, max_length=300)
    job_title: str | None = Field(default=None, min_length=1, max_length=120)
    occupation: str | None = Field(default=None, max_length=120)
    work_location: str | None = Field(default=None, min_length=1, max_length=200)
    pay_arrangement: PayArrangement | None = None
    rate_pkr: Decimal | None = Field(default=None, gt=0, le=MAX_AMOUNT, decimal_places=2)
    payment_schedule: str | None = Field(default=None, min_length=1, max_length=200)
    hours_per_day: Decimal | None = Field(default=None, gt=0, le=24, decimal_places=2)
    days_per_week: int | None = Field(default=None, ge=1, le=7)
    duties: list[Annotated[str, Field(max_length=600)]] | None = Field(default=None, max_length=20)
    leave_terms: str | None = Field(default=None, max_length=600)
    start_date: date | None = None
    additional_terms: list[Annotated[str, Field(max_length=600)]] | None = Field(default=None, max_length=20)


class ContractGenerate(StrictModel):
    fields: ContractFields = Field(default_factory=ContractFields)
    employment_id: IdValue | None = None
    language: DocumentLanguage | None = None


class ContractEdit(StrictModel):
    base_version: int = Field(ge=1)
    fields: ContractFields = Field(default_factory=ContractFields)
    language: DocumentLanguage | None = None


class ContractPublicVersion(ContractVersion):
    pdf_path: str | None = Field(default=None, exclude=True)


class ContractView(Contract):
    versions: list[ContractPublicVersion] = Field(min_length=1, max_length=50)


class DraftEvidence(StrictModel):
    evidence_id: str
    category: EvidenceCategory
    sha256: str


class DocumentExplanation(StrictModel):
    language: Language
    script: Script
    direction: str
    text: str


def rights_store(request: Request) -> RightsStore:
    return integration("haqmera.storage.rights_store", "build_rights_store")(services(request).repo)


def contract_service(request: Request) -> ContractService:
    return ContractService(rights_store(request), services(request).objects)


async def owned_job(repo: Repository, principal: Principal, job_id: str) -> EmploymentProfile | None:
    jobs = await list_employment(repo, principal)
    match = next((job for job in jobs if job.employment_id == job_id and job.user_id == principal.user_id), None)
    if match is not None:
        return match
    archived = await repo.get_doc(principal.user_id, "archived_employment", job_id)
    if archived is not None and archived.get("user_id") == principal.user_id:
        return EmploymentProfile.model_validate(archived)
    return None


def pdf_response(data: bytes, filename: str) -> Response:
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
    )


async def explanation_locale(
    request: Request, principal: Principal, language: Language | None, script: Script | None
) -> Locale:
    saved = await worker_locale(services(request).repo, principal.user_id)
    return Locale(language or saved.language, script or (saved.script if language is None else Script.NATIVE))


def explanation(locale: Locale, text: str) -> DocumentExplanation:
    return DocumentExplanation(language=locale.language, script=locale.script, direction=locale.direction, text=text)


def contract_view(contract: Contract) -> ContractView:
    return ContractView.model_validate(contract.model_dump())


@router.post("/contracts/generate", response_model=ApiResponse[ContractView], status_code=201)
async def generate_contract(request: Request, principal: Caller, body: ContractGenerate) -> ApiResponse[ContractView]:
    service = contract_service(request)
    repo = services(request).repo
    uid = principal.user_id
    profile = await repo.get_profile(uid)
    job: EmploymentProfile | None = None
    terms: list[EmploymentTerms] = []
    employment_id = body.employment_id
    if employment_id is not None:
        await job_ids(repo, principal, employment_id)
    if allows(profile, Consent.EMPLOYMENT_DETAILS):
        selected_id, _ = await job_ids(repo, principal, employment_id)
        job = await owned_job(repo, principal, selected_id)
        terms = await diary_store(request).list_terms(uid, selected_id)
        if employment_id is None and (job is not None or terms):
            employment_id = selected_id
    locale = await worker_locale(repo, uid)
    created = await service.generate(
        uid,
        body.fields.model_dump(exclude_unset=True),
        language=body.language or ("en" if locale.language == Language.ENGLISH else "ur"),
        employment_id=employment_id,
        profile=job,
        terms=terms,
        worker_profile=profile if allows(profile, Consent.PROFILE_DETAILS) else None,
    )
    return ok(request, contract_view(created))


@router.get("/contracts", response_model=ApiResponse[list[ContractView]])
async def list_contracts(
    request: Request, principal: Caller, limit: DocumentLimit = 50
) -> ApiResponse[list[ContractView]]:
    rows = await contract_service(request).list(principal.user_id, limit=limit)
    return ok(request, [contract_view(row) for row in rows])


@router.get("/contracts/{contract_id}", response_model=ApiResponse[ContractView])
async def get_contract(request: Request, principal: Caller, contract_id: DocumentId) -> ApiResponse[ContractView]:
    row = await contract_service(request).get(principal.user_id, contract_id)
    return ok(request, contract_view(row))


@router.patch("/contracts/{contract_id}", response_model=ApiResponse[ContractView])
async def update_contract(
    request: Request, principal: Caller, contract_id: DocumentId, body: ContractEdit
) -> ApiResponse[ContractView]:
    row = await contract_service(request).update(
        principal.user_id,
        contract_id,
        body.fields.model_dump(exclude_unset=True),
        base_version=body.base_version,
        language=body.language,
    )
    return ok(request, contract_view(row))


@router.get("/contracts/{contract_id}/pdf", response_class=Response, responses=PDF_RESPONSES)
async def download_contract(
    request: Request, principal: Caller, contract_id: DocumentId, version: DocumentVersionNumber = None
) -> Response:
    data = await contract_service(request).render_pdf(principal.user_id, contract_id, version)
    return pdf_response(data, f"contract-{contract_id}.pdf")


@router.post("/contracts/{contract_id}/to-evidence", response_model=ApiResponse[DraftEvidence])
async def contract_to_evidence(
    request: Request, principal: Caller, contract_id: DocumentId, version: DocumentVersionNumber = None
) -> ApiResponse[DraftEvidence]:
    svc = services(request)
    service = contract_service(request)
    await service.get(principal.user_id, contract_id)
    await require_consent(svc.repo, principal.user_id, Consent.WAGE_RECORDS)
    async with svc.object_lock(principal.user_id):
        item = await service.to_evidence(
            principal.user_id,
            contract_id,
            expected_version=version,
            settings=svc.settings,
            request_id=request.state.request_id,
        )
    return ok(request, DraftEvidence(evidence_id=item.evidence_id, category=item.category, sha256=item.sha256))


@router.get("/contracts/{contract_id}/explanation", response_model=ApiResponse[DocumentExplanation])
async def explain_contract(
    request: Request,
    principal: Caller,
    contract_id: DocumentId,
    language: Language | None = None,
    script: Script | None = None,
    version: DocumentVersionNumber = None,
) -> ApiResponse[DocumentExplanation]:
    contract = await contract_service(request).get(principal.user_id, contract_id)
    selected = select_version(contract.versions, contract.current_version, version)
    locale = await explanation_locale(request, principal, language, script)
    fields = selected.fields
    summary = copy(locale.key, "explain").format(
        job=fields.job_title,
        rate=format(fields.rate_pkr, ",.2f"),
        basis=copy(locale.key, fields.pay_arrangement),
        schedule=payment_schedule_copy(locale.key, fields.payment_schedule),
    )
    return ok(request, explanation(locale, f"{copy(locale.key, 'draft_notice')}\n{summary}"))
