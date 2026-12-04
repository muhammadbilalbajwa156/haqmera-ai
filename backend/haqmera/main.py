"""HaqMera FastAPI entry point."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

from haqmera.api.agent import router as agent_router
from haqmera.api.alerts import router as alerts_router
from haqmera.api.assistant import router as assistant_router
from haqmera.api.diary import router as diary_router
from haqmera.api.errors import handle_failure, handle_http, handle_validation
from haqmera.api.evidence import router as evidence_router
from haqmera.api.internal import router as internal_router
from haqmera.api.ledger_api import router as ledger_router
from haqmera.api.middleware import ConfiguredCORS, RequestBoundary
from haqmera.api.places import router as places_router
from haqmera.api.push import router as push_router
from haqmera.api.push import scheduler_router as push_scheduler_router
from haqmera.api.reminders import router as reminders_router
from haqmera.api.reports_api import router as reports_router
from haqmera.api.routes import ok, services
from haqmera.api.routes import router as worker_router
from haqmera.api.services import Services
from haqmera.api.voice import router as voice_router
from haqmera.api.voice_live import router as voice_live_router
from haqmera.automation.case_reminders import register_case_reminder_copy
from haqmera.config import Settings
from haqmera.core.interfaces import Orchestrator, Repository
from haqmera.observability.logging import configure_logging
from haqmera.runtime.errors import RuntimeFailure
from haqmera.schemas.common import ApiResponse, StrictModel
from haqmera.setup.routes import router as installation_router
from haqmera.setup.service import Installation
from haqmera.setup.web import RuntimeFlagsMiddleware
from haqmera.setup.web import router as console_router


class EvidenceUploadBoundary(RequestBoundary):
    async def _dispatch(self, scope, receive, send, reject, deadline) -> None:
        if scope["method"] in {"POST", "PATCH", "PUT", "DELETE"} and scope["path"].startswith("/api/v1/setup/"):
            code = Headers(scope=scope).get("X-HaqMera-Setup-Code", "")
            await scope["app"].state.installation.authorize_setup(code)
        if scope["method"] == "POST" and scope["path"] == "/api/v1/evidence/upload":
            # Both upload paths use the same body limit and fail-closed authentication.
            scope = {**scope, "path": "/api/v1/evidence", "raw_path": b"/api/v1/evidence"}
        await super()._dispatch(scope, receive, send, reject, deadline)


def _mount_rights_routers(app: FastAPI) -> None:
    """Phase 4/5 routers. Imported explicitly so a missing module fails startup instead of silently dropping routes."""
    from haqmera.api import cases, complaints, contracts, legal_library, rights, rights_ask

    for module in (rights, contracts, complaints, cases, rights_ask, legal_library):
        app.include_router(module.router, prefix="/api/v1")


class HealthStatus(StrictModel):
    status: str = "ok"


class ReadinessStatus(StrictModel):
    status: str = "ready"
    storage: str
    model_provider: str
    model_configured: bool


def create_app(
    settings: Settings | None = None,
    *,
    orchestrator: Orchestrator | None = None,
    repo: Repository | None = None,
) -> FastAPI:
    runtime = Services(settings, orchestrator, repo)
    installation = Installation(runtime)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        # Fail fast: invalid production config (e.g. local-dev storage or dev auth) must stop the process at
        # startup instead of booting and failing on the first request.
        _ = runtime.settings
        _ = runtime.repo
        try:
            await installation.start()
            yield
        finally:
            await runtime.close()

    app = FastAPI(
        title="HaqMera AI API",
        version="1.0",
        lifespan=lifespan,
        redirect_slashes=False,
        telemetry={"tracing": False, "metrics": False, "logs": False},
    )
    app.state.services = runtime
    app.state.installation = installation
    app.add_exception_handler(RuntimeFailure, handle_failure)
    app.add_exception_handler(RequestValidationError, handle_validation)
    app.add_exception_handler(HTTPException, handle_http)
    app.add_middleware(RuntimeFlagsMiddleware, installation=installation)
    app.add_middleware(EvidenceUploadBoundary, services=runtime)
    app.add_middleware(ConfiguredCORS, services=runtime)

    app.include_router(installation_router, prefix="/api/v1")
    app.include_router(console_router)
    app.include_router(worker_router, prefix="/api/v1")
    app.include_router(agent_router, prefix="/api/v1")
    app.include_router(assistant_router, prefix="/api/v1")
    app.include_router(voice_router, prefix="/api/v1")
    app.include_router(voice_live_router, prefix="/api/v1")
    app.include_router(places_router, prefix="/api/v1")
    app.include_router(push_router, prefix="/api/v1")
    for router in (diary_router, ledger_router, alerts_router, reminders_router, reports_router, evidence_router):
        app.include_router(router, prefix="/api/v1")
    _mount_rights_routers(app)
    register_case_reminder_copy()
    app.include_router(internal_router)
    app.include_router(push_scheduler_router)

    @app.get("/health", response_model=ApiResponse[HealthStatus])
    async def health(request: Request) -> ApiResponse[HealthStatus]:
        return ok(request, HealthStatus())

    @app.get("/ready", response_model=ApiResponse[ReadinessStatus])
    async def ready(request: Request) -> ApiResponse[ReadinessStatus]:
        svc = services(request)
        current = svc.settings
        return ok(
            request,
            ReadinessStatus(
                storage=svc.repo.backend_name,
                model_provider=current.ai_provider.value,
                model_configured=current.ai_provider.value != "disabled",
            ),
        )

    return app


app = create_app()
