import asyncio
import os
from collections import deque
from contextlib import asynccontextmanager
from datetime import date, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from firebase_admin import auth
from google.genai import types
from starlette.websockets import WebSocketDisconnect

from haqmera.api import voice_live
from haqmera.config import AIProvider, Settings
from haqmera.core.orchestrator import build_core
from haqmera.main import create_app
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.schemas.common import pakistan_today
from haqmera.schemas.domain import WorkerProfile
from haqmera.security.consent import Consent
from haqmera.storage.local import LocalDevRepository
from haqmera.voice_live.bridge import Connections
from haqmera.voice_live.config import VoiceLiveSettings

PATH = "/api/v1/voice/live"
ALICE = "alice-token"
BOB = "bob-token"
EXPIRED = "test-expired"
SESSION = "voice-session"
OTHER = "other-session"
PCM = b"\x01\x07" * 640


class FakeLive:
    def __init__(self):
        self.incoming = asyncio.Queue()
        self.sent = asyncio.Queue()
        self.replies = asyncio.Queue()

    async def receive(self):
        while True:
            message = await self.incoming.get()
            if isinstance(message, Exception):
                raise message
            yield message
            if message.server_content and message.server_content.turn_complete:
                return

    async def send_realtime_input(self, **message):
        self.sent.put_nowait(message)

    async def send_tool_response(self, *, function_responses):
        self.replies.put_nowait(function_responses)


class Provider:
    def __init__(self):
        self.calls = []
        self.sessions = deque()
        self.error = None

    @asynccontextmanager
    async def connect(self, project, language, *, resumable, handle, persona):
        self.calls.append((project, language, resumable, handle))
        if self.error is not None:
            raise self.error
        yield self.sessions.popleft()


def start(ws, *, token=ALICE, session=SESSION, **extra):
    ws.send_json({"type": "start", "token": token, "session_id": session, **extra})


def push(client, fake, **message):
    client.portal.call(fake.incoming.put_nowait, types.LiveServerMessage(**message))


def queued(client, queue):
    async def get():
        return await asyncio.wait_for(queue.get(), 2)

    return client.portal.call(get)


def send_function(client, fake, name, args=None, call_id="call-1"):
    push(client, fake, tool_call={"function_calls": [{"id": call_id, "name": name, "args": args or {}}]})


def closed(ws, code, close_code, *, fallback=False):
    assert ws.receive_json() == {"type": "error", "code": code, "fallback": fallback}
    with pytest.raises(WebSocketDisconnect) as failure:
        ws.receive_json()
    assert failure.value.code == close_code


def finish(ws):
    ws.send_json({"type": "end"})
    assert ws.receive_json() == {"type": "ended"}


@pytest.fixture
def rig(monkeypatch, request):
    monkeypatch.delenv("FIREBASE_AUTH_EMULATOR_HOST", raising=False)
    settings = Settings(
        _env_file=None,
        environment="test",
        ai_provider="vertex",
        google_cloud_project="demo-haqmera",
        auth_mode="firebase",
        rate_limit_per_minute=100,
        otel_exporter="none",
    )
    if getattr(request, "param", None) == "firestore":
        if not os.getenv("FIRESTORE_EMULATOR_HOST"):
            pytest.skip("Firestore emulator is not configured")
        from google.cloud.firestore import AsyncClient

        from haqmera.storage.firestore import FirestoreRepository

        repo = FirestoreRepository(AsyncClient(project=f"demo-voice-{uuid4().hex[:12]}"))
    else:
        repo = LocalDevRepository()
    core = build_core(settings, repo, None, DefaultStateChangeApplier(repo))
    app = create_app(settings, repo=repo, orchestrator=core)
    app.include_router(voice_live.router, prefix="/api/v1")
    state = Connections(
        VoiceLiveSettings(
            enabled=True, auth_timeout_seconds=3 if repo.backend_name == "firestore" else 0.3, idle_seconds=4
        )
    )
    app.state.voice_live_connections = state
    provider = Provider()
    monkeypatch.setattr(voice_live, "connect_vertex", provider.connect)
    verified = []

    def verify(token, *, app, check_revoked):
        assert check_revoked
        verified.append(token)
        if token == EXPIRED:
            raise auth.ExpiredIdTokenError("Synthetic expired token.", cause=None)
        if token in {ALICE, BOB}:
            return {"uid": token.removesuffix("-token")}
        raise auth.InvalidIdTokenError("Synthetic invalid token.")

    monkeypatch.setattr(auth, "verify_id_token", verify)
    with TestClient(app) as client:

        async def seed():
            await repo.save_session("alice", SESSION, {})
            await repo.save_session("bob", OTHER, {})
            await repo.save_session("bob", SESSION, {})  # collision in owner-scoped session IDs
            for uid in ["alice", "bob"]:
                await repo.upsert_profile(
                    WorkerProfile(
                        user_id=uid,
                        consents={Consent.WAGE_RECORDS: True, Consent.CONVERSATION_HISTORY: True},
                    ),
                    expected_version=0,
                )

        client.portal.call(seed)
        yield SimpleNamespace(
            client=client,
            fake=provider,
            state=state,
            repo=repo,
            verified=verified,
            app=app,
            add=lambda: client.portal.call(FakeLive),
        )


