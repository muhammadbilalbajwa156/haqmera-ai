"""Phase 2 endpoints: onboarding, employment, preferences, Personal Assistant (greeting, message, tour, speech),
memory view and account data rights. Same auth, rate limits, envelope and error codes as Phase 1."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Body, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import ConfigDict, Field

from haqmera.api import agent as agent_api
from haqmera.api.account_data import export_archive, export_metadata, purge_account
from haqmera.api.errors import API_ERROR_RESPONSES
from haqmera.api.routes import Caller, ResourceId, ok, services
from haqmera.api.voice import _runtime as _voice_runtime
from haqmera.api.voice import _upload as _voice_upload
from haqmera.assistant.account import DELETE_CONFIRMATION, memory_view
from haqmera.assistant.employment import create_employment, delete_employment, list_employment, patch_employment
from haqmera.assistant.greeting import GreetingService, record_greeting_shown
from haqmera.assistant.localisation import from_preferences
from haqmera.assistant.onboarding import OnboardingService, OnboardingTurn
from haqmera.assistant.onboarding_voice import OnboardingVoice
from haqmera.assistant.preferences import get_preferences, patch_preferences
from haqmera.assistant.speech import SpeechAudio, SpeechRequest, TextToSpeech
from haqmera.assistant.tour import TourService, tour_steps
from haqmera.core.localization import Locale
from haqmera.runtime.errors import BudgetExceeded, Forbidden, InvalidRequest
from haqmera.schemas.assistant import (
    AccountDeletionResult,
    AccountExport,
    EmploymentDetails,
    EmploymentPatch,
    EmploymentProfile,
    GreetingEvent,
    GreetingRequest,
    GreetingResponse,
    LocalisationView,
    MemoryCategory,
    OnboardingConfirmRequest,
    OnboardingRespondRequest,
    OnboardingStartRequest,
    OnboardingStep,
    Preferences,
    PreferencesPatch,
    TourProgressRequest,
    TourView,
)
from haqmera.schemas.common import ApiResponse, StrictModel
from haqmera.schemas.envelope import AgentMessageRequest
from haqmera.voice.tts import synthesis_reservation

router = APIRouter(responses=API_ERROR_RESPONSES)
_ONBOARDING_ETAG = {
    200: {"headers": {"ETag": {"description": "Current onboarding draft revision", "schema": {"type": "string"}}}}
}
_ONBOARDING_EDIT = {**_ONBOARDING_ETAG, 409: {"model": ApiResponse[None]}}


class PreferencesView(StrictModel):
    preferences: Preferences
    localisation: LocalisationView


class OnboardingVoiceFields(StrictModel):
    step: OnboardingStep | None = None


class DeleteAccountRequest(StrictModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)  # compared exactly, never normalised

    confirmation: str = Field(max_length=40)  # must equal "DELETE MY ACCOUNT" (shown on the confirmation screen)


def _llm(request: Request):  # type: ignore[no-untyped-def]
    return services(request).model_client


def _onboarding(request: Request) -> OnboardingService:
    return OnboardingService(services(request).repo, _llm(request))


# ------------------------------------------------------------------ onboarding


@router.post("/onboarding/start", response_model=ApiResponse[OnboardingTurn], responses=_ONBOARDING_ETAG)
async def onboarding_start(
    request: Request, response: Response, principal: Caller, body: OnboardingStartRequest
) -> ApiResponse[OnboardingTurn]:
    turn = await _onboarding(request).start(principal, body)
    response.headers["ETag"] = turn.etag
    return ok(request, turn)


@router.post("/onboarding/respond", response_model=ApiResponse[OnboardingTurn], responses=_ONBOARDING_EDIT)
async def onboarding_respond(
    request: Request,
    response: Response,
    principal: Caller,
    body: OnboardingRespondRequest,
    if_match: Annotated[str | None, Header(max_length=22)] = None,
) -> ApiResponse[OnboardingTurn]:
    ctx = agent_api._context(request, principal)
    try:
        turn = await _onboarding(request).respond(principal, body, ctx, if_match=if_match)
    finally:
        ctx.finish_model_span()
    response.headers["ETag"] = turn.etag
    return ok(request, turn)


@router.post(
    "/onboarding/voice",
    response_model=ApiResponse[OnboardingTurn],
    responses={**_ONBOARDING_EDIT, 415: {"model": ApiResponse[None]}},
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "audio": {
                                "type": "string",
                                "format": "binary",
                                "description": "WebM or Ogg Opus, up to 15 seconds.",
                            },
                            "step": {"type": "string", "enum": [step.value for step in OnboardingStep]},
                        },
                        "required": ["audio"],
                    }
                }
            },
        }
    },
)
async def onboarding_voice(
    request: Request,
    response: Response,
    principal: Caller,
    if_match: Annotated[str | None, Header(max_length=22)] = None,
) -> ApiResponse[OnboardingTurn]:
    fields, audio, content_type = await _voice_upload(request, OnboardingVoiceFields)
    ctx = agent_api._context(request, principal)
    try:
        turn = await OnboardingVoice(_onboarding(request), _voice_runtime(request).stt).respond(
            audio, content_type, fields.step, ctx, if_match=if_match
        )
    finally:
        ctx.finish_model_span()
    response.headers["ETag"] = turn.etag
    return ok(request, turn)


@router.get("/onboarding/status", response_model=ApiResponse[OnboardingTurn], responses=_ONBOARDING_ETAG)
async def onboarding_status(request: Request, response: Response, principal: Caller) -> ApiResponse[OnboardingTurn]:
    turn = await _onboarding(request).status(principal)
    response.headers["ETag"] = turn.etag
    return ok(request, turn)


@router.post("/onboarding/confirm", response_model=ApiResponse[OnboardingTurn], responses=_ONBOARDING_EDIT)
async def onboarding_confirm(
    request: Request,
    response: Response,
    principal: Caller,
    body: OnboardingConfirmRequest,
    if_match: Annotated[str | None, Header(max_length=22)] = None,
) -> ApiResponse[OnboardingTurn]:
    turn = await _onboarding(request).confirm(principal, body, if_match=if_match)
    response.headers["ETag"] = turn.etag
    return ok(request, turn)


# ------------------------------------------------------------------ employment


@router.get("/employment", response_model=ApiResponse[list[EmploymentProfile]])
async def employment_list(request: Request, principal: Caller) -> ApiResponse[list[EmploymentProfile]]:
    return ok(request, await list_employment(services(request).repo, principal))


@router.post("/employment", response_model=ApiResponse[EmploymentProfile], status_code=201)
async def employment_create(
    request: Request, principal: Caller, body: EmploymentDetails
) -> ApiResponse[EmploymentProfile]:
    return ok(request, await create_employment(services(request).repo, principal, body))


@router.patch("/employment/{employment_id}", response_model=ApiResponse[EmploymentProfile])
async def employment_patch(
    request: Request,
    response: Response,
    principal: Caller,
    employment_id: ResourceId,
    body: EmploymentPatch,
    if_match: Annotated[str | None, Header(max_length=22)] = None,
) -> ApiResponse[EmploymentProfile]:
    version = None
    if if_match is not None:
        value = if_match.strip('"')
        if not value.isdecimal():
            raise InvalidRequest()
        version = int(value)
    record = await patch_employment(services(request).repo, principal, employment_id, body, expected_version=version)
    response.headers["ETag"] = f'"{record.version}"'
    return ok(request, record)


@router.delete("/employment/{employment_id}", response_model=ApiResponse[dict])
async def employment_delete(request: Request, principal: Caller, employment_id: ResourceId) -> ApiResponse[dict]:
    await delete_employment(services(request).repo, principal, employment_id)
    return ok(request, {"deleted": employment_id})


# ------------------------------------------------------------------ preferences


@router.get("/preferences", response_model=ApiResponse[PreferencesView])
async def preferences_get(request: Request, principal: Caller) -> ApiResponse[PreferencesView]:
    prefs = await get_preferences(services(request).repo, principal.user_id)
    return ok(request, PreferencesView(preferences=prefs, localisation=from_preferences(prefs)))


@router.patch("/preferences", response_model=ApiResponse[PreferencesView])
async def preferences_patch(
    request: Request, principal: Caller, body: PreferencesPatch
) -> ApiResponse[PreferencesView]:
    prefs = await patch_preferences(services(request).repo, principal.user_id, body)
    return ok(request, PreferencesView(preferences=prefs, localisation=from_preferences(prefs)))


# ------------------------------------------------------------------ Personal Assistant


@router.post("/assistant/greeting", response_model=ApiResponse[GreetingResponse])
async def assistant_greeting(
    request: Request, principal: Caller, body: GreetingRequest
) -> ApiResponse[GreetingResponse]:
    repo = services(request).repo
    greeting = await GreetingService(repo).greet(principal, body)
    if greeting.speak:
        await record_greeting_shown(repo, principal.user_id)
    return ok(request, greeting)


@router.post("/assistant/message", response_model=ApiResponse[agent_api.AgentMessageResponse])
async def assistant_message(
    request: Request, principal: Caller, body: AgentMessageRequest
) -> ApiResponse | JSONResponse:
    """The Personal Assistant's conversational entry point. Same pipeline as /agent/message (HaqMeraCore routes
    to the Personal Assistant or the Rights & Resolution agent)."""
    return await agent_api.message(request, principal, body)


@router.get("/assistant/tour", response_model=ApiResponse[TourView])
async def assistant_tour(request: Request, principal: Caller) -> ApiResponse[TourView]:
    return ok(request, await TourService(services(request).repo).view(principal))


@router.post("/assistant/tour/progress", response_model=ApiResponse[TourView])
async def assistant_tour_progress(
    request: Request, principal: Caller, body: TourProgressRequest
) -> ApiResponse[TourView]:
    return ok(request, await TourService(services(request).repo).progress(principal, body))


_TTS: TextToSpeech | None = None


@router.post(
    "/assistant/speech", response_model=ApiResponse[SpeechAudio], responses={501: {"model": ApiResponse[None]}}
)
async def assistant_speech(request: Request, principal: Caller, body: SpeechRequest) -> ApiResponse[SpeechAudio]:
    """MP3 for server-generated text only (greeting / tour step / current onboarding question)."""
    global _TTS
    svc = services(request)
    prefs = await get_preferences(svc.repo, principal.user_id)
    if prefs.quiet_mode:
        raise Forbidden()
    locale = Locale(prefs.language, prefs.script)
    text, cacheable = "", False
    language = prefs.language
    if body.source == "greeting":
        greeting = await GreetingService(svc.repo).greet(
            principal, GreetingRequest(event=GreetingEvent.MANUAL_REPLAY), reserve_playback=False
        )
        text, cacheable = greeting.text, False
        language = greeting.localisation.language
    elif body.source == "tour_step":
        steps = tour_steps(locale, prefs.assistant_voice)
        if body.index is None or not 0 <= body.index < len(steps):
            raise InvalidRequest()
        text, cacheable = steps[body.index].speak_text, True
    if body.source == "onboarding_question":
        turn = await _onboarding(request).status(principal)
        # Speak in the language the onboarding is being conducted in (it may differ from saved preferences).
        text, cacheable, language = turn.speak_text, turn.step != OnboardingStep.REVIEW, turn.localisation.language
    ctx = agent_api._context(request, principal)
    ctx.charge_tool("voice_synthesize")
    if synthesis_reservation(text) > ctx.budget.cost_limit_usd:
        raise BudgetExceeded()
    if _TTS is None:
        _TTS = TextToSpeech(svc.settings.google_cloud_project)
    audio = await _TTS.synthesize(
        text, language, prefs.assistant_voice, cacheable=cacheable, allow_experimental=body.allow_experimental
    )
    return ok(request, audio)


# ------------------------------------------------------------------ memory & account


@router.get("/assistant/memory", response_model=ApiResponse[dict])
async def assistant_memory(
    request: Request, principal: Caller, categories: Annotated[list[MemoryCategory], Query(min_length=1, max_length=9)]
) -> ApiResponse[dict]:
    """Task-scoped memory: only the requested categories are read."""
    return ok(request, await memory_view(services(request).repo, principal, categories))


@router.get(
    "/account/export",
    response_model=ApiResponse[AccountExport],
    responses={200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}},
)
async def account_export(request: Request, principal: Caller, format: Literal["json", "zip"] = "json"):
    if format == "zip":
        return await export_archive(request, principal)
    return ok(request, await export_metadata(request, principal))


@router.delete(
    "/account",
    response_model=ApiResponse[AccountDeletionResult],
    responses={
        403: {"model": ApiResponse[None], "description": "Account deletion is forbidden for shared demo accounts."}
    },
)
async def account_delete(
    request: Request, principal: Caller, body: Annotated[DeleteAccountRequest, Body()]
) -> ApiResponse[AccountDeletionResult]:
    return ok(request, await purge_account(request, principal, body.confirmation))


@router.post("/account/logout-all", response_model=ApiResponse[dict])
async def account_logout_all(request: Request, principal: Caller) -> ApiResponse[dict]:
    """Revoke Firebase sessions and invalidate the local verifier cache."""
    svc = services(request)
    revoked = False
    if svc.settings.auth_mode == "firebase":
        await svc.firebase.revoke_sessions(principal.user_id)
        revoked = True
    return ok(request, {"revoked": revoked})


__all__ = ["DELETE_CONFIRMATION", "router"]
