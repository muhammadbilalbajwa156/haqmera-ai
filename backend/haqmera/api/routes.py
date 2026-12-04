"""Deterministic, authenticated worker endpoints."""

import asyncio
import base64
from datetime import date
from importlib import import_module
from typing import Annotated, Self
from uuid import uuid4

from fastapi import APIRouter, Depends, Header, Path, Query, Request, Response
from pydantic import Field, StrictBool, ValidationError

from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.services import Services
from haqmera.assistant.employment import list_employment
from haqmera.assistant.onboarding import mirror_to_profile
from haqmera.core.interfaces import Principal
from haqmera.memory.sessions import SessionView, conversation
from haqmera.observability.executions import AggregateRow, ExecutionRecord
from haqmera.runtime.errors import InvalidRequest, NotFound, NotImplementedFeature
from haqmera.runtime.idempotency import validate_key
from haqmera.runtime.writes import set_consents, store_profile_patch, store_wage
from haqmera.schemas.assistant import EmploymentProfile
from haqmera.schemas.common import ApiResponse, StrictModel, utcnow
from haqmera.schemas.domain import EmploymentInfo, ProfilePatch, WageEntry, WageEntryDraft, WageSummary, WorkerProfile
from haqmera.security.auth import get_principal, require_developer
from haqmera.security.consent import Consent, allows
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID, key_digest

