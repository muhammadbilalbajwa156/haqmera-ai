"""Request IDs, body limits and server-side deadlines at the ASGI boundary."""

import asyncio
import logging
from typing import Protocol
from uuid import uuid4

from opentelemetry.trace import Span
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from haqmera.api.errors import failure_body, failure_code, send_failure
from haqmera.api.services import Services
from haqmera.observability.tracing import activity_span, tracer_context
from haqmera.runtime.errors import RuntimeFailure
from haqmera.schemas.common import ErrorCode

_log = logging.getLogger(__name__)


class Reject(Protocol):
    async def __call__(self, code: ErrorCode, *, status: int | None = None, message: str | None = None) -> None: ...


class RequestBoundary:
    def __init__(self, app: ASGIApp, services: Services) -> None:
        self.app = app
        self.services = services

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex
        state = scope.setdefault("state", {})
        state["request_id"] = request_id
        started = False
        request_span: Span | None = None

        async def with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                if request_span is not None:
                    request_span.set_attribute("http.response.status_code", message["status"])
                headers = MutableHeaders(scope=message)
                headers.setdefault("X-Request-ID", request_id)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                if scope["path"].startswith("/api/"):
                    headers.setdefault("Cache-Control", "no-store")
                    headers.setdefault("Referrer-Policy", "no-referrer")
                    # API responses are data, never documents to render or frame.
                    headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
            await send(message)

        async def reject(code: ErrorCode, *, status: int | None = None, message: str | None = None) -> None:
            response = send_failure(failure_body(request_id, code, message), status=status)
            await response(scope, receive, with_headers)

        try:
            if scope["path"] == "/health" and scope["method"] == "GET":
                await self.app(scope, receive, with_headers)
                return
            settings = self.services.settings
            token = tracer_context.set(self.services.tracer)
            try:
                with activity_span("request", request_id=request_id) as request_span:
                    context = request_span.get_span_context()
                    state["trace_id"] = f"{context.trace_id:032x}" if context.is_valid else None
                    deadline = asyncio.get_running_loop().time() + settings.request_timeout_seconds
                    state["deadline"] = deadline
                    if scope["path"] == "/api/v1/agent/message/stream":
                        await self._dispatch(scope, receive, with_headers, reject, deadline)
                    else:
                        async with asyncio.timeout_at(deadline):
                            await self._dispatch(scope, receive, with_headers, reject, deadline)
            finally:
                tracer_context.reset(token)
        except TimeoutError:
            if not started:
                await reject(ErrorCode.TIMEOUT)
        except Exception as exc:
            code = failure_code(exc) or ErrorCode.INTERNAL_ERROR
            _log.warning("request_failed", extra={"error_type": f"{type(exc).__module__}.{type(exc).__name__}"})
            if not started:
                if isinstance(exc, RuntimeFailure):
                    await reject(code, status=exc.http_status, message=exc.message)
                else:
                    await reject(code)

    async def _dispatch(self, scope: Scope, receive: Receive, send: Send, reject: Reject, deadline: float) -> None:
        if scope["method"] not in {"POST", "PATCH", "PUT", "DELETE"}:
            await self.app(scope, receive, send)
            return
        limit = getattr(self.services.settings, "max_body_bytes", 65536)
        if scope["method"] == "POST" and scope["path"] == "/api/v1/evidence":
            from haqmera.api.evidence import EVIDENCE_MAX_BYTES

            limit = EVIDENCE_MAX_BYTES + 65536  # Multipart framing and bounded form fields.
        elif scope["method"] == "POST" and scope["path"] == "/api/v1/diary/sync":
            limit = max(limit, 1024 * 1024)
        headers = Headers(scope=scope)
        media_type = headers.get("content-type", "").partition(";")[0].strip().lower()
        if (
            scope["method"] == "POST"
            and scope["path"] in {"/api/v1/voice/transcribe", "/api/v1/voice/message", "/api/v1/onboarding/voice"}
            and media_type == "multipart/form-data"
        ):
            from haqmera.voice.settings import MAX_MULTIPART_BYTES

            limit = MAX_MULTIPART_BYTES
        length = headers.get("content-length")
        if length is not None and (not length.isascii() or not length.isdecimal() or len(length) > 10):
            await reject(ErrorCode.VALIDATION_ERROR)
            return
        if length is not None and int(length) > limit:
            await reject(ErrorCode.VALIDATION_ERROR, status=413, message="The request body is too large.")
            return
        body = bytearray()
        async with asyncio.timeout_at(deadline):
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                if len(body) + len(chunk) > limit:
                    await reject(ErrorCode.VALIDATION_ERROR, status=413, message="The request body is too large.")
                    return
                body.extend(chunk)
                if not message.get("more_body", False):
                    break
        sent = False

        async def buffered() -> Message:
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, buffered, send)


class ConfiguredCORS:
    """Apply CORS after resolving the configured origin allowlist."""

    def __init__(self, app: ASGIApp, services: Services) -> None:
        self.app = app
        self.services = services
        self.cors: ASGIApp | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or "origin" not in Headers(scope=scope):
            await self.app(scope, receive, send)
            return
        if self.cors is None:
            try:
                origins = getattr(self.services.settings, "cors_origins", [])
            except ValueError:
                await self.app(scope, receive, send)
                return
            self.cors = CORSMiddleware(
                self.app,
                allow_origins=origins,
                allow_methods=["GET", "POST", "PATCH", "DELETE"],  # DELETE: /account, /employment/{id}
                allow_headers=[
                    "Authorization",
                    "Content-Type",
                    "Idempotency-Key",
                    "If-Match",
                    "X-HaqMera-District",
                    "X-HaqMera-Location",
                    "X-HaqMera-Location-Consent",
                ],
                expose_headers=["X-Request-ID", "ETag", "X-Next-Cursor", "Retry-After"],
            )
        await self.cors(scope, receive, send)
