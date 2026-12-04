"""Generate, list and download worker-owned contractual reports."""

import re
from functools import partial
from hashlib import sha256
from typing import Annotated, Literal

from anyio.to_thread import run_sync
from fastapi import APIRouter, Query, Request, Response

from haqmera.api.alerts import render_alert_view
from haqmera.api.artifacts import publish_artifact
from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.ledger_api import load_ledger_inputs
from haqmera.api.phase3_common import Phase3Id, diary_store, worker_locale
from haqmera.api.routes import Caller, IdempotencyKey, ok, services
from haqmera.core.localization import Locale
from haqmera.reports.csv import render_csv, report_format
from haqmera.reports.pdf import render_report
from haqmera.runtime.errors import InvalidRequest, NotFound, Unavailable
from haqmera.runtime.idempotency import validate_key
from haqmera.schemas.common import ApiResponse, Script, StrictModel
from haqmera.schemas.diary import ReportKind, ReportMeta, ReportRequest
from haqmera.security.consent import Consent, allows, require_consent
from haqmera.storage.objects import user_prefix
from haqmera.storage.records import key_digest

router = APIRouter(
    responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}, 409: {"model": ApiResponse[None]}}
)


ReportFormat = Literal["pdf", "csv"]


class ReportView(ReportMeta):
    format: ReportFormat


class ReportPage(StrictModel):
    items: list[ReportView]
    next_cursor: str | None


_CREATE_REPLAY = {200: {"model": ApiResponse[ReportView]}}
_CONTENT_TYPES = {"pdf": "application/pdf", "csv": "text/csv"}


def _view(meta: ReportMeta) -> ReportView:
    return ReportView(**meta.model_dump(), format=report_format(meta.storage_path))


class ReportCreate(ReportRequest):
    script: Script | None = None
    include_worker_name: bool = False


async def _generate(
    request: Request,
    response: Response,
    principal: Caller,
    body: ReportCreate,
    idempotency_key: str,
    format: ReportFormat,
) -> ApiResponse[ReportView]:
    svc = services(request)
    store = diary_store(request)
    uid = principal.user_id
    await require_consent(store.repo, uid, Consent.WAGE_RECORDS)
    report_id = key_digest(validate_key(idempotency_key))
    fingerprint = key_digest(body.model_dump_json() + (":csv" if format == "csv" else ""))
    async with svc.object_lock(uid):
        existing = await store.get_report(uid, report_id)
        if existing is not None:
            response.status_code = 200
            return ok(request, _view(await store.register_report(existing, fingerprint)))
        prefs = await worker_locale(store.repo, uid)
        locale = Locale(
            body.language or prefs.language, body.script or (prefs.script if body.language is None else Script.NATIVE)
        )
        inputs = await load_ledger_inputs(request, principal, body.start, body.end, body.employment_id)
        ledger = inputs.ledger()
        alerts = []
        if body.kind == ReportKind.DISCREPANCIES:
            alerts = [render_alert_view(alert, locale) for alert in inputs.detect(ledger)]
        worker_name = None
        if body.include_worker_name:
            profile = await store.repo.get_profile(uid)
            if profile is not None and allows(profile, Consent.PROFILE_DETAILS):
                worker_name = profile.display_name
        # Keep the reference section scoped to sources that contributed to the selected ledger period.
        used_ids = set(ledger.record_ids)
        referenced = [record for record in inputs.records if record.record_id in used_ids]
        render = (
            partial(render_csv, body.kind, ledger, worker_name, alerts)
            if format == "csv"
            else partial(
                render_report, body.kind, locale, worker_name, (body.start, body.end), ledger, referenced, alerts
            )
        )
        data = await run_sync(render, abandon_on_cancel=True)
        meta = ReportMeta(
            report_id=report_id,
            user_id=uid,
            kind=body.kind,
            employment_id=inputs.job,
            start=body.start,
            end=body.end,
            language=locale.language,
            pages=len(re.findall(rb"/Type /Page\b", data)) if format == "pdf" else 0,
            size_bytes=len(data),
            sha256=sha256(data).hexdigest(),
            storage_path=f"{user_prefix('reports', uid)}{report_id}-{fingerprint}"
            + ("-csv" if format == "csv" else ""),
            record_ids=ledger.record_ids,
        )
        stored = await publish_artifact(
            store,
            svc.objects,
            "reports",
            report_id,
            meta,
            data,
            _CONTENT_TYPES[format],
            lambda item: store.register_report(item, fingerprint),
        )
        if stored.storage_path != meta.storage_path:
            response.status_code = 200
        return ok(request, _view(stored))


