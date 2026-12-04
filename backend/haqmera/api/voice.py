"""Authenticated, bounded turn-based voice transport for the existing assistant."""

from __future__ import annotations

from collections.abc import Callable
from hashlib import sha256
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field, ValidationError, model_validator
from python_multipart.exceptions import FormParserError
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from haqmera.api import agent as agent_api
from haqmera.api.errors import API_ERROR_RESPONSES, send_failure
from haqmera.api.routes import Caller, ok, services
from haqmera.assistant.greeting import GreetingService, record_greeting_shown
from haqmera.assistant.speech import TextToSpeech, clear_scoped_speech
from haqmera.core.localization import Locale
from haqmera.models.errors import RETRYABLE_MODEL_TURN_ERRORS
from haqmera.models.genai_client import GenAIClient
from haqmera.runtime.approval import RETRYABLE_APPROVAL_ERRORS
from haqmera.runtime.context import RequestExecutionContext, within_deadline
from haqmera.runtime.errors import BudgetExceeded, ConfirmationExpired, Conflict, InvalidRequest, NotFound
from haqmera.runtime.rate_limit import DailyQuota, FirestoreWindowLimiter, TokenBucketLimiter
from haqmera.schemas.assistant import GreetingEvent, GreetingRequest, GreetingResponse
from haqmera.schemas.common import (
    ApiResponse,
    ErrorCode,
    ExecutionStatus,
    InputSource,
    Intent,
    Language,
    StrictModel,
)
from haqmera.schemas.envelope import (
    AgentConfirmRequest,
    AgentMessageRequest,
    AgentMessageResponse,
    PendingConfirmation,
    StateChangeKind,
)
from haqmera.security.consent import Consent, allows
from haqmera.storage.records import is_expired
from haqmera.voice import confirm as voice_confirm
from haqmera.voice import tts
from haqmera.voice.amounts import normalize_amount_words
from haqmera.voice.audio import AudioTooLarge, UnsupportedAudio
from haqmera.voice.case_status import case_readback
from haqmera.voice.preferences import (
    GreetingPreferencesOverlay,
    VoicePreferences,
    VoicePreferencesPatch,
    effective_locale,
    load_preferences,
    update_preferences,
)
from haqmera.voice.sessions import (
    ReplayUnavailable,
    ResponseCache,
    SessionExpired,
    SessionStore,
    SessionView,
    VoiceSession,
    digest,
)
from haqmera.voice.settings import MAX_MULTIPART_BYTES, VoiceSettings
from haqmera.voice.spoken import no_speech_prompt, speech_unavailable, spoken_rights
from haqmera.voice.stt import PROVIDER as CLOUD_STT_PROVIDER
from haqmera.voice.stt import SpeechToText, Transcript, recognition_reservation
from haqmera.voice.wage_slots import voice_payment_slots

router = APIRouter(
    responses={
        **API_ERROR_RESPONSES,
        **{status: {"model": ApiResponse[None]} for status in (404, 409, 410, 415)},
    }
)
VoiceId = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
UtteranceId = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
ConfirmationId = Annotated[str, Field(pattern=r"^[A-Za-z0-9._~-]{1,128}$")]


class SessionRequest(StrictModel):
    session_id: VoiceId | None = None
    language: Language | None = None


class SessionRef(StrictModel):
    session_id: VoiceId


class SessionStatus(SessionView):
    pending_confirmation: PendingConfirmation | None = None
    confirmation_readback: str | None = None
    financial_readback: list[dict[str, str]] = Field(default_factory=list)
    review_flags: list[str] = Field(default_factory=list)


class InterruptRequest(SessionRef):
    response_id: VoiceId | None = None


class TurnFields(SessionRef):
    utterance_id: UtteranceId
    language_hint: Language | None = None


class TranscriptRequest(SessionRef):
    utterance_id: UtteranceId | None = None
    language_hint: Language | None = None


class MessageRequest(TurnFields):
    transcript: str | None = Field(default=None, min_length=1, max_length=4000)
    confidence: float | None = Field(default=None, ge=0, le=1)
    action: Intent | None = None
    action_payload: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def require_input(self) -> MessageRequest:
        if (self.transcript is None and self.action is None) or (self.action_payload and self.action is None):
            raise ValueError("Specify a transcript or an explicit action.")
        return self


class SynthesisRequest(SessionRef):
    text: str | None = Field(default=None, min_length=1, max_length=tts.CHUNK_CHARS)
    response_id: VoiceId | None = None
    chunk_index: int = Field(default=0, ge=0, lt=tts.MAX_CHUNKS)
    allow_experimental: bool = False

    @model_validator(mode="after")
    def require_source(self) -> SynthesisRequest:
        if (self.text is None) == (self.response_id is None) or (self.text is not None and self.chunk_index):
            raise ValueError("Specify one text or response id.")
        return self


