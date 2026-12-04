"""Authenticated diary CRUD, attendance and overtime views, and offline sync."""

import base64
import binascii
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import AwareDatetime, Field, JsonValue, ValidationError
from starlette.responses import JSONResponse

from haqmera.api.errors import API_ERROR_RESPONSES, failure_body
from haqmera.api.phase3_common import JobQuery, Phase3Id, Trigger, diary_store, job_ids, monitor
from haqmera.api.routes import Caller, IdempotencyKey, ok
from haqmera.runtime.errors import InvalidRequest, NotFound
from haqmera.runtime.idempotency import validate_key
from haqmera.schemas.common import ApiResponse, StrictModel
from haqmera.schemas.diary import (
    DiaryRecord,
    DiaryRecordInput,
    DiaryRecordPatch,
    RecordKind,
    SyncOperation,
    SyncResponse,
)
from haqmera.storage.diary import RecordPosition, VersionConflict, record_position
from haqmera.storage.records import DEFAULT_EMPLOYMENT_ID, key_digest
from haqmera.sync.service import sync_records

router = APIRouter(
    responses={
        **API_ERROR_RESPONSES,
        404: {"model": ApiResponse[None]},
        409: {"model": ApiResponse[None]},
    }
)
_ETAG = {"headers": {"ETag": {"description": "Current record version", "schema": {"type": "string"}}}}
_CURSOR_HEADER = {
    200: {"headers": {"X-Next-Cursor": {"description": "Cursor for the next page", "schema": {"type": "string"}}}}
}
_CREATE_REPLAY = {200: {"model": ApiResponse[DiaryRecord], **_ETAG}, 201: _ETAG}
_VERSIONED = {200: _ETAG, 409: {"model": ApiResponse[None], **_ETAG}}
IfMatch = Annotated[str | None, Header(max_length=22)]
ListLimit = Annotated[int, Query(ge=1, le=500)]
CursorParam = Annotated[str | None, Query(max_length=256, pattern=r"^[A-Za-z0-9_-]+$")]
ATTENDANCE = {RecordKind.WORK_DAY, RecordKind.HOLIDAY, RecordKind.ABSENCE}


class DiaryCursor(StrictModel):
    day: date | None
    created_at: AwareDatetime
    record_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")


def _next_cursor(record: DiaryRecord) -> str:
    day, created_at, record_id = record_position(record)
    payload = DiaryCursor(day=day, created_at=created_at, record_id=record_id).model_dump_json()
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def _parse_cursor(value: str | None) -> RecordPosition | None:
    if value is None:
        return None
    try:
        data = base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
        cursor = DiaryCursor.model_validate_json(data)
    except (binascii.Error, ValidationError):
        raise InvalidRequest() from None
    return cursor.day, cursor.created_at, cursor.record_id


class DiaryPatchRequest(DiaryRecordPatch):
    base_version: int | None = Field(default=None, ge=1)


class DiaryDeleteRequest(StrictModel):
    base_version: int | None = Field(default=None, ge=1)
    reason: str | None = Field(default=None, max_length=200)


class SyncBatch(StrictModel):
    device_id: str = Field(min_length=4, max_length=64)
    operations: list[SyncOperation | JsonValue] = Field(min_length=1, max_length=100)


def _version(base_version: int | None, if_match: str | None) -> int:
    if if_match is not None:
        version = if_match[1:-1]
        if not (if_match.startswith('"') and if_match.endswith('"') and version.isascii() and version.isdecimal()):
            raise InvalidRequest()
        if int(version) < 1 or (base_version is not None and base_version != int(version)):
            raise InvalidRequest()
        return int(version)
    if base_version is None:
        raise InvalidRequest()
    return base_version


def _response(request: Request, response: Response, record: DiaryRecord) -> ApiResponse[DiaryRecord]:
    response.headers["ETag"] = f'"{record.version}"'
    return ok(request, record)


