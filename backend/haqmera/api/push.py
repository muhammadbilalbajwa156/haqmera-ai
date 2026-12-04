"""Worker opt-in and a scheduler-only dispatch for existing in-app notifications."""

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Request, Response

from haqmera.api.routes import Caller, ok, services
from haqmera.core.interfaces import Repository
from haqmera.notifications.push.fcm import FCM
from haqmera.notifications.push.service import (
    NoticeId,
    OpenedNotice,
    PushCounts,
    PushService,
    RegisterDevice,
    RemoveDevice,
)
from haqmera.notifications.push.settings import PushSettings, push_settings
from haqmera.runtime.errors import Forbidden
from haqmera.schemas.common import ApiResponse
from haqmera.security.scheduler_auth import require_scheduler

router = APIRouter(prefix="/push", tags=["push"])
scheduler_router = APIRouter(tags=["internal"])
Config = Annotated[PushSettings, Depends(push_settings)]


@router.post("/devices", status_code=204)
async def register_device(request: Request, principal: Caller, body: RegisterDevice, config: Config) -> Response:
    if not config.enabled:
        raise Forbidden()
    await PushService(services(request).repo, config).register(principal.user_id, body)
    return Response(status_code=204)


@router.delete("/devices", status_code=204)
async def delete_device(request: Request, principal: Caller, body: RemoveDevice, config: Config) -> Response:
    await PushService(services(request).repo, config).remove(principal.user_id, body.device_id)
    return Response(status_code=204)


@router.get("/notices/{notice_id}", response_model=ApiResponse[OpenedNotice])
async def open_notice(
    request: Request, principal: Caller, notice_id: NoticeId, config: Config
) -> ApiResponse[OpenedNotice]:
    notice = await PushService(services(request).repo, config).open_notice(principal.user_id, notice_id)
    return ok(request, notice)


@scheduler_router.post(
    "/internal/jobs/push",
    dependencies=[Depends(require_scheduler)],
    response_model=ApiResponse[PushCounts],
)
async def run_push(request: Request, config: Config) -> ApiResponse[PushCounts]:
    if not config.enabled:
        raise Forbidden()
    return ok(request, await dispatch_push(services(request).repo, config))


async def dispatch_push(repo: Repository, config: PushSettings) -> PushCounts:
    if not config.enabled:
        return PushCounts(validate_only=config.validate_only)
    async with httpx.AsyncClient(timeout=config.http_timeout_seconds) as client:
        sender = FCM(config.project, client, validate_only=config.validate_only)
        return await PushService(repo, config).run(sender.send)