class ConfirmRequest(SessionRef):
    confirmation_id: ConfirmationId
    transcript: str = Field(min_length=1, max_length=120)
    confidence: float | None = Field(default=None, ge=0, le=1)
    utterance_id: UtteranceId


class Playback(StrictModel):
    chunks: tts.Speakable
    language: Language


class VoiceMessage(StrictModel):
    response_id: VoiceId
    status: str
    text: str
    speakable: tts.Speakable
    interrupted: bool = False
    retryable: bool = False
    pending_confirmation: PendingConfirmation | None = None
    confirmation_readback: str | None = None
    financial_readback: list[dict[str, str]] = Field(default_factory=list)
    review_flags: list[str] = Field(default_factory=list)
    transcription: Transcript | None = None
    assistant: AgentMessageResponse | None = None
    usage: dict | None = None


class ConfirmationView(StrictModel):
    status: Literal["ask_again", "select_employer", "resolved", "failed", "retry"]
    text: str
    speakable: tts.Speakable
    confirmation_id: str
    assistant: AgentMessageResponse | None = None
    response_id: VoiceId | None = None
    interrupted: bool = False


class VoiceGreeting(GreetingResponse):
    speakable: tts.Speakable
    autoplay: bool
    response_id: VoiceId | None = None


class VoiceRuntime:
    def __init__(self, request: Request, settings: VoiceSettings | None = None) -> None:
        svc = services(request)
        self.settings = settings or VoiceSettings()
        self.sessions = SessionStore(svc.repo, self.settings)
        self.cache = ResponseCache()
        self.tts = TextToSpeech(svc.settings.google_cloud_project)
        llm = svc.model_client
        self.stt = SpeechToText(
            svc.settings.google_cloud_project,
            self.settings,
            self.tts,
            gemini=llm if isinstance(llm, GenAIClient) else None,
        )
        self.limiter = TokenBucketLimiter(self.settings.speech_rate_per_minute)
        shared = svc.shared_limiter
        self.daily = DailyQuota(
            self.settings.speech_requests_per_day,
            client=shared.client if shared is not None else None,
            namespace="voice-day",
        )
        self.shared_limiter = (
            FirestoreWindowLimiter(shared.client, self.settings.speech_rate_per_minute) if shared is not None else None
        )

    async def limit(self, uid: str) -> None:
        self.limiter.check(uid)
        if self.shared_limiter is not None:
            await self.shared_limiter.check(f"phase6-voice:{uid}", fail_closed=True)
        await self.daily.check(uid)


def _runtime(request: Request) -> VoiceRuntime:
    state = request.app.state
    runtime = getattr(state, "voice_runtime", None)
    if runtime is None:
        runtime = state.voice_runtime = VoiceRuntime(request)
    return runtime


def _scope(uid: str, session_id: str) -> str:
    return digest(uid, session_id)


class _MemoryMultipart(MultiPartParser):
    spool_max_size = MAX_MULTIPART_BYTES


async def _upload[T: StrictModel](request: Request, model: type[T]) -> tuple[T, bytes, str]:
    if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "multipart/form-data":
        raise UnsupportedAudio()

    async def bounded_stream():
        size = 0
        async for part in request.stream():
            size += len(part)
            if size > MAX_MULTIPART_BYTES:
                raise AudioTooLarge()
            yield part

    try:
        form = await _MemoryMultipart(
            request.headers,
            bounded_stream(),
            max_files=1,
            max_fields=3,
            max_part_size=256,
        ).parse()
    except (FormParserError, MultiPartException, UnicodeError):
        raise InvalidRequest() from None
    try:
        items = dict(form)
        file = items.pop("audio", None)
        if len(form.multi_items()) != len(form) or not isinstance(file, UploadFile):
            raise InvalidRequest()
        fields = model.model_validate(items)
        return fields, await file.read(), file.content_type or ""
    except ValidationError:
        raise InvalidRequest() from None
    finally:
        await form.close()


_AUDIO_SCHEMA = {
    "type": "object",
    "properties": {
        "session_id": {"type": "string"},
        "utterance_id": {"type": "string"},
        "language_hint": {"type": "string", "enum": ["ur", "en", "pa"]},
        "audio": {"type": "string", "format": "binary"},
    },
    "required": ["session_id", "audio"],
}
_UPLOAD_SCHEMA = {"multipart/form-data": {"schema": _AUDIO_SCHEMA}}
_MESSAGE_SCHEMA = {
    "type": "object",
    "required": ["session_id", "utterance_id"],
    "properties": {
        "session_id": {"type": "string"},
        "utterance_id": {"type": "string"},
        "language_hint": _AUDIO_SCHEMA["properties"]["language_hint"],
        "transcript": {"type": "string", "maxLength": 4000},
        "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        "action": {"type": "string", "enum": [intent.value for intent in Intent]},
        "action_payload": {"type": "object"},
    },
    "anyOf": [{"required": ["transcript"]}, {"required": ["action"]}],
}


