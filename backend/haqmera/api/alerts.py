"""Worker-owned durable alerts and in-app notifications."""

from typing import Annotated

from fastapi import APIRouter, Query, Request

from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.phase3_common import Phase3Id, diary_store, integration, worker_locale
from haqmera.api.routes import Caller, ok
from haqmera.core.localization import Locale
from haqmera.runtime.errors import NotFound, NotImplementedFeature
from haqmera.schemas.common import ApiResponse
from haqmera.schemas.diary import Alert, AlertStatus, AlertView, Notification

router = APIRouter(responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}})
Limit = Annotated[int, Query(ge=1, le=200)]


class NotificationView(Notification):
    title: str
    body: str


def render_alert_view(alert: Alert, locale: Locale) -> AlertView:
    try:
        render = integration("haqmera.automation.copy3", "render_alert")
    except NotImplementedFeature:
        return AlertView(**alert.model_dump(), title=alert.message_key, message=alert.message_key)
    return render(alert, locale)


@router.get("/alerts", response_model=ApiResponse[list[AlertView]])
async def list_alerts(
    request: Request, principal: Caller, status: Annotated[set[AlertStatus] | None, Query()] = None, limit: Limit = 50
) -> ApiResponse[list[AlertView]]:
    store = diary_store(request)
    locale = await worker_locale(store.repo, principal.user_id)
    alerts = await store.list_alerts(principal.user_id, statuses=status, limit=limit)
    return ok(request, [render_alert_view(alert, locale) for alert in alerts])


@router.get("/alerts/{alert_id}", response_model=ApiResponse[AlertView])
async def get_alert(request: Request, principal: Caller, alert_id: Phase3Id) -> ApiResponse[AlertView]:
    store = diary_store(request)
    alert = await store.get_alert(principal.user_id, alert_id)
    if alert is None:
        raise NotFound()
    return ok(request, render_alert_view(alert, await worker_locale(store.repo, principal.user_id)))


async def _set_status(
    request: Request, principal: Caller, alert_id: str, status: AlertStatus
) -> ApiResponse[AlertView]:
    store = diary_store(request)
    alert = await store.set_alert_status(principal.user_id, alert_id, status)
    return ok(request, render_alert_view(alert, await worker_locale(store.repo, principal.user_id)))


@router.post("/alerts/{alert_id}/read", response_model=ApiResponse[AlertView])
async def read_alert(request: Request, principal: Caller, alert_id: Phase3Id) -> ApiResponse[AlertView]:
    return await _set_status(request, principal, alert_id, AlertStatus.READ)


@router.post("/alerts/{alert_id}/dismiss", response_model=ApiResponse[AlertView])
async def dismiss_alert(request: Request, principal: Caller, alert_id: Phase3Id) -> ApiResponse[AlertView]:
    return await _set_status(request, principal, alert_id, AlertStatus.DISMISSED)


@router.get("/notifications", response_model=ApiResponse[list[NotificationView]])
async def list_notifications(
    request: Request, principal: Caller, unread_only: bool = False, limit: Limit = 50
) -> ApiResponse[list[NotificationView]]:
    store = diary_store(request)
    locale = await worker_locale(store.repo, principal.user_id)
    items = await store.list_notifications(principal.user_id, unread_only=unread_only, limit=limit)
    return ok(request, [_notification_view(item, locale) for item in items])


def _notification_view(item: Notification, locale: Locale) -> NotificationView:
    render = integration("haqmera.automation.copy3", "render_notification")
    return NotificationView(**item.model_dump(), **render(item, locale))


@router.post("/notifications/{notification_id}/read", response_model=ApiResponse[NotificationView])
async def read_notification(
    request: Request, principal: Caller, notification_id: Phase3Id
) -> ApiResponse[NotificationView]:
    store = diary_store(request)
    item = await store.read_notification(principal.user_id, notification_id)
    return ok(request, _notification_view(item, await worker_locale(store.repo, principal.user_id)))