router = APIRouter(responses=API_ERROR_RESPONSES)
Caller = Annotated[Principal, Depends(get_principal)]
Developer = Annotated[Principal, Depends(require_developer)]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
ResourceId = Annotated[str, Path(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._~-]+$")]
Start = Annotated[date | None, Query()]
End = Annotated[date | None, Query()]


class ConsentPatch(StrictModel):
    consents: dict[Consent, StrictBool] = Field(min_length=1, max_length=len(Consent))


class WageCursor(StrictModel):
    day: date
    key: str = Field(pattern=r"^[a-f0-9]{64}$")

    @classmethod
    def decode(cls, cursor: str) -> Self:
        try:
            return cls.model_validate_json(
                base64.b64decode(cursor + "=" * (-len(cursor) % 4), altchars=b"-_", validate=True)
            )
        except (ValidationError, ValueError):
            raise InvalidRequest() from None

    @classmethod
    def encode(cls, entry: WageEntry) -> str:
        cursor = cls(day=entry.work_date, key=key_digest(entry.idempotency_key))
        return base64.urlsafe_b64encode(cursor.model_dump_json().encode()).decode().rstrip("=")


def ok[T](request: Request, data: T, *, request_id: str | None = None) -> ApiResponse[T]:
    return ApiResponse(ok=True, data=data, request_id=request_id or request.state.request_id)


def services(request: Request) -> Services:
    return request.app.state.services


def validate_resource_id(value: str) -> None:
    if (
        not 1 <= len(value) <= 128
        or not value.isascii()
        or any(not (char.isalnum() or char in "._~-") for char in value)
    ):
        raise InvalidRequest()


@router.post("/sessions", response_model=ApiResponse[SessionView], status_code=201)
async def create_session(request: Request, principal: Caller) -> ApiResponse[SessionView]:
    session_id = uuid4().hex
    now = utcnow().isoformat()
    data = {"created_at": now, "updated_at": now}
    await services(request).repo.save_session(principal.user_id, session_id, data)
    return ok(request, conversation(session_id, data, include_history=False))


@router.get(
    "/sessions/{session_id}", response_model=ApiResponse[SessionView], responses={404: {"model": ApiResponse[None]}}
)
async def read_session(request: Request, principal: Caller, session_id: ResourceId) -> ApiResponse[SessionView]:
    repo = services(request).repo
    session = await repo.get_session(principal.user_id, session_id)
    if session is None:
        raise NotFound()
    profile = await repo.get_profile(principal.user_id)
    return ok(request, conversation(session_id, session, include_history=allows(profile, Consent.CONVERSATION_HISTORY)))


@router.get("/profile", response_model=ApiResponse[WorkerProfile], responses={404: {"model": ApiResponse[None]}})
async def get_profile(request: Request, response: Response, principal: Caller) -> ApiResponse[WorkerProfile]:
    profile = await services(request).repo.get_profile(principal.user_id)
    if profile is None:
        raise NotFound()
    response.headers["ETag"] = f'"{profile.version}"'
    return ok(request, profile)


@router.patch("/profile", response_model=ApiResponse[WorkerProfile], responses={409: {"model": ApiResponse[None]}})
async def patch_profile(
    request: Request,
    response: Response,
    principal: Caller,
    patch: ProfilePatch,
    if_match: Annotated[str | None, Header(max_length=22)] = None,
) -> ApiResponse[WorkerProfile]:
    version = None
    if if_match is not None:
        value = if_match.removeprefix('"').removesuffix('"')
        if not value.isascii() or not value.isdecimal() or if_match != f'"{value}"':
            raise InvalidRequest()
        version = int(value)
    profile = await store_profile_patch(services(request).repo, principal.user_id, patch, expected_version=version)
    response.headers["ETag"] = f'"{profile.version}"'
    return ok(request, profile)


@router.patch("/profile/consents", response_model=ApiResponse[WorkerProfile])
async def patch_consents(
    request: Request, response: Response, principal: Caller, patch: ConsentPatch
) -> ApiResponse[WorkerProfile]:
    profile = await set_consents(services(request).repo, principal.user_id, patch.consents)
    response.headers["ETag"] = f'"{profile.version}"'
    return ok(request, profile)


def _validate_window(start: date | None, end: date | None) -> None:
    if start is not None and end is not None and start > end:
        raise InvalidRequest()


@router.get(
    "/wages",
    response_model=ApiResponse[list[WageEntry]],
    responses={
        200: {"headers": {"X-Next-Cursor": {"description": "Next wage-history page", "schema": {"type": "string"}}}}
    },
)
async def list_wages(
    request: Request,
    response: Response,
    principal: Caller,
    start: Start = None,
    end: End = None,
    limit: Annotated[int, Query(ge=1, le=250)] = 100,
    cursor: Annotated[str | None, Query(max_length=256, pattern=r"^[A-Za-z0-9_-]+$")] = None,
) -> ApiResponse[list[WageEntry]]:
    _validate_window(start, end)
    repo = services(request).repo
    page = getattr(repo, "list_wage_entries_page", None)
    if page is None:
        if cursor is not None:
            raise NotImplementedFeature()
        return ok(request, await repo.list_wage_entries(principal.user_id, start=start, end=end, limit=limit))
    position = WageCursor.decode(cursor) if cursor is not None else None
    after = (position.day, position.key) if position is not None else None
    entries = await page(principal.user_id, start=start, end=end, limit=limit + 1, after=after)
    if len(entries) > limit:
        response.headers["X-Next-Cursor"] = WageCursor.encode(entries[limit - 1])
    return ok(request, entries[:limit])


@router.post("/wages", response_model=ApiResponse[WageEntry], responses={409: {"model": ApiResponse[None]}})
async def create_wage(
    request: Request,
    response: Response,
    principal: Caller,
    draft: WageEntryDraft,
    idempotency_key: IdempotencyKey,
) -> ApiResponse[WageEntry]:
    entry = await store_wage(
        services(request).repo,
        principal.user_id,
        draft,
        key=validate_key(idempotency_key),
        request_id=request.state.request_id,
    )
    from haqmera.api.phase3_common import diary_store, monitor

    if entry.employment_id is not None:
        await monitor(diary_store(request), principal.user_id, "wage_entry", {entry.employment_id})
    else:
        await monitor(diary_store(request), principal.user_id, "wage_entry")

    response.headers["X-Request-ID"] = entry.source_request_id
    return ok(request, entry, request_id=entry.source_request_id)


@router.get("/wages/summary", response_model=ApiResponse[WageSummary], responses={501: {"model": ApiResponse[None]}})
async def wage_summary(
    request: Request, principal: Caller, start: Start = None, end: End = None
) -> ApiResponse[WageSummary]:
    _validate_window(start, end)
    try:
        calculator = import_module("haqmera.tools.wage_calculator")
    except ModuleNotFoundError as exc:
        if exc.name != "haqmera.tools.wage_calculator":
            raise
        raise NotImplementedFeature() from None
    repo = services(request).repo
    entries = await repo.list_wage_entries(principal.user_id, start=start, end=end, limit=1001)
    if len(entries) > 1000:
        raise InvalidRequest()
    profile = await repo.get_profile(principal.user_id)
    employment = EmploymentInfo()
    employment_by_job: dict[str, EmploymentInfo] = {}
    if profile is not None and allows(profile, Consent.EMPLOYMENT_DETAILS):
        employment = profile.employment
        jobs = await list_employment(repo, principal) if entries else []
        jobs_by_id = {job.employment_id: job for job in jobs}
        job_ids = {entry.employment_id for entry in entries if entry.employment_id is not None}
        archived = await asyncio.gather(
            *(repo.get_doc(principal.user_id, "archived_employment", job_id) for job_id in job_ids - jobs_by_id.keys())
        )
        for row in archived:
            if row is not None and row.get("user_id") == principal.user_id:
                job = EmploymentProfile.model_validate(row)
                jobs_by_id.setdefault(job.employment_id, job)
        for job_id in job_ids:
            job = jobs_by_id.get(job_id)
            if job is not None:
                employment_by_job[job_id] = employment if job.is_primary else mirror_to_profile(job)
            elif job_id != DEFAULT_EMPLOYMENT_ID:
                employment_by_job[job_id] = EmploymentInfo()
    summarize = getattr(calculator, "summarize", None)
    if summarize is None and hasattr(calculator, "summarize_wages"):
        result = calculator.summarize_wages(
            principal.user_id, entries, employment, employment_by_job=employment_by_job, start=start, end=end
        )
    elif summarize is not None:
        result = summarize(entries, employment)
    else:
        raise NotImplementedFeature()
    return ok(
        request,
        WageSummary.model_validate(result).model_copy(
            update={
                "user_id": principal.user_id,
                **{
                    key: value for key, value in {"period_start": start, "period_end": end}.items() if value is not None
                },
            }
        ),
    )


@router.get(
    "/wages/entries/{entry_id}", response_model=ApiResponse[WageEntry], responses={404: {"model": ApiResponse[None]}}
)
async def read_wage(request: Request, principal: Caller, entry_id: ResourceId) -> ApiResponse[WageEntry]:
    lookup = getattr(services(request).repo, "get_wage_entry", None)
    if lookup is None:
        raise NotImplementedFeature()
    entry = await lookup(principal.user_id, entry_id)
    if entry is None:
        raise NotFound()
    return ok(request, entry)


@router.get(
    "/executions/{request_id}",
    response_model=ApiResponse[ExecutionRecord],
    responses={404: {"model": ApiResponse[None]}},
)
async def read_execution(request: Request, principal: Caller, request_id: ResourceId) -> ApiResponse[ExecutionRecord]:
    lookup = getattr(services(request).repo, "get_execution", None)
    if lookup is None:
        raise NotImplementedFeature()
    record = await lookup(principal.user_id, request_id)
    if record is None:
        raise NotFound()
    if "error_codes" in record:
        record.setdefault("errors", record.pop("error_codes"))
        record.setdefault("tool_statuses", {})
    return ok(request, ExecutionRecord.model_validate(record))


@router.get("/dev/observability/summary", response_model=ApiResponse[list[AggregateRow]])
async def observability_summary(request: Request, _principal: Developer) -> ApiResponse[list[AggregateRow]]:
    return ok(request, services(request).observatory.summary())


@router.get("/dev/traces/recent", response_model=ApiResponse[list[ExecutionRecord]])
async def recent_traces(
    request: Request,
    _principal: Developer,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> ApiResponse[list[ExecutionRecord]]:
    return ok(request, services(request).observatory.recent(limit))
