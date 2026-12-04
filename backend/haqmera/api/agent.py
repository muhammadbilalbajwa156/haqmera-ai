"""Agent transport, confirmation replay and sanitized execution status."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from haqmera.api.errors import API_ERROR_RESPONSES, failure_body, failure_code, send_failure
from haqmera.api.routes import Caller, IdempotencyKey, ok, services, validate_resource_id
from haqmera.core.interfaces import Principal
from haqmera.core.localization import Locale, tr
from haqmera.memory.sessions import write_turn
from haqmera.models.errors import RETRYABLE_MODEL_TURN_ERRORS
from haqmera.observability.executions import ExecutionRecord
from haqmera.observability.tracing import SAFE_AGENT_NAMES, SAFE_TOOLS, activity_span
from haqmera.runtime.approval import RECOVERABLE, RETRYABLE_APPROVAL_ERRORS, approved_confirmation
from haqmera.runtime.context import RequestExecutionContext, within_deadline
from haqmera.runtime.errors import ConfirmationExpired, Conflict, DeadlineExceeded, NotFound, RuntimeFailure
from haqmera.runtime.idempotency import confirmation_fingerprint, replay_or_claim, validate_key
from haqmera.schemas.common import (
    DEFAULT_LANGUAGE,
    DEFAULT_SCRIPT,
    ApiResponse,
    ErrorCode,
    ExecutionStatus,
    Language,
    Script,
)
from haqmera.schemas.envelope import AgentConfirmRequest, AgentMessageRequest, AgentMessageResponse, ExecutionSummary
from haqmera.schemas.registry import AgentRegistration
from haqmera.storage.records import is_expired, key_digest

_log = logging.getLogger(__name__)
router = APIRouter(responses=API_ERROR_RESPONSES)


class AgentTurnResponse(AgentMessageResponse):
    retryable: bool = False


def _context(request: Request, principal: Principal) -> RequestExecutionContext:
    ctx = RequestExecutionContext(
        request.state.request_id,
        principal,
        services(request).settings,
        trace_id=request.state.trace_id,
    )
    remaining = request.state.deadline - asyncio.get_running_loop().time()
    ctx.set_time_limit(remaining)
    return ctx


async def _execute(
    request: Request,
    ctx: RequestExecutionContext,
    call: Callable[[], Awaitable[AgentMessageResponse]],
    *,
    session_id: str,
    client_language: Language | None = None,
    client_script: Script | None = None,
) -> AgentMessageResponse | ApiResponse[None]:
    svc = services(request)
    answer: AgentMessageResponse | None = None
    failure: ApiResponse[None] | None = None
    try:
        with activity_span("agent.workflow"):
            answer = await within_deadline(ctx, call)
        if answer.pending_confirmation is not None:
            pending = answer.pending_confirmation
            if (pending.user_id, pending.session_id) != (ctx.principal.user_id, session_id):
                raise RuntimeError("Agent returned a confirmation outside the current scope.")
    except Exception as exc:
        answer = None
        code = failure_code(exc) or ErrorCode.INTERNAL_ERROR
        if code == ErrorCode.INTERNAL_ERROR:
            _log.warning("request_failed", extra={"error_type": f"{type(exc).__module__}.{type(exc).__name__}"})
        message = exc.message if isinstance(exc, RuntimeFailure) else None
        retry_model = code in RETRYABLE_MODEL_TURN_ERRORS and (
            code != ErrorCode.TIMEOUT or ctx.snapshot()["model_calls"] > 0
        )
        if retry_model:
            language = client_language or DEFAULT_LANGUAGE
            script = client_script or DEFAULT_SCRIPT
            try:
                async with asyncio.timeout(min(0.2, ctx.remaining_seconds())):
                    profile = await svc.repo.get_profile(ctx.principal.user_id)
                    if profile and profile.language_confirmed:
                        language = profile.preferred_language
                        script = profile.preferred_script
            except (RuntimeFailure, TimeoutError):
                pass
            message = tr(Locale(language, script), "model_retry")
        failure = failure_body(ctx.request_id, code, message, retryable=True if retry_model else None)
    finally:
        ctx.finish_model_span()

    intents = list(dict.fromkeys(answer.execution.intents)) if answer is not None else []
    agent_names = answer.execution.agents if answer is not None else []
    agent_names = list(dict.fromkeys(name for name in agent_names if name in SAFE_AGENT_NAMES))
    errors = {failure.error.code} if failure is not None and failure.error is not None else set()
    tool_statuses: dict[str, str] = {}
    if answer is not None:
        with activity_span("routing.result") as span:
            span.set_attribute("intents", [intent.value for intent in intents])
        for result in answer.results:
            if result.error_code:
                errors.add(result.error_code)
            if result.agent in SAFE_AGENT_NAMES:
                with activity_span(
                    "agent.result", agent=result.agent, intent=result.intent.value, status=result.status.value
                ):
                    pass
            for receipt in result.receipts:
                if receipt.tool in SAFE_TOOLS:
                    tool_statuses[receipt.tool] = receipt.status
    record = ExecutionRecord(
        request_id=ctx.request_id,
        trace_id=ctx.trace_id,
        intents=intents,
        agents=agent_names,
        duration_ms=ctx.duration_ms,
        tool_statuses=tool_statuses,
        errors=sorted(errors),
        status=answer.status if answer is not None else ExecutionStatus.FAILED,
        **ctx.snapshot(),
    )
    svc.observatory.record(record)
    try:
        # Telemetry is best effort and must not change a successful user operation.
        async with asyncio.timeout(min(0.75, max(ctx.remaining_seconds(), 0.1))):
            await svc.repo.record_execution(ctx.principal.user_id, record.model_dump(mode="json"))
    except (RuntimeFailure, TimeoutError):
        _log.warning("execution_storage_unavailable")
    _log.info("execution_finished", extra={"execution": record})
    if answer is None:
        assert failure is not None
        return failure
    answer.execution = ExecutionSummary.model_validate(record.model_dump(include=set(ExecutionSummary.model_fields)))
    return answer


async def _message(
    request: Request,
    principal: Principal,
    body: AgentMessageRequest,
    ctx: RequestExecutionContext,
) -> AgentTurnResponse | ApiResponse[None]:
    svc = services(request)

    async def delegate() -> AgentMessageResponse:
        if await svc.repo.get_session(principal.user_id, body.session_id) is None:
            raise NotFound()
        return await svc.orchestrator.handle_message(principal, body, ctx)

    result = await _execute(
        request,
        ctx,
        delegate,
        session_id=body.session_id,
        client_language=body.client_language,
        client_script=body.client_script,
    )
    if isinstance(result, AgentMessageResponse):
        retryable = result.status in {ExecutionStatus.FAILED, ExecutionStatus.NEEDS_CLARIFICATION} and any(
            item.error_code in RETRYABLE_MODEL_TURN_ERRORS for item in result.results
        )
        if retryable:
            return AgentTurnResponse(**result.model_dump(), retryable=True)
        try:
            async with asyncio.timeout(min(0.75, ctx.remaining_seconds())):
                pending = result.pending_confirmation
                await write_turn(
                    svc.repo,
                    principal.user_id,
                    body.session_id,
                    user_text=body.text,
                    answer=result.message,
                    intents=result.execution.intents,
                    pending_id=pending.confirmation_id if pending else None,
                    max_messages=svc.settings.history_max_messages,
                )
        except (RuntimeFailure, TimeoutError):
            _log.warning("session_history_unavailable")
        return AgentTurnResponse(**result.model_dump())
    return result


@router.get("/agent/capabilities", response_model=ApiResponse[list[AgentRegistration]])
async def capabilities(request: Request, _principal: Caller) -> ApiResponse[list[AgentRegistration]]:
    return ok(request, services(request).orchestrator.capabilities())


@router.post("/agent/message", response_model=ApiResponse[AgentTurnResponse])
async def message(request: Request, principal: Caller, body: AgentMessageRequest) -> ApiResponse | JSONResponse:
    validate_resource_id(body.session_id)
    result = await _message(request, principal, body, _context(request, principal))
    return ok(request, result) if isinstance(result, AgentMessageResponse) else send_failure(result)


@router.post(
    "/agent/confirm",
    response_model=ApiResponse[AgentMessageResponse],
    responses={status: {"model": ApiResponse[None]} for status in (404, 409, 410)},
)
async def confirm(
    request: Request,
    response: Response,
    principal: Caller,
    body: AgentConfirmRequest,
    idempotency_key: IdempotencyKey,
) -> ApiResponse | JSONResponse:
    validate_resource_id(body.session_id)
    validate_resource_id(body.confirmation_id)
    key = validate_key(idempotency_key)
    svc = services(request)
    fingerprint = confirmation_fingerprint(body)
    cached = await replay_or_claim(svc.replay, principal.user_id, key, fingerprint)
    if cached is not None:
        if cached["ok"]:
            response.headers["X-Request-ID"] = cached["request_id"]
            return ApiResponse[AgentMessageResponse].model_validate(cached)
        replayed = send_failure(ApiResponse[None].model_validate(cached))
        replayed.headers["X-Request-ID"] = cached["request_id"]
        return replayed
    ctx = _context(request, principal)

    async def delegate() -> AgentMessageResponse:
        approval_session = await svc.repo.get_session(principal.user_id, body.session_id)
        if approval_session is None:
            raise NotFound()
        # Turn-based voice sessions approve only through /voice/confirm-action, which rejects ended, expired and
        # superseded proposals and runs the employer review check.
        if "phase6_voice" in approval_session and not getattr(request.state, "turn_voice_approval", False):
            raise NotFound()
        pending = await svc.repo.get_confirmation(principal.user_id, body.confirmation_id)
        if pending is None or pending.session_id != body.session_id or pending.user_id != principal.user_id:
            raise NotFound()
        if pending.resolved:
            can_resume = getattr(svc.repo, "can_resume_approval", None)
            if (
                not body.approved
                or pending.change.kind not in RECOVERABLE
                or can_resume is None
                or not await can_resume(principal.user_id, body.confirmation_id, key_digest(key))
            ):
                raise Conflict()
        if not pending.resolved and is_expired(pending.expires_at):
            raise ConfirmationExpired()
        if not body.approved:
            return await svc.orchestrator.handle_confirm(principal, body, ctx)
        with approved_confirmation(pending, ctx.request_id, replay_key=key_digest(key)):
            return await svc.orchestrator.handle_confirm(principal, body, ctx)

    result = await _execute(request, ctx, delegate, session_id=body.session_id)
    if isinstance(result, AgentMessageResponse):
        replay_errors = {ErrorCode.CONFLICT, ErrorCode.CONFIRMATION_EXPIRED, ErrorCode.NOT_FOUND}
        error = next((item for item in result.results if item.error_code in replay_errors), None)
        if error is not None and result.status == ExecutionStatus.FAILED:
            assert error.error_code is not None
            envelope = failure_body(ctx.request_id, error.error_code, error.user_message)
        else:
            envelope = ok(request, result)
    else:
        envelope = result
    if isinstance(result, AgentMessageResponse):
        retryable = result.status == ExecutionStatus.FAILED and any(
            item.error_code in RETRYABLE_APPROVAL_ERRORS for item in result.results
        )
    else:
        retryable = result.error is not None and result.error.code in RETRYABLE_APPROVAL_ERRORS
    if body.approved and retryable:
        await svc.replay.release_replay(principal.user_id, key_digest(key), fingerprint)
    else:
        await svc.replay.finish_replay(
            principal.user_id, key_digest(key), fingerprint, envelope.model_dump(mode="json")
        )
    return envelope if envelope.ok else send_failure(envelope)


def _event(stage: str, data: dict) -> str:
    return f"event: {stage}\ndata: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n"


@router.post(
    "/agent/message/stream",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {"schema": {"type": "string"}}}}},
)
async def message_stream(request: Request, principal: Caller, body: AgentMessageRequest) -> StreamingResponse:
    validate_resource_id(body.session_id)
    ctx = _context(request, principal)
    ctx.check_deadline()
    if (
        await within_deadline(ctx, lambda: services(request).repo.get_session(principal.user_id, body.session_id))
        is None
    ):
        raise NotFound()
    identity = {"request_id": ctx.request_id}

    async def events() -> AsyncIterator[str]:
        yield _event("received", identity)
        try:
            result = await _message(request, principal, body, ctx)
        except DeadlineExceeded:
            result = failure_body(ctx.request_id, ErrorCode.TIMEOUT)
        if isinstance(result, AgentMessageResponse):
            if result.execution.intents:
                yield _event("routed", {**identity, "intents": result.execution.intents})
            if result.execution.agents:
                yield _event("agent_started", {**identity, "agents": result.execution.agents})
                yield _event("agent_finished", {**identity, "status": result.status})
            result = ok(request, result)
        yield _event("completed", result.model_dump(mode="json"))

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