async def _pending(request: Request, uid: str, session: VoiceSession) -> PendingConfirmation | None:
    if session.pending_id is None or session.pending_id in session.decisions:
        return None
    pending = await services(request).repo.get_confirmation(uid, session.pending_id)
    if pending is None or pending.resolved or is_expired(pending.expires_at):
        return None
    return pending if (pending.user_id, pending.session_id) == (uid, session.session_id) else None


@router.post("/voice/session", name="voice_session", response_model=ApiResponse[SessionStatus])
async def session(request: Request, principal: Caller, body: SessionRequest) -> ApiResponse[SessionStatus]:
    runtime = _runtime(request)
    uid = principal.user_id
    if body.session_id is None:
        prefs = await load_preferences(services(request).repo, uid)
        current = await runtime.sessions.create(uid, body.language or prefs.preferences.language)
    elif body.language is None:
        current = await runtime.sessions.get(uid, body.session_id)
    else:
        current = await runtime.sessions.update(
            uid, body.session_id, lambda value: setattr(value, "language", body.language)
        )
    pending = await _pending(request, uid, current)
    view = runtime.sessions.view(current).model_dump()
    view["pending_confirmation_id"] = pending.confirmation_id if pending else None
    readback = None
    flags = []
    if pending is None:
        view["pending_requires_job"] = False
    else:
        readback = pending.change.summary_for_user
        flags = current.pending_review_flags
        if pending.change.kind == StateChangeKind.WAGE_RECORD_CREATE:
            ctx = agent_api._context(request, principal)
            binding, name, _ = await voice_confirm.primary_job_for_review(services(request).repo, uid, ctx)
            requires_job = current.pending_requires_job or binding != current.pending_job_binding
            readback, _, _ = voice_confirm.wage_review(
                pending, "", None, primary_name=name, other_job_heard=requires_job
            )
            if requires_job:
                view["pending_requires_job"] = True
                flags = list(dict.fromkeys([*flags, "select_employer"]))
    return ok(
        request,
        SessionStatus(
            **view,
            pending_confirmation=pending,
            confirmation_readback=readback,
            financial_readback=voice_confirm.financial_readback(pending) if pending else [],
            review_flags=flags,
        ),
    )


@router.post(
    "/voice/transcribe",
    response_model=ApiResponse[Transcript],
    openapi_extra={"requestBody": {"required": True, "content": _UPLOAD_SCHEMA}},
)
async def transcribe(request: Request, principal: Caller) -> ApiResponse[Transcript]:
    runtime = _runtime(request)
    uid = principal.user_id
    fields, audio, content_type = await _upload(request, TranscriptRequest)
    value = await runtime.sessions.get(uid, fields.session_id)
    measured = runtime.stt.measure(audio, content_type)
    lang = fields.language_hint or value.language
    key = "stt_" + digest(fields.utterance_id or uuid4().hex)
    fingerprint = digest(fields.language_hint, content_type, sha256(audio).hexdigest())
    ctx = agent_api._context(request, principal)
    maximum = recognition_reservation(measured)
    if maximum > ctx.budget.cost_limit_usd:
        raise BudgetExceeded()
    attempt, limit = await runtime.sessions.begin(
        uid,
        fields.session_id,
        key,
        fingerprint,
        lease_seconds=ctx.remaining_seconds(),
        upper_cost=ctx.budget.cost_limit_usd if runtime.stt.uses_gemini(lang) else maximum,
        minimum_cost=maximum,
    )
    if attempt is None:
        cached = runtime.cache.get(uid, fields.session_id, key)
        if isinstance(cached, Transcript):
            return ok(request, cached)
        raise ReplayUnavailable()
    result = None
    sent = False
    try:
        ctx.budget.cost_limit_usd = max(0, limit - maximum)
        await runtime.limit(uid)
        sent = True
        result = await runtime.stt.transcribe(audio, content_type, lang, ctx)
    finally:
        ctx.finish_model_span()
        cloud_cost, model_speech = _recognition_cost(result, maximum if sent else 0)
        value = await runtime.sessions.finish(
            uid,
            fields.session_id,
            key,
            attempt,
            completed=result is not None and result.status != "error",
            actual_cost=cloud_cost + ctx.accounted_model_cost_usd,
            speech=result.usage if result else None,
            speech_cost_in_execution=model_speech,
            execution=ctx.snapshot(),
        )
    if value.ended or is_expired(value.expires_at):
        raise SessionExpired()
    if result.status != "error":
        runtime.cache.put(uid, fields.session_id, key, result)
    return ok(request, result)


