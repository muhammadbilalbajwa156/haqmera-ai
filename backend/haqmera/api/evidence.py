"""Owner-only evidence upload, retrieval and worker review."""

from hashlib import sha256
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, Form, Path, Query, Request, Response, UploadFile
from pydantic import Field, ValidationError

from haqmera.api.agent import _context
from haqmera.api.artifacts import publish_artifact
from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.phase3_common import diary_store, integration, worker_locale
from haqmera.api.routes import Caller, IdempotencyKey, ok, services
from haqmera.core.localization import LOCALE_KEYS
from haqmera.evidence.vault import (
    EXTENSIONS,
    EvidenceVault,
    FieldReview,
    UnsupportedEvidence,
    UploadTooLarge,
    validate_upload,
)
from haqmera.models.errors import InvalidModelOutput, ModelUnavailable
from haqmera.runtime.errors import InvalidRequest, NotImplementedFeature, RuntimeFailure
from haqmera.runtime.idempotency import validate_key
from haqmera.schemas.common import ApiResponse, StrictModel
from haqmera.schemas.diary import Evidence, EvidenceKind, ExtractedPayment
from haqmera.schemas.rights import (
    EVIDENCE_MAX_BYTES,
    EvidenceAccess,
    EvidenceCategory,
    EvidenceExtraction,
    EvidenceItem,
    ExtractedField,
)
from haqmera.security.consent import Consent, require_consent
from haqmera.storage.objects import user_prefix
from haqmera.storage.rights_store import build_rights_store

LEGACY_MAX_BYTES = 10 * 1024 * 1024
LEGACY_TYPES = ("image/jpeg", "image/png", "image/webp", "application/pdf")
RIGHTS_ID = r"^[A-Za-z0-9_.:-]{3,80}$"
RightsId = Annotated[str, Path(pattern=RIGHTS_ID)]
router = APIRouter(
    responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}, 409: {"model": ApiResponse[None]}}
)
_AUTHENTICITY = (
    "دستاویز پڑھی جا سکتی ہے، اس سے اس کا اصلی ہونا ثابت نہیں ہوتا۔",
    "Dastavez parhi ja sakti hai. Is se us ka asli hona sabit nahi hota.",
    "دستاویز پڑھی جا سکدی اے۔ ایس نال اوہدا اصلی ہونا ثابت نئیں ہوندا۔",
    "A readable document does not prove that it is authentic.",
)


class LegacyUploadTooLarge(UploadTooLarge):
    message = "The evidence file exceeds 10 MiB."


class EvidenceAnalysisTooLarge(UploadTooLarge):
    message = "Text for evidence analysis cannot exceed 24,000 characters."


class UnsupportedAnalysis(UnsupportedEvidence):
    message = "Evidence analysis is unavailable for this media type."


class ExtractionProposal(StrictModel):
    payment: ExtractedPayment
    model_calls: int


class EvidenceView(StrictModel):
    evidence_id: str
    category: EvidenceCategory
    title: str | None
    content_type: str
    size_bytes: int
    sha256: str
    scan_status: str
    linked_record_ids: list[str]
    case_ids: list[str]
    extraction_ids: list[str]
    status: str
    retention_until: str | None
    created_at: str

    @classmethod
    def of(cls, item: EvidenceItem):
        return cls.model_validate(
            item.model_dump(mode="json", exclude={"storage_path", "user_id", "schema_version", "deleted_at"})
        )


class EvidenceDetail(EvidenceView):
    access_history: list[EvidenceAccess]
    access_count_returned: int


class EvidencePage(StrictModel):
    items: list[EvidenceView]
    next_cursor: str | None = None


class EvidenceURL(StrictModel):
    url: str
    expires_in: int


class AnalyseRequest(StrictModel):
    evidence_id: str = Field(pattern=RIGHTS_ID)


class ReviewRequest(StrictModel):
    fields: list[FieldReview] = Field(min_length=1, max_length=40)


def vault(request: Request) -> EvidenceVault:
    svc = services(request)
    return EvidenceVault(build_rights_store(svc.repo), svc.objects, svc.settings)


_UPLOAD_RESPONSES = {
    200: {"model": ApiResponse[Evidence | EvidenceView]},
    413: {"model": ApiResponse[None]},
    415: {"model": ApiResponse[None]},
}


