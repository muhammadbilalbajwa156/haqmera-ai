"""Authenticated case tracking and report downloads."""

from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field

from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.evidence import RIGHTS_ID, RightsId
from haqmera.api.routes import Caller, IdempotencyKey, ok, services
from haqmera.cases.service import CaseService
from haqmera.schemas.common import ApiResponse, StrictModel
from haqmera.schemas.rights import Case, CaseEvent, CaseExternalStatus, CaseInternalStatus
from haqmera.storage.rights_store import build_rights_store

router = APIRouter(
    responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}, 409: {"model": ApiResponse[None]}}
)


class CaseDetail(Case):
    timeline: list[CaseEvent]


class AttachEvidence(StrictModel):
    evidence_id: str = Field(pattern=RIGHTS_ID)


class FollowUp(StrictModel):
    note: str = Field(min_length=1, max_length=1000)
    follow_up_date: date | None = None
    documents_requested: bool = False


class InternalUpdate(StrictModel):
    status: CaseInternalStatus
    note: str | None = Field(default=None, max_length=1000)
    resolution: str | None = Field(default=None, max_length=1000)


class ExternalUpdate(StrictModel):
    status: CaseExternalStatus
    note: str = Field(min_length=1, max_length=1000)
    official_reference: str | None = Field(default=None, max_length=80)
    version: int | None = Field(default=None, ge=1)
    content_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")


def _service(request: Request) -> CaseService:
    svc = services(request)
    return CaseService(build_rights_store(svc.repo), svc.objects)


@router.get("/cases", response_model=ApiResponse[list[CaseDetail | Case]])
async def list_cases(
    request: Request,
    principal: Caller,
    status: Literal["active", "resolved"] | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    include_timeline: bool = False,
) -> ApiResponse[list[CaseDetail | Case]]:
    service = _service(request)
    rows = await service.store.list_cases(
        principal.user_id,
        active=None if status is None else status == "active",
        limit=limit,
    )
    if not include_timeline:
        return ok(request, rows)
    return ok(
        request,
        [
            CaseDetail(
                **case.model_dump(), timeline=await service.store.list_case_events(principal.user_id, case.case_id)
            )
            for case in rows
        ],
    )


@router.get("/cases/{case_id}", response_model=ApiResponse[CaseDetail])
async def get_case(request: Request, principal: Caller, case_id: RightsId) -> ApiResponse[CaseDetail]:
    service = _service(request)
    case = await service.get(principal.user_id, case_id)
    events = await service.timeline(principal.user_id, case_id)
    return ok(request, CaseDetail(**case.model_dump(), timeline=events))


@router.post("/cases/{case_id}/evidence", response_model=ApiResponse[Case])
async def attach_evidence(
    request: Request, principal: Caller, case_id: RightsId, body: AttachEvidence
) -> ApiResponse[Case]:
    return ok(request, await _service(request).attach_evidence(principal.user_id, case_id, body.evidence_id))


@router.post("/cases/{case_id}/follow-up", response_model=ApiResponse[Case])
async def add_follow_up(
    request: Request, principal: Caller, case_id: RightsId, body: FollowUp, idempotency_key: IdempotencyKey
) -> ApiResponse[Case]:
    return ok(
        request,
        await _service(request).add_note(
            principal.user_id,
            case_id,
            body.note,
            follow_up_date=body.follow_up_date,
            documents_requested=body.documents_requested,
            idempotency_key=idempotency_key,
        ),
    )


@router.post("/cases/{case_id}/status", response_model=ApiResponse[Case])
async def set_status(request: Request, principal: Caller, case_id: RightsId, body: InternalUpdate) -> ApiResponse[Case]:
    return ok(
        request,
        await _service(request).set_internal_status(
            principal.user_id,
            case_id,
            body.status,
            note=body.note,
            resolution=body.resolution,
        ),
    )


@router.post("/cases/{case_id}/external", response_model=ApiResponse[Case])
async def record_external(
    request: Request, principal: Caller, case_id: RightsId, body: ExternalUpdate
) -> ApiResponse[Case]:
    return ok(
        request,
        await _service(request).record_external(
            principal.user_id,
            case_id,
            body.status,
            note=body.note,
            official_reference=body.official_reference,
            version=body.version,
            content_sha256=body.content_sha256,
        ),
    )


@router.get(
    "/cases/{case_id}/report",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}},
)
async def case_report(
    request: Request,
    principal: Caller,
    case_id: RightsId,
    language: Literal["ur", "en"] | None = None,
) -> Response:
    data = await _service(request).report_pdf(principal.user_id, case_id, language=language)
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="case-{case_id}.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/cases/{case_id}", response_model=ApiResponse[None])
async def delete_case(request: Request, principal: Caller, case_id: RightsId) -> ApiResponse[None]:
    await _service(request).delete(principal.user_id, case_id)
    return ok(request, None)