async def _message_replay(
    request: Request, runtime: VoiceRuntime, uid: str, current: VoiceSession, key: str
) -> VoiceMessage:
    cached = runtime.cache.get(uid, current.session_id, key)
    if not isinstance(cached, VoiceMessage):
        raise ReplayUnavailable()
    interrupted = current.reply_id != cached.response_id or current.interrupted
    if cached.pending_confirmation is not None:
        pending = await _pending(request, uid, current)
        old = cached.pending_confirmation
        if pending is None or pending.confirmation_id != old.confirmation_id:
            return VoiceMessage(
                response_id=cached.response_id,
                status="review_closed",
                text=voice_confirm.closed_review(Locale(old.reply_language, old.reply_script)),
                speakable=tts.Speakable(),
                interrupted=True,
                usage=current.usage.model_dump(),
            )
    return cached.model_copy(update={"interrupted": interrupted, "usage": current.usage.model_dump()})


def _reply(
    result: AgentMessageResponse,
    response_id: str,
    text: str,
    confidence: float | None,
    transcription: Transcript | None,
    primary_name: str | None = None,
    other_job_heard: bool = False,
) -> tuple[VoiceMessage, bool]:
    pending = result.pending_confirmation
    pending = pending if pending is not None and not pending.resolved else None
    case_summary = case_readback(result)
    message = f"{case_summary} {result.message}" if case_summary else result.message
    review, flags, needs_job = None, [], False
    if pending is not None:
        review, flags, needs_job = voice_confirm.wage_review(
            pending,
            text,
            confidence,
            primary_name=primary_name,
            other_job_heard=other_job_heard,
        )
        if review != pending.change.summary_for_user and pending.change.summary_for_user in message:
            message = message.replace(pending.change.summary_for_user, review, 1)
        elif pending.change.summary_for_user not in message:
            message = f"{review} {message}"
    spoken = spoken_rights(result)
    if spoken:
        if pending is not None and review and review not in spoken:
            original = pending.change.summary_for_user
            spoken = spoken.replace(original, review, 1) if original in spoken else f"{review} {spoken}"
        if case_summary:
            spoken = f"{case_summary} {spoken}"
    return VoiceMessage(
        response_id=response_id,
        text=message,
        status=result.status.value,
        speakable=tts.speakable(spoken or message),
        pending_confirmation=pending,
        confirmation_readback=review,
        financial_readback=voice_confirm.financial_readback(pending) if pending else [],
        review_flags=flags,
        transcription=transcription,
        assistant=result,
    ), needs_job


async def _turn_action_payload(request: Request, schema: MessageRequest | None, ctx: RequestExecutionContext) -> dict:
    if schema is None:
        return {}
    payload = schema.action_payload
    if schema.action != Intent.DAILY_WAGE_RECORD:
        return payload
    if isinstance(record := payload.get("record"), dict) and record.get("kind", "payment") == "payment":
        return payload | {"record": voice_payment_slots(record)}
    draft = payload.get("draft", payload)
    if not isinstance(draft, dict) or not ({"amount_received_pkr", "amount"} & draft.keys()):
        return payload
    # Retain the legacy result shape for previously onboarded clients. New accounts use the diary
    # path so a legacy-form payload cannot bypass the saved-employment and wage-consent checks.
    ctx.charge_tool("get_profile")
    profile = await within_deadline(ctx, lambda: services(request).repo.get_profile(ctx.principal.user_id))
    if profile is not None and profile.onboarding_completed and allows(profile, Consent.WAGE_RECORDS):
        return payload
    date = draft.get("work_date", draft.get("date"))
    currency = str(draft.get("currency", "PKR")).strip().casefold()
    amount = (
        draft.get("amount_received_pkr", draft.get("amount"))
        if currency in {"pkr", "rs", "rs.", "rupee", "rupees", "₨", "روپے", "rupay"}
        else None
    )
    return {
        "record": voice_payment_slots(
            {
                "kind": "payment",
                "payment_type": "wage",
                "amount_pkr": amount,
                "work_date": date,
                "payment_date": date,
                "hours_worked": draft.get("hours_worked"),
                "note": draft.get("note"),
            }
        )
    }


