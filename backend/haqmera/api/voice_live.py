"""Authenticated Gemini Live WebSocket and development-only reference assets."""

import asyncio
import logging
from contextlib import AsyncExitStack, suppress
from pathlib import Path
from time import monotonic
from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from haqmera.api.services import Services
from haqmera.assistant.preferences import get_preferences
from haqmera.config import AIProvider, Environment
from haqmera.core.interfaces import Principal
from haqmera.runtime.context import RequestExecutionContext
from haqmera.runtime.errors import AuthUnavailable, RateLimited, RuntimeFailure, Unauthenticated
from haqmera.runtime.rate_limit import DailyQuota
from haqmera.security.consent import Consent, allows
from haqmera.setup.flags import runtime_flag
from haqmera.voice.persona import voice_persona
from haqmera.voice.settings import VoiceSettings
from haqmera.voice.stt import SpeechToText, Transcript
from haqmera.voice_live.bridge import Bridge, Connections, Conversation, ProviderLost
from haqmera.voice_live.captions import as_wav
from haqmera.voice_live.config import INPUT_RATE, MODEL, OUTPUT_RATE, VoiceLiveSettings, reference_client_enabled
from haqmera.voice_live.protocol import SocketStop, Start, parse_start
from haqmera.voice_live.provider import connect_vertex
from haqmera.voice_live.tools import LiveTools

router = APIRouter()
_log = logging.getLogger(__name__)
_REFERENCE = Path(__file__).resolve().parents[3] / "frontend_reference" / "voice"
_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self' https://identitytoolkit.googleapis.com; "
    "media-src blob:; worker-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