@pytest.mark.parametrize("token", ["", "forged", "test-expired", "jwt with spaces", "X" * 8193])
def test_invalid_firebase_id_token(rig, token):
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, token=token)
        closed(ws, "UNAUTHENTICATED", 4401)
    assert not rig.fake.calls


def test_missing_auth_before_deadline(rig):
    with rig.client.websocket_connect(PATH) as ws:
        closed(ws, "UNAUTHENTICATED", 4401)
    assert not rig.verified


@pytest.mark.parametrize(
    "payload", [{"type": "audio_end"}, {"user_id": "bob"}, {"resume": "false"}, {"language": "sd"}]
)
def test_invalid_handshake_cannot_open_provider(rig, payload):
    with rig.client.websocket_connect(PATH) as ws:
        ws.send_json({"type": "start", "token": "alice-token", "session_id": SESSION, **payload})
        closed(ws, "UNAUTHENTICATED", 4401)
    assert not rig.fake.calls


def test_cross_user_session_returns_not_found(rig):
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, session=OTHER)
        closed(ws, "SESSION_NOT_FOUND", 4404)
    assert not rig.fake.calls


def test_origin_allowlist_and_same_origin(rig):
    with (
        pytest.raises(WebSocketDisconnect) as failure,
        rig.client.websocket_connect(PATH, headers={"origin": "https://unapproved.example"}),
    ):
        pytest.fail("Unapproved origin accepted")
    assert failure.value.code == 4403
    rig.fake.sessions.append(rig.add())
    with rig.client.websocket_connect(PATH, headers={"origin": "http://testserver"}) as ws:
        start(ws)
        assert ws.receive_json()["language"] == "ur"
        finish(ws)


def test_disabled_live_indicates_rest_fallback(rig):
    rig.state.settings.enabled = False
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        closed(ws, "LIVE_UNAVAILABLE", 1013, fallback=True)
    assert not rig.fake.calls


def test_provider_startup_error_indicates_fallback(rig):
    rig.fake.error = RuntimeError("sensitive provider failure")
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        closed(ws, "LIVE_UNAVAILABLE", 1013, fallback=True)
    assert len(rig.fake.calls) == 1


@pytest.mark.parametrize("payload", [b"", b"a", b"a" * 3201])
def test_validates_binary_frame_lengths(rig, payload):
    rig.fake.sessions.append(rig.add())
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        assert ws.receive_json()["type"] == "ready"
        ws.send_bytes(payload)
        closed(ws, "INVALID_AUDIO", 4400)


@pytest.mark.parametrize("payload", [{"type": "confirm", "approved": True}, {"type": "audio_end", "token": "alice"}])
def test_control_protocol_excludes_model_or_client_writes(rig, payload):
    rig.fake.sessions.append(rig.add())
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(payload)
        closed(ws, "INVALID_FRAME", 4400)


def test_bidirectional_pcm_transcript_usage_and_end(rig):
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        ready = ws.receive_json()
        assert (ready["input_rate"], ready["output_rate"], ready["language"]) == (16000, 24000, "en")
        ws.send_bytes(PCM)
        upstream = queued(rig.client, fake.sent)["audio"]
        assert upstream.mime_type == "audio/pcm;rate=16000" and upstream.data == PCM
        ws.send_json({"type": "audio_end"})
        assert queued(rig.client, fake.sent) == {"audio_stream_end": True}
        push(rig.client, fake, voice_activity={"voice_activity_type": "ACTIVITY_END"})
        assert ws.receive_json() == {"type": "speech", "active": False}
        push(rig.client, fake, server_content={"input_transcription": {"text": "Recorded English", "finished": True}})
        assert ws.receive_json() == {"type": "transcript", "source": "input", "text": "Recorded English", "final": True}
        push(rig.client, fake, server_content={"interim_input_transcription": {"text": "Hello"}})
        assert ws.receive_json() == {"type": "transcript_interim", "text": "Hello"}
        push(
            rig.client,
            fake,
            server_content={
                "model_turn": {"parts": [{"inline_data": {"mime_type": "audio/pcm;rate=24000", "data": PCM}}]},
                "output_transcription": {"text": "Reply", "finished": True},
            },
        )
        assert ws.receive_json()["source"] == "output"
        assert ws.receive_bytes() == PCM
        push(
            rig.client,
            fake,
            usage_metadata={
                "prompt_token_count": 100,
                "prompt_tokens_details": [
                    {"modality": "TEXT", "token_count": 90},
                    {"modality": "AUDIO", "token_count": 10},
                ],
                "response_token_count": 80,
                "response_tokens_details": [
                    {"modality": "AUDIO", "token_count": 70},
                    {"modality": "TEXT", "token_count": 10},
                ],
                "thoughts_token_count": 20,
            },
        )
        push(rig.client, fake, server_content={"turn_complete": True})
        usage = ws.receive_json()["usage"]
        assert usage["input_audio_seconds"] == 0.04
        assert usage["output_audio_seconds"] == pytest.approx(0.02666666)
        assert (usage["input_tokens"], usage["output_tokens"], usage["thinking_tokens"]) == (100, 80, 20)
        assert usage["estimated_live_usd"] == pytest.approx(0.0010725)
        assert usage["first_audio_ms"] >= 0
        ws.send_json({"type": "end"})
        assert ws.receive_json() == {"type": "ended"}
        with pytest.raises(WebSocketDisconnect) as done:
            ws.receive_json()
        assert done.value.code == 1000