@router.post(
    "/voice/message",
    response_model=ApiResponse[VoiceMessage],
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": _MESSAGE_SCHEMA},
                "multipart/form-data": {
                    "schema": {**_AUDIO_SCHEMA, "required": ["session_id", "utterance_id", "audio"]}
                },
            },
        }
    },
)
async def message(request: Request, principal: Caller) -> ApiResponse[VoiceMessage] | JSONResponse:
    runtime = _runtime(request)
    uid = principal.user_id
    stt_max = 0.0
    audio = None
    content_type = ""
    schema = None
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if media_type == "multipart/form-data":
        fields, audio, content_type = await _upload(request, TurnFields)
        stt_max = recognition_reservation(runtime.stt.measure(audio, content_type))
        fingerprint = digest(fields.model_dump(), content_type, sha256(audio).hexdigest())
    elif media_type == "application/json":
        try:
            schema = MessageRequest.model_validate_json(await request.body())
        except ValidationError:
            raise InvalidRequest() from None
        fields = schema
        fingerprint = digest(schema.model_dump())
    else:
        raise InvalidRequest()
    current = await runtime.sessions.get(uid, fields.session_id)
    language = fields.language_hint or current.language
    key = "turn_" + digest(fields.utterance_id)
    response_id = uuid4().hex
    ctx = agent_api._context(request, principal)
    if stt_max > ctx.budget.cost_limit_usd:
        raise BudgetExceeded()
    attempt, limit = await runtime.sessions.begin(
        uid,
        fields.session_id,
        key,
        fingerprint,
        lease_seconds=ctx.remaining_seconds(),
        upper_cost=ctx.budget.cost_limit_usd,
        minimum_cost=stt_max,
        turn_id=response_id,
    )
    if attempt is None:
        current = await runtime.sessions.get(uid, fields.session_id)
        return ok(request, await _message_replay(request, runtime, uid, current, key))

    transcription = None
    result = None
    voice = None
    pending_job_binding = None
    successful = needs_job = sent = False
    try:
        ctx.budget.cost_limit_usd = max(0, limit - stt_max)
        await runtime.limit(uid)
        text = schema.transcript if schema else None
        confidence = schema.confidence if schema else None
        if audio is not None:
            sent = True
            transcription = await runtime.stt.transcribe(audio, content_type, language, ctx)
            if transcription.status != "ok":
                status = "no_speech" if transcription.status == "no_speech" else "text_only"
                prefs = await effective_locale(services(request).repo, uid)
                locale = Locale(language, prefs.script)
                retry = no_speech_prompt(locale) if status == "no_speech" else speech_unavailable(locale)
                voice = VoiceMessage(
                    response_id=response_id,
                    text=retry,
                    status=status,
                    speakable=tts.speakable(retry) if status == "no_speech" else tts.Speakable(),
                    retryable=transcription.status == "error" and transcription.error != ErrorCode.VALIDATION_ERROR,
                    transcription=transcription,
                )
                successful = transcription.status == "no_speech"
            else:
                text, confidence = transcription.text, transcription.confidence
        if voice is None:
            if transcription is not None and transcription.provider != CLOUD_STT_PROVIDER:
                ctx.budget.cost_limit_usd = limit  # Gemini already charged the model budget.
            body = AgentMessageRequest(
                session_id=fields.session_id,
                client_operation_id=digest("voice-turn", fields.session_id, fields.utterance_id),
                text=normalize_amount_words(text) if text else None,
                source=InputSource.VOICE_TRANSCRIPT,
                client_language=language,
                action=schema.action if schema else None,
                action_payload=await _turn_action_payload(request, schema, ctx),
            )
            result = await agent_api._message(request, principal, body, ctx)
            if isinstance(result, AgentMessageResponse):
                pending = result.pending_confirmation
                primary, other_job = None, False
                if (
                    pending is not None
                    and not pending.resolved
                    and pending.change.kind == StateChangeKind.WAGE_RECORD_CREATE
                ):
                    pending_job_binding, primary, other_job = await voice_confirm.primary_job_for_review(
                        services(request).repo,
                        uid,
                        ctx,
                        text or "",
                    )
                voice, needs_job = _reply(
                    result, response_id, text or "", confidence, transcription, primary, other_job
                )
                successful = not (result.retryable or _retryable_turn(result))
                voice.retryable = not successful
            elif result.error and result.error.retryable and result.error.code in RETRYABLE_MODEL_TURN_ERRORS:
                voice = VoiceMessage(
                    response_id=response_id,
                    status=ExecutionStatus.FAILED.value,
                    text=result.error.message,
                    speakable=tts.speakable(result.error.message),
                    retryable=True,
                    transcription=transcription,
                )
    finally:
        ctx.finish_model_span()
        snapshot = ctx.snapshot()
        cloud_cost, model_speech = _recognition_cost(transcription, stt_max if sent else 0)

        def update(value: VoiceSession) -> None:
            if isinstance(result, AgentMessageResponse) and successful:
                pending = voice.pending_confirmation if voice else None
                value.pending_id = pending.confirmation_id if pending else None
                value.pending_requires_job = needs_job
                value.pending_job_binding = pending_job_binding
                value.pending_review_flags = voice.review_flags if pending else []
                if Intent.LANGUAGE_SELECTION in result.execution.intents and result.status == ExecutionStatus.SUCCESS:
                    value.language = result.language

        current = await runtime.sessions.finish(
            uid,
            fields.session_id,
            key,
            attempt,
            completed=successful,
            speech=transcription.usage if transcription else None,
            speech_cost_in_execution=model_speech,
            actual_cost=cloud_cost + ctx.accounted_model_cost_usd,
            execution=snapshot,
            apply=update,
        )
    if isinstance(result, ApiResponse) and voice is None:
        return send_failure(result)
    assert voice is not None
    if current.ended or is_expired(current.expires_at):
        raise SessionExpired()
    voice = voice.model_copy(
        update={
            "interrupted": current.interrupted,
            "usage": current.usage.model_dump(),
        }
    )
    if successful:
        runtime.cache.put(uid, fields.session_id, key, voice)
    if successful or (voice.retryable and voice.status in {"failed", "needs_clarification"}):
        reply_language = voice.assistant.language if voice.assistant else language
        runtime.cache.put(
            uid, fields.session_id, response_id, Playback(chunks=voice.speakable, language=reply_language)
        )
    return ok(request, voice)