async def _create(
    request: Request,
    response: Response,
    principal: Caller,
    body: DiaryRecordInput,
    key: str,
) -> ApiResponse[DiaryRecord]:
    store = diary_store(request)
    key = validate_key(key)
    employment_id = DEFAULT_EMPLOYMENT_ID
    if body.employment_id is not None:
        employment_id, _ = await job_ids(store.repo, principal, body.employment_id)
    record, created = await store.create_record(
        DiaryRecord(
            **body.model_dump(exclude={"employment_id"}),
            user_id=principal.user_id,
            employment_id=employment_id,
            record_id=key_digest(key),
            idempotency_key=key,
        ),
        bind_primary=body.employment_id is None,
    )
    if created:
        await monitor(store, record.user_id, "record_created", {record.employment_id})
    else:
        response.status_code = 200
    return _response(request, response, record)


async def _list(
    request: Request,
    response: Response,
    principal: Caller,
    employment_id: str | None,
    start: date | None,
    end: date | None,
    kinds: set[RecordKind] | None,
    limit: int,
    *,
    include_deleted: bool = False,
    cursor: str | None = None,
) -> ApiResponse[list[DiaryRecord]]:
    if start is not None and end is not None and start > end:
        raise InvalidRequest()
    store = diary_store(request)
    if employment_id is not None:
        await job_ids(store.repo, principal, employment_id)
    records = await store.list_records_page(
        principal.user_id,
        employment_id=employment_id,
        start=start,
        end=end,
        kinds=kinds,
        include_deleted=include_deleted,
        limit=limit + 1,
        after=_parse_cursor(cursor),
    )
    if len(records) > limit:
        response.headers["X-Next-Cursor"] = _next_cursor(records[limit - 1])
    return ok(request, records[:limit])


@router.post("/diary/records", response_model=ApiResponse[DiaryRecord], status_code=201, responses=_CREATE_REPLAY)
async def create_record(
    request: Request, response: Response, principal: Caller, body: DiaryRecordInput, idempotency_key: IdempotencyKey
) -> ApiResponse[DiaryRecord]:
    return await _create(request, response, principal, body, idempotency_key)


@router.get("/diary/records", response_model=ApiResponse[list[DiaryRecord]], responses=_CURSOR_HEADER)
async def list_records(
    request: Request,
    response: Response,
    principal: Caller,
    employment_id: JobQuery = None,
    start: date | None = None,
    end: date | None = None,
    kind: Annotated[set[RecordKind] | None, Query()] = None,
    include_deleted: bool = False,
    limit: ListLimit = 100,
    cursor: CursorParam = None,
) -> ApiResponse[list[DiaryRecord]]:
    return await _list(
        request,
        response,
        principal,
        employment_id,
        start,
        end,
        kind,
        limit,
        include_deleted=include_deleted,
        cursor=cursor,
    )


@router.get("/diary/records/{record_id}", response_model=ApiResponse[DiaryRecord], responses={200: _ETAG})
async def get_record(
    request: Request, response: Response, principal: Caller, record_id: Phase3Id
) -> ApiResponse[DiaryRecord]:
    record = await diary_store(request).get_record(principal.user_id, record_id)
    if record is None:
        raise NotFound()
    return _response(request, response, record)


def _conflict(request: Request, exc: VersionConflict) -> JSONResponse:
    failure = failure_body(request.state.request_id, exc.error_code, exc.message)
    return JSONResponse(
        failure.model_dump(mode="json"),
        status_code=409,
        headers={"ETag": f'"{exc.current.version}"'},
    )


@router.patch("/diary/records/{record_id}", response_model=ApiResponse[DiaryRecord], responses=_VERSIONED)
async def update_record(
    request: Request,
    response: Response,
    principal: Caller,
    record_id: Phase3Id,
    body: DiaryPatchRequest,
    if_match: IfMatch = None,
) -> ApiResponse[DiaryRecord] | JSONResponse:
    patch = DiaryRecordPatch.model_validate(
        {**body.model_dump(exclude_unset=True), "base_version": _version(body.base_version, if_match)}
    )
    store = diary_store(request)
    try:
        updated = await store.update_record(principal.user_id, record_id, patch)
    except VersionConflict as exc:
        return _conflict(request, exc)
    await monitor(store, principal.user_id, "record_updated", {updated.employment_id})
    return _response(request, response, updated)