@pytest.mark.parametrize("trigger", ["client", "barge_in"])
def test_interruption_discards_audio_until_turn_boundary(rig, trigger):
    fake = rig.add()
    rig.fake.sessions.append(fake)
    audio = {"model_turn": {"parts": [{"inline_data": {"mime_type": "audio/pcm;rate=24000", "data": PCM}}]}}
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        ws.receive_json()
        push(rig.client, fake, server_content=audio)
        assert ws.receive_bytes() == PCM
        if trigger == "client":
            ws.send_json({"type": "interrupt"})
        else:
            push(rig.client, fake, server_content={"interrupted": True, **audio})
        assert ws.receive_json() == {"type": "interrupted", "reason": trigger}
        push(rig.client, fake, server_content=audio)
        push(rig.client, fake, server_content={"turn_complete": True})
        assert ws.receive_json()["type"] == "turn_complete"
        push(rig.client, fake, server_content=audio)
        assert ws.receive_bytes() == PCM
        finish(ws)


@pytest.mark.parametrize("limit", ["idle", "duration", "cost", "turns", "input", "output", "tools"])
def test_live_limits_close_and_advertise_fallback(rig, limit):
    settings = rig.state.settings
    if limit == "idle":
        settings.idle_seconds = 0.15
    elif limit == "duration":
        settings.max_seconds = 0.25
    elif limit == "cost":
        settings.max_estimated_usd = 0.00001
    elif limit == "turns":
        settings.max_turns = 1
    elif limit == "input":
        settings.max_input_seconds = 0.01  # sub-frame cap for fast testing
    elif limit == "output":
        settings.max_output_seconds = 0.01
    elif limit == "tools":
        settings.max_tools = 1
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        assert ws.receive_json()["type"] == "ready"
        code = "LIVE_BUDGET_EXCEEDED"
        if limit == "idle":
            ws.send_bytes(b"\x00\x00" * 640)
            code = "LIVE_IDLE_TIMEOUT"
        elif limit == "duration":
            code = "LIVE_MAX_DURATION"
        elif limit == "cost":
            push(rig.client, fake, usage_metadata={"total_token_count": 100})
        elif limit == "turns":
            push(rig.client, fake, server_content={"turn_complete": True})
            assert ws.receive_json()["type"] == "turn_complete"
        elif limit == "input":
            ws.send_bytes(PCM)
        elif limit == "output":
            push(
                rig.client,
                fake,
                server_content={
                    "model_turn": {"parts": [{"inline_data": {"mime_type": "audio/pcm;rate=24000", "data": PCM}}]},
                },
            )
        elif limit == "tools":
            send_function(rig.client, fake, "unknown")
            queued(rig.client, fake.replies)
            send_function(rig.client, fake, "unknown", call_id="second")
        closed(ws, code, 4408, fallback=True)


def test_consent_gates_checkpoints_and_recovers_after_provider_goaway(rig):
    fake, resumed = rig.add(), rig.add()
    rig.fake.sessions.extend((fake, resumed))
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, resume=True)
        assert ws.receive_json()["resume_id"]
        push(rig.client, fake, session_resumption_update={"resumable": True, "new_handle": "opaque-server-handle"})
        push(rig.client, fake, go_away={"time_left": "30s"})
        assert ws.receive_json() == {"type": "reconnecting"}
        assert ws.receive_json()["resumed"] is True
        assert rig.fake.calls[-1][-1] == "opaque-server-handle"
        rig.client.portal.call(resumed.incoming.put_nowait, RuntimeError("second failure"))
        closed(ws, "LIVE_UNAVAILABLE", 1013, fallback=True)