@router.post(
    "/evidence/upload",
    response_model=ApiResponse[Evidence | EvidenceView],
    status_code=201,
    responses=_UPLOAD_RESPONSES,
)
@router.post(
    "/evidence", response_model=ApiResponse[Evidence | EvidenceView], status_code=201, responses=_UPLOAD_RESPONSES
)
async def upload_evidence(
    request: Request,
    response: Response,
    principal: Caller,
    idempotency_key: IdempotencyKey,
    file: Annotated[UploadFile, File()],
    kind: Annotated[EvidenceKind | None, Form()] = None,
    category: Annotated[EvidenceCategory | None, Form()] = None,
    title: Annotated[str | None, Form(max_length=120)] = None,
) -> ApiResponse[Evidence | EvidenceView]:
    svc = services(request)
    uid = principal.user_id
    key = validate_key(idempotency_key)
    content_type = file.content_type
    limit = EVIDENCE_MAX_BYTES if category is not None else LEGACY_MAX_BYTES
    try:
        if (category is None) == (kind is None) or (kind is not None and title is not None):
            raise InvalidRequest()
        await require_consent(svc.repo, uid, Consent.WAGE_RECORDS)
        data = await file.read(limit + 1)
    finally:
        await file.close()
    if len(data) > limit:
        raise UploadTooLarge() if category is not None else LegacyUploadTooLarge()
    if content_type is None or (category is None and content_type not in LEGACY_TYPES):
        raise UnsupportedEvidence()
    async with svc.object_lock(uid):
        if category is not None:
            stored, created = await vault(request).upload(
                uid,
                data,
                content_type,
                category,
                title=title,
                idempotency_key=key,
                request_id=request.state.request_id,
            )
            if not created:
                response.status_code = 200
            return ok(request, EvidenceView.of(stored))
        await validate_upload(data, content_type)
        stored, created = await _upload_legacy(request, uid, data, content_type, kind, key)
        if not created:
            response.status_code = 200
        return ok(request, stored)


async def _upload_legacy(
    request: Request,
    uid: str,
    data: bytes,
    content_type: str,
    kind: EvidenceKind,
    key: str,
) -> tuple[Evidence | EvidenceView, bool]:
    diary = diary_store(request)
    store = build_rights_store(diary.repo)
    digest = sha256(data).hexdigest()
    active = await store.find_active_evidence(uid, digest)
    evidence_id = active.evidence_id if active else await store.legacy_upload_id(uid, digest, key)
    evidence = Evidence(
        evidence_id=evidence_id,
        user_id=uid,
        kind=kind,
        size_bytes=len(data),
        content_type=content_type,
        sha256=digest,
        storage_path=f"{user_prefix('evidence', uid)}{evidence_id}",
    )

    async def register(item: Evidence):
        return await store.register_legacy_evidence(item, key, request.state.request_id)

    if active is not None:
        stored = await store.register_legacy_evidence(
            evidence,
            key,
            request.state.request_id,
            existing_only=True,
        )
    else:
        stored = await publish_artifact(
            diary,
            services(request).objects,
            "evidence",
            evidence_id,
            evidence,
            data,
            content_type,
            register,
        )
    created = active is None and stored.storage_path == evidence.storage_path
    if not created and active is None and stored.storage_path != evidence.storage_path:
        try:
            await services(request).objects.delete(evidence.storage_path)
        except RuntimeFailure:
            pass  # The uncommitted object remains staged for scheduled cleanup.
    return (EvidenceView.of(stored) if isinstance(stored, EvidenceItem) else stored), created


@router.get("/evidence", response_model=ApiResponse[EvidencePage])
async def list_evidence(
    request: Request,
    principal: Caller,
    category: EvidenceCategory | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(pattern=RIGHTS_ID)] = None,
) -> ApiResponse[EvidencePage]:
    evidence = vault(request)
    rows = await evidence.list(principal.user_id, category=category, limit=limit + 1, after=cursor)
    next_cursor = rows[limit - 1].evidence_id if len(rows) > limit else None
    rows = await evidence.record_views(principal.user_id, rows[:limit], request_id=request.state.request_id)
    return ok(request, EvidencePage(items=[EvidenceView.of(item) for item in rows], next_cursor=next_cursor))


@router.get("/evidence/{evidence_id}", response_model=ApiResponse[EvidenceDetail])
async def evidence_detail(request: Request, principal: Caller, evidence_id: RightsId) -> ApiResponse[EvidenceDetail]:
    evidence = vault(request)
    uid = principal.user_id
    item = await evidence.get(uid, evidence_id, request_id=request.state.request_id)
    access = await evidence.access_log(uid, evidence_id, limit=20)
    return ok(
        request,
        EvidenceDetail(
            **EvidenceView.of(item).model_dump(),
            access_history=access,
            access_count_returned=len(access),
        ),
    )


@router.delete("/evidence/{evidence_id}", response_model=ApiResponse[None])
async def delete_evidence(request: Request, principal: Caller, evidence_id: RightsId) -> ApiResponse[None]:
    async with services(request).object_lock(principal.user_id):
        await vault(request).delete(principal.user_id, evidence_id, request_id=request.state.request_id)
    return ok(request, None)


@router.get("/evidence/{evidence_id}/url", response_model=ApiResponse[EvidenceURL])
async def evidence_url(request: Request, principal: Caller, evidence_id: RightsId) -> ApiResponse[EvidenceURL]:
    url, duration = await vault(request).signed_url(principal.user_id, evidence_id, request_id=request.state.request_id)
    return ok(request, EvidenceURL(url=url, expires_in=duration))