@router.get("/voice/reference/", include_in_schema=False)
@router.get("/voice/reference/{asset}", include_in_schema=False)
async def reference(
    request: Request, asset: Literal["index.html", "app.js", "pcm-worklet.js", "style.css"] = "index.html"
) -> FileResponse:
    production = request.app.state.services.settings.environment == Environment.PRODUCTION
    if not reference_client_enabled(VoiceLiveSettings(), production=production) or not (_REFERENCE / asset).is_file():
        raise HTTPException(status_code=404)
    return FileResponse(
        _REFERENCE / asset,
        headers={"Content-Security-Policy": _CSP, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )


def _connections(socket: WebSocket) -> Connections:
    if not hasattr(socket.app.state, "voice_live_connections"):
        socket.app.state.voice_live_connections = Connections(VoiceLiveSettings())
    return socket.app.state.voice_live_connections


def _allowed_origin(socket: WebSocket, svc: Services, settings: VoiceLiveSettings) -> bool:
    origin = socket.headers.get("origin")
    if origin is None:
        return True  # Non-browser clients still authenticate with a Firebase token.
    if origin in settings.allowed_origins or origin in getattr(svc.settings, "cors_origins", []):
        return True
    try:
        parsed = urlsplit(origin)
        schemes = {"https"} if svc.settings.environment == Environment.PRODUCTION else {"https", "http"}
        return (
            parsed.scheme in schemes
            and parsed.netloc == socket.headers.get("host")
            and not (parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment)
        )
    except ValueError:
        return False


async def _verify(svc: Services, token: str) -> Principal:
    try:
        return await svc.firebase.verify(token)
    except Unauthenticated:
        raise SocketStop("UNAUTHENTICATED", 4401) from None
    except AuthUnavailable:
        raise SocketStop("AUTH_UNAVAILABLE", 1013) from None


def _live_daily(socket: WebSocket, svc: Services) -> DailyQuota:
    """Per-worker daily cap on Live sessions, shared through Firestore when available."""
    state = socket.app.state
    quota = getattr(state, "live_daily_quota", None)
    if quota is None:
        shared = svc.shared_limiter
        quota = state.live_daily_quota = DailyQuota(
            VoiceLiveSettings().sessions_per_day,
            client=shared.client if shared is not None else None,
            namespace="live-day",
        )
    return quota


async def _start(socket: WebSocket, svc: Services, seconds: float) -> tuple[Start, Principal]:
    try:
        async with asyncio.timeout(seconds):
            message = await socket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code", 1000))
            start = parse_start(message)
            principal = await _verify(svc, start.token)
            svc.limiter.check(principal.user_id)
            if svc.shared_limiter is not None:
                await svc.shared_limiter.check(principal.user_id, fail_closed=True)
            await _live_daily(socket, svc).check(principal.user_id)
            return start, principal
    except TimeoutError:
        raise SocketStop("UNAUTHENTICATED", 4401) from None


async def _serve(
    socket: WebSocket, svc: Services, state: Conversation, start: Start, settings: VoiceLiveSettings
) -> None:
    project = svc.settings.google_cloud_project
    assert project is not None
    usage = state.usage
    speech = SpeechToText(
        project, VoiceSettings(max_audio_seconds=settings.caption_max_seconds, max_audio_bytes=1024 * 1024)
    )

    async def recognize_caption(pcm: bytes) -> Transcript:
        ctx = RequestExecutionContext("live-caption", state.principal, svc.settings)
        return await speech.transcribe(as_wav(pcm), "audio/wav", state.language, ctx)

    async def reverify() -> None:
        try:
            async with asyncio.timeout(settings.auth_timeout_seconds):
                if await _verify(svc, start.token) != state.principal:
                    raise SocketStop("UNAUTHENTICATED", 4401)
                if check_active := getattr(svc.repo, "check_active", None):
                    await check_active(state.principal.user_id)
                if await svc.repo.get_session(state.principal.user_id, state.session_id) is None:
                    state.handle = None
                    raise SocketStop("SESSION_NOT_FOUND", 4404)
                if state.resumable:
                    profile = await svc.repo.get_profile(state.principal.user_id)
                    if (
                        not profile
                        or profile.user_id != state.principal.user_id
                        or not allows(profile, Consent.CONVERSATION_HISTORY)
                    ):
                        state.handle = None
                        raise SocketStop("LIVE_SESSION_CHANGED", 4409, fallback=True)
                prefs = await get_preferences(svc.repo, state.principal.user_id)
                if state.quiet != prefs.quiet_mode:
                    state.quiet = prefs.quiet_mode
                    await bridge.emit({"type": "quiet", "enabled": state.quiet})
        except TimeoutError:
            raise SocketStop("AUTH_UNAVAILABLE", 1013) from None

    for attempt in range(2):
        bridge = Bridge(socket, state, settings, recognize_caption)
        tools = LiveTools(
            svc,
            settings,
            state.principal,
            state.session_id,
            state.language,
            usage,
            bridge.emit,
            operation_scope=state.id,
        )
        try:
            async with AsyncExitStack() as stack:
                handle = state.handle
                setup_start = monotonic()
                async with asyncio.timeout(settings.connect_timeout_seconds):
                    session = await stack.enter_async_context(
                        connect_vertex(
                            project, state.language, resumable=state.resumable, handle=handle, persona=state.persona
                        )
                    )
                if usage.setup_ms is None:
                    usage.setup_ms = round((monotonic() - setup_start) * 1000, 1)
                await bridge.emit(
                    {
                        "type": "ready",
                        "session_id": state.session_id,
                        "resume_id": state.id if state.resumable else None,
                        "resumed": handle is not None,
                        "language": state.language.value,
                        "input_rate": INPUT_RATE,
                        "output_rate": OUTPUT_RATE,
                        "quiet": state.quiet,
                        "voice": voice_persona(state.language, state.persona).model_dump(mode="json"),
                    }
                )
                await bridge.run(session, tools, reverify)
                raise ProviderLost()
        except (SocketStop, WebSocketDisconnect):
            raise
        except Exception:
            if attempt or not state.handle or usage.reconnects:
                raise SocketStop("LIVE_UNAVAILABLE", 1013, fallback=True) from None
            await reverify()
            usage.reconnects += 1
            # Force the browser to clear queued audio before the next provider connection.
            await bridge.emit({"type": "reconnecting"})


@router.websocket("/voice/live", name="voice_live")
async def voice_live(socket: WebSocket) -> None:
    svc: Services = socket.app.state.services
    connections = _connections(socket)
    settings = connections.settings
    state = None
    if not _allowed_origin(socket, svc, settings):
        await socket.close(code=4403)
        return
    if connections.handshakes >= settings.max_connections:
        await socket.close(code=4429)
        return
    disconnected = False
    stop: SocketStop | None = None
    try:
        connections.handshakes += 1
        try:
            await socket.accept()
            start, principal = await _start(socket, svc, settings.auth_timeout_seconds)
        finally:
            connections.handshakes -= 1
        if (
            not runtime_flag("live_voice", settings.enabled)
            # Live always connects to Vertex with the service identity; text turns may use another provider.
            or svc.settings.ai_provider == AIProvider.DISABLED
            or not svc.settings.google_cloud_project
        ):
            raise SocketStop("LIVE_UNAVAILABLE", 1013, fallback=True)
        async with asyncio.timeout(settings.auth_timeout_seconds):
            repo = svc.repo
            if check_active := getattr(repo, "check_active", None):
                await check_active(principal.user_id)
            if await repo.get_session(principal.user_id, start.session_id) is None:
                raise SocketStop("SESSION_NOT_FOUND", 4404)
            profile = await repo.get_profile(principal.user_id)
            if profile is not None and profile.user_id != principal.user_id:
                raise SocketStop("SESSION_NOT_FOUND", 4404)
            prefs = await get_preferences(repo, principal.user_id)
            state = connections.attach(
                principal,
                start.session_id,
                start.language
                or (profile.preferred_language if profile and profile.language_confirmed else prefs.language),
                prefs.quiet_mode,
                (start.resume or start.resume_id is not None) and allows(profile, Consent.CONVERSATION_HISTORY),
                start.resume_id,
                prefs.assistant_voice,
            )
        with svc.tracer.start_as_current_span(
            "voice.live",
            record_exception=False,
            set_status_on_exception=False,
            attributes={"voice.model": MODEL},
        ) as span:
            try:
                async with asyncio.timeout(max(0, state.usage.started + settings.max_seconds - monotonic())):
                    await _serve(socket, svc, state, start, settings)
            finally:
                span.set_attributes(
                    {f"voice.{key}": value for key, value in state.usage.snapshot().items() if value is not None}
                )
    except WebSocketDisconnect:
        disconnected = True
        return
    except TimeoutError:
        stop = (
            SocketStop("LIVE_MAX_DURATION", 4408, fallback=True)
            if state
            else SocketStop("LIVE_UNAVAILABLE", 1013, fallback=True)
        )
    except RateLimited:
        stop = SocketStop("RATE_LIMITED", 4429)
    except SocketStop as exc:
        stop = exc
    except RuntimeFailure:
        stop = SocketStop("LIVE_UNAVAILABLE", 1013, fallback=True)
    finally:
        if state is not None:
            connections.release(state, disconnected=disconnected)
            _log.info(
                "voice_live_connection_end",
                extra={
                    "voice_model": MODEL,
                    "voice_outcome": stop.code if stop else "LIVE_DISCONNECTED",
                    **state.usage.snapshot(),
                },
            )
    assert stop is not None
    with suppress(WebSocketDisconnect, OSError):
        if stop.close_code != 1000:
            await socket.send_json({"type": "error", "code": stop.code, "fallback": stop.fallback})
        else:
            await socket.send_json({"type": "ended"})
        await socket.close(code=stop.close_code)