def test_live_uses_vertex_while_text_turns_use_the_gemini_api(rig):
    rig.app.state.services.settings.ai_provider = AIProvider.GEMINI_API
    rig.fake.sessions.append(rig.add())
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        assert ws.receive_json()["type"] == "ready"
        finish(ws)
    assert len(rig.fake.calls) == 1


def test_disabled_ai_keeps_live_unavailable(rig):
    rig.app.state.services.settings.ai_provider = AIProvider.DISABLED
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        closed(ws, "LIVE_UNAVAILABLE", 1013, fallback=True)
    assert not rig.fake.calls


def test_client_interrupt_persists_through_tool_boundary(rig):
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        ws.receive_json()
        ws.send_bytes(PCM)
        queued(rig.client, fake.sent)
        ws.send_json({"type": "interrupt"})
        assert ws.receive_json() == {"type": "interrupted", "reason": "client"}
        send_function(rig.client, fake, "get_briefing")
        queued(rig.client, fake.replies)
        push(rig.client, fake, server_content={"turn_complete": True})
        assert ws.receive_json()["awaiting_response"] is True
        push(
            rig.client,
            fake,
            server_content={
                "model_turn": {"parts": [{"inline_data": {"mime_type": "audio/pcm;rate=24000", "data": PCM}}]},
                "output_transcription": {"text": "Suppressed narration"},
                "turn_complete": True,
            },
        )
        event = ws.receive_json()
        assert event["type"] == "turn_complete" and "awaiting_response" not in event
        assert event["usage"]["output_audio_seconds"] > 0
        finish(ws)


def seed_live_job(rig):
    from haqmera.assistant.employment import save_employment
    from haqmera.core.interfaces import Principal
    from haqmera.schemas.assistant import EmploymentDetails

    async def seed():
        profile = await rig.repo.get_profile("alice")
        profile.consents[Consent.EMPLOYMENT_DETAILS] = True
        await rig.repo.upsert_profile(profile, expected_version=profile.version)
        return await save_employment(rig.repo, Principal("alice", "firebase"), EmploymentDetails(occupation="Painter"))

    return rig.client.portal.call(seed)


def test_resumed_provider_can_replay_the_same_confirmation_readback(rig):
    seed_live_job(rig)
    fake, resumed = rig.add(), rig.add()
    rig.fake.sessions.extend((fake, resumed))
    args = {"amount_pkr": "800", "work_date": pakistan_today().isoformat()}
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, resume=True)
        ws.receive_json()
        send_function(rig.client, fake, "prepare_wage_record", args)
        confirmation = ws.receive_json()
        first_reply = queued(rig.client, fake.replies)
        push(rig.client, fake, session_resumption_update={"resumable": True, "new_handle": "checkpoint"})
        push(rig.client, fake, go_away={})
        assert ws.receive_json() == {"type": "reconnecting"}
        assert ws.receive_json()["resumed"] is True
        send_function(rig.client, resumed, "prepare_wage_record", args)
        assert ws.receive_json() == confirmation
        assert queued(rig.client, resumed.replies) == first_reply
        finish(ws)
    assert len(rig.client.portal.call(rig.repo.list_pending_confirmations, "alice")) == 1


def test_provider_replay_reuses_completed_read_only_tool_after_reconnect(rig, monkeypatch):
    from haqmera.voice_live.tools import LiveTools

    calls = []

    async def call(_self, name, args, key):
        calls.append((name, args, key))
        return {"status": "no_verified_answer"}

    monkeypatch.setattr(LiveTools, "call", call)
    original, resumed = rig.add(), rig.add()
    rig.fake.sessions.extend([original, resumed])
    args = {"question": "wage period"}
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, resume=True)
        assert ws.receive_json()["type"] == "ready"
        send_function(rig.client, original, "ask_rights", args)
        first = queued(rig.client, original.replies).response
        push(
            rig.client,
            original,
            session_resumption_update={"new_handle": "checkpoint", "resumable": True},
            go_away={},
        )
        assert ws.receive_json()["type"] == "reconnecting"
        assert ws.receive_json()["resumed"]
        send_function(rig.client, resumed, "ask_rights", args)
        assert queued(rig.client, resumed.replies).response == first
        finish(ws)
    assert calls == [("ask_rights", args, "call-1")]
    assert not rig.client.portal.call(rig.repo.list_wage_entries, "alice")


def test_provider_reconnect_rechecks_history_consent(rig):
    fake = rig.add()
    rig.fake.sessions.append(fake)

    async def withdraw():
        from haqmera.runtime.writes import set_consents

        await set_consents(rig.repo, "alice", {Consent.CONVERSATION_HISTORY: False})

    with rig.client.websocket_connect(PATH) as ws:
        start(ws, resume=True)
        assert ws.receive_json()["resume_id"]
        push(rig.client, fake, session_resumption_update={"resumable": True, "new_handle": "checkpoint"})
        rig.client.portal.call(withdraw)
        push(rig.client, fake, go_away={})
        closed(ws, "LIVE_SESSION_CHANGED", 4409, fallback=True)
    assert len(rig.fake.calls) == 1