@router.get(
    "/evidence/{evidence_id}/download",
    response_class=Response,
    responses={200: {"content": {kind: {"schema": {"type": "string", "format": "binary"}} for kind in EXTENSIONS}}},
)
async def download_evidence(
    request: Request,
    principal: Caller,
    evidence_id: RightsId,
    token: Annotated[str | None, Query(max_length=100)] = None,
) -> Response:
    uid = principal.user_id
    row = await services(request).repo.get_doc(uid, "evidence", evidence_id) if token is None else None
    item, data = await vault(request).read_bytes(
        uid,
        evidence_id,
        token=token,
        legacy_download=row is not None and "kind" in row,
        request_id=request.state.request_id,
    )
    return Response(
        data,
        media_type=item.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="evidence-{evidence_id}.{EXTENSIONS[item.content_type]}"',
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        },
    )


async def _extraction_request(request: Request, principal: Caller, evidence_id: str, *, new_extraction: bool = False):
    svc = services(request)
    uid = principal.user_id
    await require_consent(svc.repo, uid, Consent.WAGE_RECORDS)
    evidence = vault(request)
    item, data = await evidence.read_bytes(
        uid, evidence_id, request_id=request.state.request_id, analyse=True, new_extraction=new_extraction
    )
    locale = await worker_locale(svc.repo, uid)
    context = _context(request, principal)

    async def check_permission() -> None:
        await svc.repo.check_active(uid)
        await require_consent(svc.repo, uid, Consent.WAGE_RECORDS)
        current = await evidence.store.get_evidence_item(uid, evidence_id)
        evidence.check_usable(current, new_extraction=new_extraction)

    context.before_model_dispatch = check_permission
    await check_permission()
    return item, data, locale, context


@router.post(
    "/evidence/{evidence_id}/extract",
    response_model=ApiResponse[ExtractionProposal],
    responses={415: {"model": ApiResponse[None]}, 502: {"model": ApiResponse[None]}},
)
async def extract_evidence(
    request: Request, principal: Caller, evidence_id: RightsId
) -> ApiResponse[ExtractionProposal]:
    item, data, locale, context = await _extraction_request(request, principal, evidence_id)
    try:
        extract = integration("haqmera.automation.evidence_ai", "extract_payment")
        proposal, calls = await extract(
            services(request).model_client, data, item.content_type, locale.language, ctx=context
        )
        return ok(request, ExtractionProposal(payment=proposal, model_calls=calls))
    finally:
        context.finish_model_span()


@router.post(
    "/evidence/analyse",
    response_model=ApiResponse[EvidenceExtraction],
    status_code=201,
    responses={415: {"model": ApiResponse[None]}, 502: {"model": ApiResponse[None]}},
)
async def analyse_evidence(
    request: Request, principal: Caller, body: AnalyseRequest
) -> ApiResponse[EvidenceExtraction]:
    item, data, locale, context = await _extraction_request(request, principal, body.evidence_id, new_extraction=True)
    svc = services(request)
    try:
        try:
            extract = integration("haqmera.automation.evidence_ai", "extract_document")
        except AttributeError:
            raise NotImplementedFeature() from None
        result = await extract(
            svc.model_client,
            data,
            item.content_type,
            item.category,
            locale.language,
            ctx=context,
        )
        try:
            fields, warnings, calls = result
            if not fields and not calls:
                if "text_too_long" in warnings:
                    raise EvidenceAnalysisTooLarge()
                if "unsupported" in warnings:
                    if svc.model_client is None:
                        raise ModelUnavailable()
                    raise UnsupportedAnalysis()
            if not fields:
                raise InvalidModelOutput()
            models_used = context.snapshot()["models_used"]
            proposal = EvidenceExtraction(
                extraction_id=uuid4().hex,
                user_id=principal.user_id,
                evidence_id=item.evidence_id,
                fields=[
                    ExtractedField.model_validate(
                        field.model_dump() if isinstance(field, ExtractedField) else field
                    ).model_copy(
                        update={
                            "review": "proposed",
                            "corrected_value": None,
                            "reviewed_at": None,
                        }
                    )
                    for field in fields
                ],
                warnings=warnings,
                model=models_used[0] if len(models_used) == 1 else None,
                model_calls=calls,
                authenticity_note=_AUTHENTICITY[LOCALE_KEYS.index(locale.key)],
            )
        except (ValidationError, TypeError, ValueError):
            raise InvalidModelOutput() from None
        await build_rights_store(svc.repo).save_extraction(proposal, require_consent=True)
        return ok(request, proposal)
    finally:
        context.finish_model_span()


@router.get("/evidence/extractions/{extraction_id}", response_model=ApiResponse[EvidenceExtraction])
async def get_extraction(
    request: Request, principal: Caller, extraction_id: RightsId
) -> ApiResponse[EvidenceExtraction]:
    await require_consent(services(request).repo, principal.user_id, Consent.WAGE_RECORDS)
    return ok(request, await vault(request).get_extraction(principal.user_id, extraction_id))


@router.post("/evidence/extractions/{extraction_id}/review", response_model=ApiResponse[EvidenceExtraction])
async def review_evidence(
    request: Request,
    principal: Caller,
    extraction_id: RightsId,
    body: ReviewRequest,
) -> ApiResponse[EvidenceExtraction]:
    await require_consent(services(request).repo, principal.user_id, Consent.WAGE_RECORDS)
    return ok(request, await vault(request).review(principal.user_id, extraction_id, body.fields))