def _retryable_turn(result: AgentMessageResponse) -> bool:
    return result.status == ExecutionStatus.FAILED and any(
        item.error_code
        in {
            *RETRYABLE_APPROVAL_ERRORS,
            ErrorCode.MODEL_UNAVAILABLE,
            ErrorCode.MODEL_QUOTA_EXHAUSTED,
            ErrorCode.MODEL_AUTH_FAILED,
            ErrorCode.BILLING_UNAVAILABLE,
            ErrorCode.BUDGET_EXCEEDED,
        }
        for item in result.results
    )


def _recognition_cost(transcript: Transcript | None, reservation: float) -> tuple[float, bool]:
    if transcript is None:
        return reservation, False
    if transcript.provider != CLOUD_STT_PROVIDER:
        return 0, True  # Already charged as a model call.
    billed = transcript.usage.estimated_cost_usd
    return (reservation if billed is None else billed), False


def _require_reply(value: VoiceSession, response_id: str) -> None:
    if value.reply_id != response_id:
        raise NotFound()
    if value.interrupted:
        raise Conflict()


@router.post("/voice/synthesize", response_model=ApiResponse[tts.Synthesis])
async def synthesize(request: Request, principal: Caller, body: SynthesisRequest) -> ApiResponse[tts.Synthesis]:
    runtime = _runtime(request)
    uid = principal.user_id
    current = await runtime.sessions.get(uid, body.session_id)
    prefs = await load_preferences(services(request).repo, uid)
    text, language = body.text, current.language
    validate: Callable[[VoiceSession], None] | None = None
    if body.response_id is not None:
        response_id = body.response_id

        def verify_reply(value: VoiceSession) -> None:
            _require_reply(value, response_id)

        validate = verify_reply
        validate(current)
        target = runtime.cache.get(uid, body.session_id, response_id)
        if not isinstance(target, Playback):
            raise ReplayUnavailable()
        chunks = [target.chunks.first, *target.chunks.more]
        if body.chunk_index >= len(chunks):
            raise NotFound()
        text, language = chunks[body.chunk_index], target.language
    if not text:
        raise InvalidRequest()
    if prefs.preferences.quiet_mode:
        return ok(request, tts.Synthesis(text=text, status="text_only"))
    if language == Language.PUNJABI and not body.allow_experimental:
        return ok(request, tts.Synthesis(text=text, status="text_only", error=ErrorCode.FEATURE_NOT_IMPLEMENTED))
    ctx = agent_api._context(request, principal)
    maximum = tts.synthesis_reservation(text)
    if maximum > ctx.budget.cost_limit_usd:
        raise BudgetExceeded()
    key = "tts_" + uuid4().hex
    attempt, _ = await runtime.sessions.begin(
        uid,
        body.session_id,
        key,
        digest("tts", text),
        lease_seconds=ctx.remaining_seconds(),
        upper_cost=maximum,
        minimum_cost=maximum,
        validate=validate,
    )
    assert attempt is not None
    result = None
    sent = False
    try:
        await runtime.limit(uid)
        sent = True
        result = await tts.synthesize(
            runtime.tts,
            text,
            language,
            prefs.preferences.assistant_voice,
            prefs.speaking_rate,
            _scope(uid, body.session_id),
            ctx,
            provider_timeout=runtime.settings.cloud_timeout_seconds,
            allow_experimental=body.allow_experimental,
        )
    finally:
        usage = result.usage if result else None
        current = await runtime.sessions.finish(
            uid,
            body.session_id,
            key,
            attempt,
            completed=True,
            actual_cost=usage.estimated_cost_usd if usage else (None if sent else 0),
            speech=usage,
            execution=ctx.snapshot(),
        )
    if current.ended or is_expired(current.expires_at) or (body.response_id is not None and current.interrupted):
        clear_scoped_speech(_scope(uid, body.session_id))
        result = result.model_copy(update={"status": "text_only", "audio": None})
    return ok(request, result)