def test_quiet_mode_can_change_during_a_connection(rig):
    from haqmera.assistant.preferences import patch_preferences
    from haqmera.schemas.assistant import PreferencesPatch

    fake = rig.add()
    rig.fake.sessions.append(fake)
    rig.state.settings.recheck_seconds = 0.05
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        assert ws.receive_json()["quiet"] is False
        rig.client.portal.call(patch_preferences, rig.repo, "alice", PreferencesPatch(quiet_mode=True))
        assert ws.receive_json() == {"type": "quiet", "enabled": True}
        push(
            rig.client,
            fake,
            server_content={
                "model_turn": {"parts": [{"inline_data": {"mime_type": "audio/pcm;rate=24000", "data": PCM}}]},
                "turn_complete": True,
            },
        )
        assert ws.receive_json()["type"] == "turn_complete"
        finish(ws)


def test_rights_model_reservation_is_limited_by_remaining_live_budget(rig, monkeypatch):
    fake = rig.add()
    rig.fake.sessions.append(fake)
    rig.state.settings.max_estimated_usd = 0.001
    core = rig.app.state.services.orchestrator

    async def rights(_principal, _body, ctx):
        ctx.reserve_model_call(0.0005)
        pytest.fail("A call costing more than the remaining session budget was permitted")

    monkeypatch.setattr(core, "handle_rights_question", rights)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        ws.receive_json()
        push(rig.client, fake, usage_metadata={"prompt_token_count": 200})
        send_function(rig.client, fake, "ask_rights", {"question": "When should wages be paid?"})
        assert queued(rig.client, fake.replies).response["code"] == "BUDGET_EXCEEDED"
        finish(ws)


def test_checkpoint_is_owner_scoped_on_browser_reconnect(rig, monkeypatch):
    fake, resumed = rig.add(), rig.add()
    rig.fake.sessions.extend((fake, resumed))
    detached = asyncio.Event()
    original_release = rig.state.release

    def release(state, *, disconnected):
        original_release(state, disconnected=disconnected)
        if state.detach_until is not None:
            detached.set()

    monkeypatch.setattr(rig.state, "release", release)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, resume=True)
        resume_id = ws.receive_json()["resume_id"]
        push(rig.client, fake, session_resumption_update={"resumable": True, "new_handle": "server-checkpoint"})
        push(rig.client, fake, server_content={"turn_complete": True})
        assert ws.receive_json()["type"] == "turn_complete"
        ws.close(code=1006)

        async def await_detach():
            await asyncio.wait_for(detached.wait(), 2)

        rig.client.portal.call(await_detach)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, token=BOB, resume_id=resume_id)
        closed(ws, "LIVE_RESUME_UNAVAILABLE", 4409, fallback=True)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, resume_id=resume_id)
        assert ws.receive_json()["resumed"] is True
        finish(ws)


def test_no_checkpoint_without_explicit_opt_in(rig):
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        assert ws.receive_json()["resume_id"] is None
        push(rig.client, fake, session_resumption_update={"resumable": True, "new_handle": "unsolicited"})
        push(rig.client, fake, go_away={})
        closed(ws, "LIVE_UNAVAILABLE", 1013, fallback=True)
    assert rig.fake.calls[0][2:] == (False, None)


def test_active_connection_is_exclusive_per_worker(rig):
    rig.fake.sessions.append(rig.add())
    with rig.client.websocket_connect(PATH) as active:
        start(active)
        assert active.receive_json()["type"] == "ready"
        with rig.client.websocket_connect(PATH) as other:
            start(other)
            closed(other, "LIVE_BUSY", 4429, fallback=True)
        finish(active)


