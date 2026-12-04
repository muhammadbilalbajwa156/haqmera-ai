"""Owner-scoped reminder management."""

from fastapi import APIRouter, Request
from pydantic import ValidationError

from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.phase3_common import Phase3Id, diary_store, integration, job_ids
from haqmera.api.routes import Caller, IdempotencyKey, ok
from haqmera.automation.proposals import ReminderSchedule
from haqmera.runtime.errors import InvalidRequest, NotFound
from haqmera.runtime.idempotency import validate_key
from haqmera.schemas.assistant import Weekday
from haqmera.schemas.common import ApiResponse, utcnow
from haqmera.schemas.diary import Reminder, ReminderPatch
from haqmera.security.consent import Consent, require_consent
from haqmera.storage.records import key_digest

router = APIRouter(
    responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}, 409: {"model": ApiResponse[None]}}
)


def _schedule(reminder: Reminder) -> Reminder:
    if (
        reminder.local_time.tzinfo is not None
        or (reminder.weekday is not None and reminder.weekday not in set(Weekday))
        or (reminder.weekday is not None and reminder.day_of_month is not None)
    ):
        raise InvalidRequest()
    next_occurrence = integration("haqmera.automation.reminders", "next_occurrence")
    try:
        reminder.next_run_at = next_occurrence(reminder, utcnow())
    except ValueError:
        raise InvalidRequest() from None
    return reminder


@router.get("/reminders", response_model=ApiResponse[list[Reminder]])
async def list_reminders(request: Request, principal: Caller) -> ApiResponse[list[Reminder]]:
    return ok(request, await diary_store(request).list_reminders(principal.user_id))


@router.post("/reminders", response_model=ApiResponse[Reminder], status_code=201)
async def create_reminder(
    request: Request, principal: Caller, body: ReminderSchedule, idempotency_key: IdempotencyKey
) -> ApiResponse[Reminder]:
    store = diary_store(request)
    key = validate_key(idempotency_key)
    await require_consent(store.repo, principal.user_id, Consent.WAGE_RECORDS)
    if body.employment_id is not None:
        await job_ids(store.repo, principal, body.employment_id)
    reminder = _schedule(
        Reminder(**body.model_dump(), reminder_id=key_digest(key), user_id=principal.user_id, next_run_at=utcnow())
    )
    return ok(request, await store.save_reminder(reminder, fingerprint=key_digest(body.model_dump_json())))


@router.patch("/reminders/{reminder_id}", response_model=ApiResponse[Reminder])
async def update_reminder(
    request: Request, principal: Caller, reminder_id: Phase3Id, patch: ReminderPatch
) -> ApiResponse[Reminder]:
    store = diary_store(request)
    await require_consent(store.repo, principal.user_id, Consent.WAGE_RECORDS)
    current = await store.get_reminder(principal.user_id, reminder_id)
    if current is None:
        raise NotFound()
    try:
        candidate = Reminder.model_validate(
            {**current.model_dump(), **patch.model_dump(exclude_unset=True), "updated_at": utcnow()}
        )
    except ValidationError:
        raise InvalidRequest() from None
    return ok(request, await store.save_reminder(_schedule(candidate), previous=current))
