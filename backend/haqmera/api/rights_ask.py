"""Authenticated text and voice-transcript entry point for the rights workflow."""

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import Field

from haqmera.api.agent import _context, _execute
from haqmera.api.errors import API_ERROR_RESPONSES, send_failure
from haqmera.api.routes import Caller, ok, services, validate_resource_id
from haqmera.runtime.errors import NotFound, NotImplementedFeature
from haqmera.schemas.common import ApiResponse, InputSource, Language, Script, StrictModel
from haqmera.schemas.envelope import AgentMessageRequest, AgentMessageResponse

router = APIRouter(responses={**API_ERROR_RESPONSES, 404: {"model": ApiResponse[None]}})


class RightsQuestion(StrictModel):
    session_id: str
    text: str = Field(min_length=1, max_length=4000)
    source: Literal[InputSource.TEXT, InputSource.VOICE_TRANSCRIPT] = InputSource.TEXT
    client_language: Language | None = None
    client_script: Script | None = None


@router.post("/rights/ask", response_model=ApiResponse[AgentMessageResponse])
async def ask_rights(request: Request, principal: Caller, body: RightsQuestion) -> ApiResponse | JSONResponse:
    validate_resource_id(body.session_id)
    svc = services(request)
    ctx = _context(request, principal)

    if check_account := getattr(svc.repo, "check_active", None):

        async def check_active() -> None:
            await check_account(principal.user_id)

        ctx.before_model_dispatch = check_active

    async def delegate() -> AgentMessageResponse:
        if await svc.repo.get_session(principal.user_id, body.session_id) is None:
            raise NotFound()
        handler = getattr(svc.orchestrator, "handle_rights_question", None)
        if handler is None:
            raise NotImplementedFeature()
        return await handler(principal, AgentMessageRequest.model_validate(body.model_dump()), ctx)

    result = await _execute(
        request,
        ctx,
        delegate,
        session_id=body.session_id,
        client_language=body.client_language,
        client_script=body.client_script,
    )
    return ok(request, result) if isinstance(result, AgentMessageResponse) else send_failure(result)