@pytest.mark.parametrize("rig", ["local", "firestore"], indirect=True)
def test_tool_wage_approval_is_bound_to_exact_owner_session_and_proposal(rig):
    seed_live_job(rig)
    fake = rig.add()
    rig.fake.sessions.append(fake)
    day = pakistan_today().isoformat()
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        ws.receive_json()
        send_function(rig.client, fake, "prepare_wage_record", {"amount_pkr": "800", "work_date": day}, "wage-1")
        first = ws.receive_json()
        response = queued(rig.client, fake.replies)
        assert response.id == "wage-1" and response.response["status"] == "needs_confirmation"
        assert first["confirmation_id"] not in str(response)
        send_function(rig.client, fake, "prepare_wage_record", {"amount_pkr": "900", "work_date": day}, "wage-2")
        second = ws.receive_json()
        queued(rig.client, fake.replies)
        assert first["confirmation_id"] != second["confirmation_id"]
        assert not rig.client.portal.call(rig.repo.list_wage_entries, "alice")
        finish(ws)

    def approve(event, token=ALICE, key="test-approval"):
        return rig.client.post(
            "/api/v1/agent/confirm",
            headers={"Authorization": f"Bearer {token}", "Idempotency-Key": key},
            json={"session_id": event["session_id"], "confirmation_id": event["confirmation_id"], "approved": True},
        )

    assert approve(second, "bob-token").status_code == 404
    assert approve({**second, "session_id": OTHER}, key="wrong-session").status_code == 404
    assert approve(second).json()["data"]["status"] == "success"
    assert approve(second).json()["data"]["status"] == "success"
    assert approve(second, key="different-key").status_code == 409
    from haqmera.storage.diary import DiaryRepository

    entries = rig.client.portal.call(DiaryRepository(rig.repo).list_records, "alice")
    assert [(item.work_date, item.amount_pkr) for item in entries] == [(date.fromisoformat(day), 900)]
    assert not rig.client.portal.call(rig.repo.list_wage_entries, "bob")
    assert rig.client.portal.call(rig.repo.get_confirmation, "alice", first["confirmation_id"]).resolved is False


@pytest.mark.parametrize(
    ("name", "args", "code"),
    [
        ("approve_wage", {"approved": True}, "TOOL_NOT_ALLOWED"),
        ("get_briefing", {"user_id": "bob"}, "VALIDATION_ERROR"),
        ("get_case_status", {"case_id": "../other-case"}, "VALIDATION_ERROR"),
        ("get_wage_summary", {"start": "2026-99-02"}, "VALIDATION_ERROR"),
        ("get_wage_summary", {"start": "2025-01-01", "end": "2024-01-01"}, "VALIDATION_ERROR"),
        ("prepare_wage_record", {"amount_pkr": 800, "work_date": "2025-01-01"}, "VALIDATION_ERROR"),
        ("prepare_wage_record", {"amount_pkr": "800", "work_date": "2025-01-01", "approved": True}, "VALIDATION_ERROR"),
        ("ask_rights", {"question": "x" * 601}, "VALIDATION_ERROR"),
        ("start_complaint_review", {"submit": True}, "VALIDATION_ERROR"),
    ],
)
def test_function_args_are_strict_and_fail_closed(rig, name, args, code):
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        assert ws.receive_json()["type"] == "ready"
        send_function(rig.client, fake, name, args)
        assert queued(rig.client, fake.replies).response == {"status": "error", "code": code}
        finish(ws)
    assert not rig.client.portal.call(rig.repo.list_pending_confirmations, "alice")


def test_cancelled_tool_does_not_complete_or_reply(rig, monkeypatch):
    from haqmera.voice_live.tools import LiveTools

    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def slow(self, name, args, call_id):
        started.set()
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    monkeypatch.setattr(LiveTools, "call", slow)
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        ws.receive_json()
        send_function(rig.client, fake, "get_briefing")
        rig.client.portal.call(started.wait)
        push(rig.client, fake, tool_call_cancellation={"ids": ["call-1"]})
        rig.client.portal.call(cancelled.wait)
        assert fake.replies.empty()
        finish(ws)


def test_tool_replay_returns_cached_response_for_same_function_call(rig):
    seed_live_job(rig)
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        ws.receive_json()
        args = {"amount_pkr": "800", "work_date": pakistan_today().isoformat()}
        send_function(rig.client, fake, "prepare_wage_record", args)
        assert ws.receive_json()["type"] == "confirmation"
        first = queued(rig.client, fake.replies)
        send_function(rig.client, fake, "prepare_wage_record", args)
        assert queued(rig.client, fake.replies) == first
        ws.send_json({"type": "end"})
        assert ws.receive_json() == {"type": "ended"}
    assert len(rig.client.portal.call(rig.repo.list_pending_confirmations, "alice")) == 1


@pytest.mark.parametrize(("phrase", "days"), [("today", 0), ("yesterday", 1)])
def test_wage_preparation_resolves_relative_dates_in_pakistan(rig, phrase, days):
    seed_live_job(rig)
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        ws.receive_json()
        send_function(rig.client, fake, "prepare_wage_record", {"amount_pkr": "800", "work_date": phrase})
        assert ws.receive_json()["type"] == "confirmation"
        expected = (pakistan_today() - timedelta(days=days)).isoformat()
        assert queued(rig.client, fake.replies).response["work_date"] == expected
        finish(ws)
    assert not rig.client.portal.call(rig.repo.list_wage_entries, "alice")