@router.post("/voice/interrupt", response_model=ApiResponse[SessionView])
async def interrupt(request: Request, principal: Caller, body: InterruptRequest) -> ApiResponse[SessionView]:
    runtime = _runtime(request)

    def stop(value: VoiceSession) -> None:
        if value.reply_id is not None and (body.response_id is None or value.reply_id == body.response_id):
            value.interrupted = True

    return ok(request, runtime.sessions.view(await runtime.sessions.update(principal.user_id, body.session_id, stop)))


@router.post("/voice/end", response_model=ApiResponse[SessionView])
async def end(request: Request, principal: Caller, body: SessionRef) -> ApiResponse[SessionView]:
    runtime = _runtime(request)
    uid = principal.user_id

    def close(value: VoiceSession) -> None:
        value.ended = value.interrupted = True
        value.pending_id = value.reply_id = None
        value.pending_requires_job = False
        value.pending_job_binding = None
        value.pending_review_flags = []

    value = await runtime.sessions.update(uid, body.session_id, close, allow_closed=True)
    runtime.cache.clear(uid, body.session_id)
    clear_scoped_speech(_scope(uid, body.session_id))
    return ok(request, runtime.sessions.view(value))


@router.get("/voice/preferences", response_model=ApiResponse[VoicePreferences])
async def preferences(request: Request, principal: Caller) -> ApiResponse[VoicePreferences]:
    return ok(request, await load_preferences(services(request).repo, principal.user_id))


@router.patch("/voice/preferences", response_model=ApiResponse[VoicePreferences])
async def patch_preferences(
    request: Request, principal: Caller, body: VoicePreferencesPatch
) -> ApiResponse[VoicePreferences]:
    svc = services(request)
    async with svc.object_lock(principal.user_id):
        return ok(request, await update_preferences(svc.repo, principal.user_id, body))


@router.get("/voice/greeting", response_model=ApiResponse[VoiceGreeting])
async def greeting(
    request: Request,
    principal: Caller,
    event: GreetingEvent = GreetingEvent.APP_OPEN,
    client_platform: Literal["web", "android", "ios"] = "web",
    session_id: Annotated[str | None, Query(pattern=r"^[a-f0-9]{32}$")] = None,
) -> ApiResponse[VoiceGreeting]:
    uid = principal.user_id
    repo = services(request).repo
    runtime = _runtime(request)
    if session_id is not None:
        await runtime.sessions.get(uid, session_id)
    prefs = await load_preferences(repo, uid)
    overlay = GreetingPreferencesOverlay(repo, uid, prefs)
    result = await GreetingService(overlay).greet(
        principal, GreetingRequest(event=event, client_platform=client_platform)
    )
    if event != GreetingEvent.MANUAL_REPLAY and not prefs.spoken_greeting_opt_in and result.speak:
        result = result.model_copy(
            update={
                "speak": False,
                "speak_segments": [],
                "reason": "disabled",
                "listen": result.listen.model_copy(update={"enabled": False}),
            }
        )
    if result.speak:
        await record_greeting_shown(repo, uid)
    chunks = tts.speakable(result.text) if result.speak else tts.Speakable()
    response_id = None
    if session_id is not None and chunks.first:
        candidate = uuid4().hex

        def register(value: VoiceSession) -> None:
            if value.reply_id is None or (
                event == GreetingEvent.MANUAL_REPLAY
                and not any(entry.attempt is not None for entry in value.receipts.values())
            ):
                value.reply_id = candidate
                value.interrupted = False

        value = await runtime.sessions.update(uid, session_id, register)
        if value.reply_id == candidate:
            response_id = candidate
            runtime.cache.put(
                uid, session_id, candidate, Playback(chunks=chunks, language=result.localisation.language)
            )
    return ok(
        request,
        VoiceGreeting(
            **result.model_dump(),
            speakable=chunks,
            autoplay=result.speak and prefs.autoplay,
            response_id=response_id,
        ),
    )


def _confirmation_status(result: AgentMessageResponse) -> str:
    if result.status == ExecutionStatus.FAILED and any(
        item.error_code in RETRYABLE_APPROVAL_ERRORS for item in result.results
    ):
        return "retry"
    if result.status in {ExecutionStatus.SUCCESS, ExecutionStatus.PARTIAL_SUCCESS}:
        return "resolved"
    return "failed"