@router.delete("/diary/records/{record_id}", response_model=ApiResponse[DiaryRecord], responses=_VERSIONED)
async def delete_record(
    request: Request,
    response: Response,
    principal: Caller,
    record_id: Phase3Id,
    if_match: IfMatch = None,
    base_version: Annotated[int | None, Query(ge=1)] = None,
    body: DiaryDeleteRequest | None = None,
) -> ApiResponse[DiaryRecord] | JSONResponse:
    store = diary_store(request)
    body = body or DiaryDeleteRequest()
    if base_version is not None and body.base_version is not None and base_version != body.base_version:
        raise InvalidRequest()
    version = _version(body.base_version or base_version, if_match)
    try:
        deleted = await store.delete_record(principal.user_id, record_id, version, body.reason)
    except VersionConflict as exc:
        return _conflict(request, exc)
    await monitor(store, principal.user_id, "record_deleted", {deleted.employment_id})
    return _response(request, response, deleted)


@router.post("/diary/sync", response_model=ApiResponse[SyncResponse])
async def sync(request: Request, principal: Caller, body: SyncBatch) -> ApiResponse[SyncResponse]:
    store = diary_store(request)

    async def resolve(requested: str | None) -> str:
        return (await job_ids(store.repo, principal, requested))[0]

    async def after_writes(trigger: Trigger, jobs: set[str]) -> None:
        await monitor(store, principal.user_id, trigger, jobs)

    result = await sync_records(
        store, principal.user_id, body.operations, resolve_employment=resolve, after_writes=after_writes
    )
    return ok(request, result)


@router.post("/attendance", response_model=ApiResponse[DiaryRecord], status_code=201, responses=_CREATE_REPLAY)
async def create_attendance(
    request: Request, response: Response, principal: Caller, body: DiaryRecordInput, idempotency_key: IdempotencyKey
) -> ApiResponse[DiaryRecord]:
    if body.kind not in ATTENDANCE:
        raise InvalidRequest()
    return await _create(request, response, principal, body, idempotency_key)


@router.get("/attendance", response_model=ApiResponse[list[DiaryRecord]], responses=_CURSOR_HEADER)
async def list_attendance(
    request: Request,
    response: Response,
    principal: Caller,
    employment_id: JobQuery = None,
    start: date | None = None,
    end: date | None = None,
    limit: ListLimit = 100,
    cursor: CursorParam = None,
) -> ApiResponse[list[DiaryRecord]]:
    return await _list(request, response, principal, employment_id, start, end, ATTENDANCE, limit, cursor=cursor)


@router.post("/overtime", response_model=ApiResponse[DiaryRecord], status_code=201, responses=_CREATE_REPLAY)
async def create_overtime(
    request: Request, response: Response, principal: Caller, body: DiaryRecordInput, idempotency_key: IdempotencyKey
) -> ApiResponse[DiaryRecord]:
    if body.kind != RecordKind.OVERTIME:
        raise InvalidRequest()
    return await _create(request, response, principal, body, idempotency_key)


@router.get("/overtime", response_model=ApiResponse[list[DiaryRecord]], responses=_CURSOR_HEADER)
async def list_overtime(
    request: Request,
    response: Response,
    principal: Caller,
    employment_id: JobQuery = None,
    start: date | None = None,
    end: date | None = None,
    limit: ListLimit = 100,
    cursor: CursorParam = None,
) -> ApiResponse[list[DiaryRecord]]:
    return await _list(
        request, response, principal, employment_id, start, end, {RecordKind.OVERTIME}, limit, cursor=cursor
    )