def test_wage_payment_and_work_dates_are_independent_at_karachi_midnight(rig, monkeypatch):
    from haqmera.voice import wage_slots

    today = date(2026, 12, 2)
    monkeypatch.setattr(wage_slots, "pakistan_today", lambda: today)
    seed_live_job(rig)
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        ws.receive_json()
        send_function(
            rig.client,
            fake,
            "prepare_wage_record",
            {"amount_pkr": "800.25", "work_date": "yesterday", "payment_date": "today"},
        )
        preview = ws.receive_json()
        expected = {"amount_pkr": "800.25", "work_date": "2026-12-01", "payment_date": "2026-12-02"}
        assert preview["financial_readback"] == [expected]
        response = queued(rig.client, fake.replies).response
        assert {field: response[field] for field in expected} == expected
        finish(ws)


def test_case_tool_filters_cross_user_and_private_fields(rig):
    from haqmera.schemas.rights import Case

    async def seed():
        for uid, case_id in [("alice", "own-case-123"), ("bob", "other-case-123")]:
            case = Case(
                case_id=case_id,
                user_id=uid,
                complaint_id="fixture-123",
                complaint_version=1,
                category="unpaid_wages",
                official_reference="private-reference",
                resolution="private-resolution",
            )
            await rig.repo.put_doc(uid, "cases", case_id, case.model_dump(mode="json"))

    rig.client.portal.call(seed)
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        ws.receive_json()
        send_function(rig.client, fake, "get_case_status", {"case_id": "other-case-123"})
        assert queued(rig.client, fake.replies).response["code"] == "NOT_FOUND"
        send_function(rig.client, fake, "get_case_status", {"case_id": "own-case-123"}, "mine")
        reply = queued(rig.client, fake.replies).response
        # Backend-authored speech is built from the same scoped fields (O01 grounded speech).
        assert reply.pop("say") == "کیس 1 حق میرا میں کھلا ہے۔ بیرونی پیش رفت درخواست جمع ہونے کا ریکارڈ موجود نہیں۔"
        assert reply == {
            "status": "success",
            "cases": [
                {"internal_status": "open", "external_status": "not_submitted", "external_status_source": "none"}
            ],
            "complaints": [],
            "more_available": False,
        }
        finish(ws)


def test_briefing_uses_only_confirmed_scoped_facts_without_side_effects(rig):
    from haqmera.runtime.writes import store_wage
    from haqmera.schemas.domain import WageEntryDraft

    async def seed():
        for uid, amount in [("alice", 1850), ("bob", 5321)]:
            await store_wage(
                rig.repo,
                uid,
                WageEntryDraft(work_date=pakistan_today(), amount_received_pkr=amount),
                key="fixture-wage",
                request_id="fixture",
            )

    rig.client.portal.call(seed)
    before = rig.client.portal.call(rig.repo.export_user, "alice")
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        ws.receive_json()
        send_function(rig.client, fake, "get_briefing")
        reply = queued(rig.client, fake.replies).response
        assert reply["status"] == "success" and float(reply["facts"]["today_total_pkr"]) == 1850
        send_function(rig.client, fake, "get_wage_summary", call_id="summary")
        summary = queued(rig.client, fake.replies).response
        assert summary["status"] == "success" and float(summary["summary"]["received_pkr"]) == 1850
        finish(ws)
    assert rig.client.portal.call(rig.repo.export_user, "alice") == before


def test_quiet_mode_suppresses_binary_playback_but_preserves_transcript_and_usage(rig):
    from haqmera.assistant.preferences import patch_preferences
    from haqmera.schemas.assistant import PreferencesPatch

    rig.client.portal.call(patch_preferences, rig.repo, "alice", PreferencesPatch(quiet_mode=True))
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws)
        assert ws.receive_json()["quiet"] is True
        push(
            rig.client,
            fake,
            server_content={
                "model_turn": {"parts": [{"inline_data": {"mime_type": "audio/pcm;rate=24000", "data": PCM}}]},
                "output_transcription": {"text": "Text stays available."},
                "turn_complete": True,
            },
        )
        assert ws.receive_json()["text"] == "Text stays available."
        assert ws.receive_json()["usage"]["output_audio_seconds"] > 0
        finish(ws)


def test_voice_reference_assets_have_a_fixed_route_and_content_security_policy(rig):
    page = rig.client.get("/api/v1/voice/reference/")
    assert page.status_code == 200 and "pcm-worklet.js" not in page.text and "app.js" in page.text
    assert page.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert rig.client.get("/api/v1/voice/reference/app.js").status_code == 200
    assert rig.client.get("/api/v1/voice/reference/other.js").status_code in (404, 422)
    rig.app.state.services.settings.environment = "production"
    assert rig.client.get("/api/v1/voice/reference/").status_code == 404