@router.post("/voice/confirm-action", response_model=ApiResponse[ConfirmationView])
async def confirm_action(
    request: Request,
    response: Response,
    principal: Caller,
    body: ConfirmRequest,
) -> ApiResponse[ConfirmationView] | JSONResponse:
    runtime = _runtime(request)
    uid = principal.user_id
    current = await runtime.sessions.get(uid, body.session_id)
    decision = voice_confirm.decision(body.transcript, body.confidence)
    known = current.decisions.get(body.confirmation_id)
    if current.pending_id != body.confirmation_id and known is None:
        raise NotFound()
    if decision is None:
        pending = await services(request).repo.get_confirmation(uid, body.confirmation_id)
        if pending is None or (pending.user_id, pending.session_id) != (uid, body.session_id):
            raise NotFound()
        if pending.resolved or known is not None:
            raise Conflict()
        if is_expired(pending.expires_at):
            raise ConfirmationExpired()
        locale = Locale(pending.reply_language, pending.reply_script)
        text = voice_confirm.confirmation_prompt(locale)
        return ok(
            request,
            ConfirmationView(
                status="ask_again",
                text=text,
                speakable=tts.speakable(text),
                confirmation_id=body.confirmation_id,
            ),
        )
    if decision and known is None and current.pending_requires_job:
        pending = await _pending(request, uid, current)
        if pending is None:
            raise NotFound()
        text, _, _ = voice_confirm.wage_review(pending, "", None)
        return ok(
            request,
            ConfirmationView(
                status="select_employer",
                text=text,
                speakable=tts.speakable(text),
                confirmation_id=body.confirmation_id,
            ),
        )

    def verify(value: VoiceSession) -> None:
        previous = value.decisions.get(body.confirmation_id)
        if previous is not None:
            if previous != decision:
                raise Conflict()
        elif value.pending_id != body.confirmation_id or (value.pending_requires_job and decision):
            raise Conflict()

    key = "confirm_" + digest(body.utterance_id)
    fingerprint = digest(body.confirmation_id, decision)
    ctx = agent_api._context(request, principal)
    if decision and known is None and current.pending_job_binding is not None:
        binding, primary_name, _ = await voice_confirm.primary_job_for_review(services(request).repo, uid, ctx)
        if binding != current.pending_job_binding:
            pending = await _pending(request, uid, current)
            if pending is None:
                raise NotFound()
            text, _, _ = voice_confirm.wage_review(pending, "", None, primary_name=primary_name, other_job_heard=True)
            return ok(
                request,
                ConfirmationView(
                    status="select_employer",
                    text=text,
                    speakable=tts.speakable(text),
                    confirmation_id=body.confirmation_id,
                ),
            )
    new_reply = uuid4().hex
    attempt, _ = await runtime.sessions.begin(
        uid,
        body.session_id,
        key,
        fingerprint,
        lease_seconds=ctx.remaining_seconds(),
        upper_cost=0,
        validate=verify,
        turn_id=new_reply if known is None else None,
        allow_final_approval=known is None,
    )
    delegated = None
    definitive = False
    result = None
    try:
        # Reuse the exact /agent/confirm transport, including its durable replay key and approval proof.
        request.state.turn_voice_approval = True
        delegated = await agent_api.confirm(
            request,
            response,
            principal,
            AgentConfirmRequest(
                session_id=body.session_id,
                confirmation_id=body.confirmation_id,
                approved=decision,
            ),
            "voice-" + digest(body.session_id, body.confirmation_id),
        )
        if isinstance(delegated, JSONResponse):
            definitive = delegated.status_code in {404, 409, 410}
            return delegated
        assert delegated.data is not None
        result = delegated.data
        status = _confirmation_status(result)
        definitive = status != "retry"
    finally:
        if attempt is not None:

            def update(value: VoiceSession) -> None:
                if definitive and result is not None:
                    value.decisions[body.confirmation_id] = decision
                    if decision and status == "resolved" and Intent.LANGUAGE_SELECTION in result.execution.intents:
                        value.language = result.language
                if result is not None and known is None:
                    value.usage.model_calls += result.execution.model_calls
                    value.usage.tool_calls += result.execution.tool_calls

            current = await runtime.sessions.finish(
                uid,
                body.session_id,
                key,
                attempt,
                completed=definitive,
                actual_cost=0,
                apply=update,
            )
    chunks = tts.speakable(result.message)
    interrupted = current.interrupted or current.ended
    reply = None
    if attempt is not None and known is None and not interrupted:
        reply = new_reply
        runtime.cache.put(uid, body.session_id, reply, Playback(chunks=chunks, language=result.language))
    return ok(
        request,
        ConfirmationView(
            status=status,
            text=result.message,
            speakable=chunks,
            confirmation_id=body.confirmation_id,
            assistant=result,
            response_id=reply,
            interrupted=interrupted,
        ),
        request_id=delegated.request_id,
    )
