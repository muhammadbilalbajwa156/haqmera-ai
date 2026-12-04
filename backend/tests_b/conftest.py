"""HTTP fixtures exercise the frozen protocols with an explicit, deterministic core."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest

from haqmera.api.settings import RuntimeSettings
from haqmera.core.interfaces import ExecutionContext, Principal
from haqmera.main import create_app
from haqmera.runtime.errors import Conflict
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.schemas.common import ExecutionStatus, Intent, Language, Script
from haqmera.schemas.envelope import (
    AgentConfirmRequest,
    AgentMessageRequest,
    AgentMessageResponse,
    AgentResult,
    ExecutionSummary,
    PendingConfirmation,
    ProposedStateChange,
    StateChangeKind,
)
from haqmera.security.dev_tokens import mint_token
from haqmera.storage.local import LocalDevRepository

SIGNING_KEY = "test-fixture-signing-value"


def bearer(user: str = "worker-a", *, developer: bool = False) -> dict[str, str]:
    return {"Authorization": f"Bearer {mint_token(user, SIGNING_KEY, developer=developer)}"}


class CoreStub:
    def __init__(self, repo: LocalDevRepository) -> None:
        self.repo = repo
        self.applier = DefaultStateChangeApplier(repo)
        self.confirm_calls = 0
        self.message_calls = 0

    def capabilities(self) -> list:
        return []

    async def handle_message(
        self, principal: Principal, request: AgentMessageRequest, ctx: ExecutionContext
    ) -> AgentMessageResponse:
        self.message_calls += 1
        ctx.charge_tool("get_session")
        if request.action == Intent.DAILY_WAGE_RECORD:
            pending = PendingConfirmation(
                confirmation_id=uuid4().hex,
                user_id=principal.user_id,
                session_id=request.session_id,
                request_id=ctx.request_id,
                change=ProposedStateChange(
                    change_id=uuid4().hex,
                    kind=StateChangeKind.WAGE_RECORD_CREATE,
                    payload=request.action_payload,
                    summary_for_user="Confirm your wage.",
                ),
                expires_at=datetime.now(UTC) + timedelta(minutes=1),
            )
            await self.repo.save_confirmation(pending)
            return self.reply(ctx, status=ExecutionStatus.NEEDS_CONFIRMATION, pending=pending)
        return self.reply(ctx)

    async def handle_confirm(
        self, principal: Principal, request: AgentConfirmRequest, ctx: ExecutionContext
    ) -> AgentMessageResponse:
        self.confirm_calls += 1
        pending = await self.repo.get_confirmation(principal.user_id, request.confirmation_id)
        assert pending is not None
        if not await self.repo.resolve_confirmation(principal.user_id, request.confirmation_id):
            raise Conflict()
        if request.approved:
            result = await self.applier.apply(principal, pending.change, request_id=ctx.request_id)
            return self.reply(ctx, status=result.status, results=[result])
        return self.reply(ctx)

    @staticmethod
    def reply(
        ctx: ExecutionContext,
        *,
        status: ExecutionStatus = ExecutionStatus.SUCCESS,
        pending: PendingConfirmation | None = None,
        results: list[AgentResult] | None = None,
    ) -> AgentMessageResponse:
        return AgentMessageResponse(
            status=status,
            message="Final answer",
            language=Language.ENGLISH,
            script=Script.NATIVE,
            pending_confirmation=pending,
            results=results or [],
            execution=ExecutionSummary(
                request_id=ctx.request_id,
                trace_id=ctx.trace_id,
                intents=[Intent.DAILY_WAGE_RECORD],
                agents=["PersonalAssistantAgent"],
                model_calls=0,
                tool_calls=0,
                duration_ms=0,
                status=status,
            ),
        )


@pytest.fixture
def repo() -> LocalDevRepository:
    return LocalDevRepository()


@pytest.fixture
def core(repo: LocalDevRepository) -> CoreStub:
    return CoreStub(repo)


@pytest.fixture
def settings() -> RuntimeSettings:
    return RuntimeSettings(
        _env_file=None,
        ai_provider="disabled",
        environment="test",
        dev_auth_secret=SIGNING_KEY,
        rate_limit_per_minute=200,
        otel_exporter="none",
        enable_dev_endpoints=True,
        cors_origins=["https://frontend.example"],
        max_body_bytes=1024,
    )


@pytest.fixture
async def client(settings: RuntimeSettings, repo: LocalDevRepository, core: CoreStub):
    app = create_app(settings, orchestrator=core, repo=repo)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as http:
            yield http


async def new_session(client: httpx.AsyncClient, owner: dict[str, str]) -> str:
    response = await client.post("/api/v1/sessions", headers=owner)
    assert response.status_code == 201, response.text
    return response.json()["data"]["session_id"]


async def allow_wages(client: httpx.AsyncClient, owner: dict[str, str]) -> None:
    response = await client.patch(
        "/api/v1/profile/consents", headers=owner, json={"consents": {"store_wage_records": True}}
    )
    assert response.status_code == 200, response.text


def assert_error(response: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    result = response.json()
    assert set(result) == {"ok", "data", "error", "request_id", "schema_version"}
    assert result["ok"] is False and result["data"] is None
    assert result["schema_version"] == "1.0"
    assert result["request_id"] == response.headers["X-Request-ID"]
    assert result["error"]["code"] == code
    return result