@router.post("/reports/wages", response_model=ApiResponse[ReportView], status_code=201, responses=_CREATE_REPLAY)
async def create_wage_report(
    request: Request,
    response: Response,
    principal: Caller,
    body: ReportCreate,
    idempotency_key: IdempotencyKey,
    format: ReportFormat = "pdf",
) -> ApiResponse[ReportView]:
    if body.kind == ReportKind.ATTENDANCE or (body.kind == ReportKind.DAILY_STATEMENT and body.start != body.end):
        raise InvalidRequest()
    return await _generate(request, response, principal, body, idempotency_key, format)


@router.post("/reports/attendance", response_model=ApiResponse[ReportView], status_code=201, responses=_CREATE_REPLAY)
async def create_attendance_report(
    request: Request,
    response: Response,
    principal: Caller,
    body: ReportCreate,
    idempotency_key: IdempotencyKey,
    format: ReportFormat = "pdf",
) -> ApiResponse[ReportView]:
    if body.kind != ReportKind.ATTENDANCE:
        raise InvalidRequest()
    return await _generate(request, response, principal, body, idempotency_key, format)


@router.get("/reports", response_model=ApiResponse[ReportPage])
async def list_reports(
    request: Request,
    principal: Caller,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    cursor: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9_-]{8,64}$")] = None,
) -> ApiResponse[ReportPage]:
    uid = principal.user_id
    rows = await diary_store(request).list_reports(uid, limit=limit + 1, after=cursor)
    items = [_view(row) for row in rows[:limit] if _owned_report(row, uid)]
    return ok(request, ReportPage(items=items, next_cursor=rows[limit - 1].report_id if len(rows) > limit else None))


def _owned_report(meta: ReportMeta, uid: str) -> bool:
    return meta.user_id == uid and meta.storage_path.startswith(user_prefix("reports", uid))


async def _get_report(request: Request, user_id: str, report_id: str) -> ReportMeta:
    meta = await diary_store(request).get_report(user_id, report_id)
    if meta is None or not _owned_report(meta, user_id):
        raise NotFound()
    return meta


@router.get("/reports/{report_id}", response_model=ApiResponse[ReportView])
async def get_report(request: Request, principal: Caller, report_id: Phase3Id) -> ApiResponse[ReportView]:
    return ok(request, _view(await _get_report(request, principal.user_id, report_id)))


@router.get(
    "/reports/{report_id}/download",
    response_class=Response,
    responses={
        200: {"content": {mime: {"schema": {"type": "string", "format": "binary"}} for mime in _CONTENT_TYPES.values()}}
    },
)
async def download_report(request: Request, principal: Caller, report_id: Phase3Id) -> Response:
    meta = await _get_report(request, principal.user_id, report_id)
    data = await services(request).objects.get(meta.storage_path)
    if data is None:
        raise NotFound()
    if len(data) != meta.size_bytes or sha256(data).hexdigest() != meta.sha256:
        raise Unavailable()
    format = report_format(meta.storage_path)
    return Response(
        data,
        media_type=_CONTENT_TYPES[format],
        headers={
            "Content-Disposition": f'attachment; filename="{meta.kind.value}-{report_id}.{format}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