def test_owned_job_is_required_for_job_specific_wage_proposal(rig):
    from haqmera.assistant.employment import create_employment
    from haqmera.core.interfaces import Principal
    from haqmera.schemas.assistant import EmploymentDetails
    from haqmera.storage.diary import DiaryRepository

    async def seed():
        jobs = []
        for uid, occupation in [("alice", "Painter"), ("alice", "Welder"), ("bob", "Plumber")]:
            profile = await rig.repo.get_profile(uid)
            profile.consents[Consent.EMPLOYMENT_DETAILS] = True
            await rig.repo.upsert_profile(profile, expected_version=profile.version)
            jobs.append(
                await create_employment(
                    rig.repo,
                    Principal(uid, "firebase"),
                    EmploymentDetails(occupation=occupation, employer_name=f"Fixture {occupation}"),
                )
            )
        return jobs

    painter, _, plumber = rig.client.portal.call(seed)
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        ws.receive_json()
        args = {"amount_pkr": "800.25", "work_date": pakistan_today().isoformat()}
        send_function(rig.client, fake, "prepare_wage_record", args)
        assert ws.receive_json()["type"] == "guidance"
        assert queued(rig.client, fake.replies).response["missing_information"] == ["job"]
        send_function(rig.client, fake, "prepare_wage_record", {**args, "job": plumber.employment_id}, "other")
        assert ws.receive_json()["type"] == "guidance"
        assert queued(rig.client, fake.replies).response["missing_information"] == ["job"]
        send_function(rig.client, fake, "prepare_wage_record", {**args, "job": "Painter"}, "own")
        preview = ws.receive_json()
        assert preview["type"] == "confirmation" and "Fixture Painter" in preview["summary"]
        reply = queued(rig.client, fake.replies).response
        assert reply["status"] == "needs_confirmation" and "Fixture Painter" not in str(reply)
        pending = rig.client.portal.call(rig.repo.get_confirmation, "alice", preview["confirmation_id"])
        assert pending.change.payload["records"][0]["employment_id"] == painter.employment_id
        assert not rig.client.portal.call(DiaryRepository(rig.repo).list_records, "alice")
        finish(ws)


def test_rights_tool_emits_only_verified_citations_and_keeps_one_principal(rig, monkeypatch):
    from haqmera.schemas.common import ExecutionStatus, Intent, Language, Script
    from haqmera.schemas.envelope import AgentMessageResponse, AgentResult, ExecutionSummary

    async def rights(principal, request, ctx):
        assert principal.user_id == ctx.principal.user_id == "alice"
        assert request.session_id == SESSION and request.text == "Which sources can I review?"
        citation = {"source_id": "fixture", "title": "Fixture source", "jurisdiction": "federal"}
        return AgentMessageResponse(
            status=ExecutionStatus.SUCCESS,
            message="Synthetic fixture",
            language=Language.ENGLISH,
            script=Script.NATIVE,
            execution=ExecutionSummary(
                request_id=ctx.request_id,
                trace_id=None,
                intents=[Intent.LABOUR_RIGHTS],
                agents=[],
                model_calls=0,
                tool_calls=0,
                duration_ms=0,
                status=ExecutionStatus.SUCCESS,
            ),
            results=[
                AgentResult(
                    status=ExecutionStatus.SUCCESS,
                    agent="RightsResolutionAgent",
                    intent=Intent.LABOUR_RIGHTS,
                    user_message="Synthetic fixture",
                    data={
                        "answer": {
                            "language": "en",
                            "disclaimer": "Fixture disclaimer",
                            "model_calls": 0,
                            "claims": [
                                {
                                    "kind": "verified_provision",
                                    "text": "Fixture verified statement",
                                    "citations": [
                                        {
                                            **citation,
                                            "official_url": "https://verified.example/rule",
                                            "verification_status": "verified",
                                        },
                                        {
                                            **citation,
                                            "official_url": "https://unverified.example",
                                            "verification_status": "unverified",
                                        },
                                    ],
                                },
                                {"kind": "general_guidance", "text": "Fixture general guidance"},
                            ],
                        }
                    },
                )
            ],
        )

    monkeypatch.setattr(rig.app.state.services.orchestrator, "handle_rights_question", rights)
    rig.state.settings.max_rights_calls = 1
    fake = rig.add()
    rig.fake.sessions.append(fake)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        ws.receive_json()
        args = {"question": "Which sources can I review?"}
        send_function(rig.client, fake, "ask_rights", args)
        event = ws.receive_json()
        reply = queued(rig.client, fake.replies).response
        assert reply.pop("say") == "Fixture verified statement Open the verified source for more detail."
        assert event == {"type": "rights", **reply}
        assert reply["verified_statements"] == [
            {
                "text": "Fixture verified statement",
                "sources": [{"title": "Fixture source", "section": None, "url": "https://verified.example/rule"}],
            }
        ]
        send_function(rig.client, fake, "ask_rights", args, "second")
        assert queued(rig.client, fake.replies).response["code"] == "BUDGET_EXCEEDED"
        finish(ws)
