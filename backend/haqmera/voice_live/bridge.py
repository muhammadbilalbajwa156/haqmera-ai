import asyncio
from array import array
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from hashlib import sha256
from json import dumps
from sys import byteorder
from time import monotonic
from uuid import uuid4

from fastapi import WebSocket, WebSocketDisconnect
from google.genai import types

from haqmera.core.interfaces import Principal
from haqmera.runtime.errors import RuntimeFailure
from haqmera.schemas.assistant import AssistantVoice
from haqmera.schemas.common import Language
from haqmera.voice.stt import Transcript, recognition_reservation
from haqmera.voice.transcript_script import caption_script_matches, has_indic_script
from haqmera.voice_live.captions import CaptionAudio
from haqmera.voice_live.config import INPUT_RATE, OUTPUT_RATE, VoiceLiveSettings
from haqmera.voice_live.gate import OutputGate, Release, fallback_text, model_note
from haqmera.voice_live.protocol import SocketStop, parse_frame
from haqmera.voice_live.tools import LiveTools
from haqmera.voice_live.usage import Usage

_LIMIT = "LIVE_BUDGET_EXCEEDED"
RecognizeCaption = Callable[[bytes], Awaitable[Transcript]]
_OUTPUT_FORMAT = f"audio/pcm;rate={OUTPUT_RATE}"


class ProviderLost(Exception):
    pass


@dataclass(slots=True)
class Conversation:
    principal: Principal
    session_id: str
    language: Language
    quiet: bool
    resumable: bool
    idle_at: float
    persona: AssistantVoice = AssistantVoice.FEMALE
    usage: Usage = field(default_factory=Usage)
    id: str = field(default_factory=lambda: uuid4().hex)
    handle: str | None = None
    detach_until: float | None = None
    tool_fingerprints: dict[str, bytes] = field(default_factory=dict)
    tool_results: dict[str, dict] = field(default_factory=dict)


class Connections:
    """Bound unauthenticated upgrades and retain only owner-bound checkpoints across short disconnects."""

    def __init__(self, settings: VoiceLiveSettings) -> None:
        self.settings = settings
        self.handshakes = 0
        self.sessions: dict[str, Conversation] = {}

    def attach(
        self,
        principal: Principal,
        session_id: str,
        language: Language,
        quiet: bool,
        resumable: bool,
        resume_id: str | None,
        persona: AssistantVoice = AssistantVoice.FEMALE,
    ) -> Conversation:
        now = monotonic()
        for key, item in list(self.sessions.items()):
            if item.detach_until is not None and item.detach_until <= now:
                del self.sessions[key]
        if resume_id is not None:
            state = self.sessions.get(principal.user_id)
            if (
                state is None
                or state.id != resume_id
                or state.principal != principal
                or state.session_id != session_id
                or state.detach_until is None
                or state.language != language
                or state.persona != persona
                or not resumable
                or not state.handle
                or state.usage.reconnects >= 1
            ):
                raise SocketStop("LIVE_RESUME_UNAVAILABLE", 4409, fallback=True)
            state.quiet = quiet
            state.detach_until = None
            state.usage.reconnects += 1
            return state
        previous = self.sessions.get(principal.user_id)
        if previous is not None and previous.detach_until is None:
            raise SocketStop("LIVE_BUSY", 4429, fallback=True)
        if previous is None and len(self.sessions) >= self.settings.max_connections:
            raise SocketStop("LIVE_BUSY", 4429, fallback=True)
        state = Conversation(principal, session_id, language, quiet, resumable, now, persona=persona)
        self.sessions[principal.user_id] = state
        return state

    def release(self, state: Conversation, *, disconnected: bool) -> None:
        uid = state.principal.user_id
        if disconnected and state.handle and state.usage.reconnects == 0:
            state.detach_until = min(
                state.usage.started + self.settings.max_seconds,
                state.idle_at + self.settings.idle_seconds,
                monotonic() + self.settings.reconnect_seconds,
            )
            asyncio.get_running_loop().call_later(max(0, state.detach_until - monotonic()), self._expire, state)
        else:
            self.sessions.pop(uid, None)

    def _expire(self, state: Conversation) -> None:
        if self.sessions.get(state.principal.user_id) is state and state.detach_until is not None:
            self.sessions.pop(state.principal.user_id, None)


class Bridge:
    def __init__(
        self,
        socket: WebSocket,
        state: Conversation,
        settings: VoiceLiveSettings,
        recognize_caption: RecognizeCaption | None = None,
    ) -> None:
        self.socket = socket
        self.state = state
        self.settings = settings
        self.outgoing = asyncio.Lock()
        self.provider_write = asyncio.Lock()
        self.tool_queue: asyncio.Queue[types.FunctionCall] = asyncio.Queue(maxsize=settings.max_tools)
        self.cancelled: set[str] = set()
        self.queued_ids: set[str] = set()
        self.tool_results: dict[str, dict] = {}
        self.tool_task: asyncio.Task[dict] | None = None
        self.active_tool_id: str | None = None
        self.mute_turn = False
        self.turn_open = False
        self.audio_pending = False
        self.tool_phase = False
        self.recognize_caption = recognize_caption if state.language != Language.ENGLISH else None
        self.caption_audio = CaptionAudio(settings.caption_max_seconds)
        self.caption_queue: asyncio.Queue[tuple[bytes, asyncio.Future[str | None]]] = asyncio.Queue(maxsize=1)
        self.caption_text: asyncio.Future[str | None] | None = None
        self.gate = (
            OutputGate(settings.gate_hold_seconds, settings.gate_chars_per_second) if settings.gate_enabled else None
        )
        self.gate_wake = asyncio.Event()
        self.gate_interrupting = False
        self.session = None

    async def emit(self, event: dict) -> None:
        async with self.outgoing:
            await self.socket.send_json(event)

    def check_budget(self) -> None:
        usage = self.state.usage
        if (
            usage.turns >= self.settings.max_turns
            or usage.known_cost >= Decimal(str(self.settings.max_estimated_usd))
            or not usage.tool_cost_complete
        ):
            raise SocketStop(_LIMIT, 4408, fallback=True)

    async def run(self, session, tools: LiveTools, reverify: Callable[[], Awaitable[None]]) -> None:
        self.session = session
        self.live_tools = tools
        tools.caption = self.latest_caption
        tasks = [
            asyncio.create_task(self._upstream(session)),
            asyncio.create_task(self._downstream(session)),
            asyncio.create_task(self._run_tools(session, tools)),
            asyncio.create_task(self._watch(reverify)),
        ]
        if self.gate is not None:
            tasks.append(asyncio.create_task(self._run_gate(session)))
        if self.recognize_caption is not None:
            tasks.append(asyncio.create_task(self._run_captions(self.recognize_caption)))
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in tasks:
                if task in done:
                    task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _watch(self, reverify: Callable[[], Awaitable[None]]) -> None:
        next_check = monotonic() + self.settings.recheck_seconds
        while True:
            idle_deadline = self.state.idle_at + self.settings.idle_seconds
            await asyncio.sleep(max(0, min(next_check, idle_deadline) - monotonic()))
            now = monotonic()
            if now >= self.state.idle_at + self.settings.idle_seconds:
                raise SocketStop("LIVE_IDLE_TIMEOUT", 4408, fallback=True)
            if now >= next_check:
                await reverify()
                next_check = monotonic() + self.settings.recheck_seconds

    async def _upstream(self, session) -> None:
        # Pace untrusted senders while allowing one second of network batching.
        byte_limit = INPUT_RATE * 2
        byte_credit = float(byte_limit)
        frame_credit = 100.0
        last = monotonic()
        usage = self.state.usage
        while True:
            message = await self.socket.receive()
            if message["type"] == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code", 1000))
            now = monotonic()
            elapsed = now - last
            last = now
            byte_credit = min(byte_limit, byte_credit + elapsed * byte_limit * 1.25)
            frame_credit = min(100, frame_credit + elapsed * 100) - 1
            if frame_credit < 0:
                raise SocketStop("RATE_LIMITED", 4429)
            frame = parse_frame(message)
            if isinstance(frame, bytes):
                self.check_budget()
                byte_credit -= len(frame)
                if byte_credit < 0:
                    raise SocketStop("RATE_LIMITED", 4429)
                if usage.input_bytes + len(frame) > self.settings.max_input_seconds * byte_limit:
                    raise SocketStop(_LIMIT, 4408, fallback=True)
                if _audible(frame):
                    self.state.idle_at = now
                    if not self.audio_pending:
                        usage.turn_started = now
                        self.audio_pending = True
                if self.recognize_caption is not None:
                    self.caption_audio.add(frame)
                async with self.provider_write:
                    usage.input_bytes += len(frame)
                    await session.send_realtime_input(
                        audio=types.Blob(data=frame, mime_type=f"audio/pcm;rate={INPUT_RATE}")
                    )
            elif frame.type == "end":
                raise SocketStop("LIVE_ENDED", 1000)
            elif frame.type == "audio_end":
                async with self.provider_write:
                    await session.send_realtime_input(audio_stream_end=True)
            else:
                # Auto VAD cancels upstream on new speech. The UI button drops playback immediately.
                self.mute_turn = self.turn_open or self.audio_pending
                if self.gate is not None:
                    self.gate.drop()
                await self.emit({"type": "interrupted", "reason": "client"})

    def _cancel_tools(self, ids: set[str]) -> None:
        self.cancelled.update(ids.intersection(self.queued_ids))
        if self.tool_task is not None and self.active_tool_id in self.cancelled:
            self.tool_task.cancel()

    async def _downstream(self, session) -> None:
        while True:
            received = False
            async for message in session.receive():
                received = True
                if message.session_resumption_update and self.state.resumable:
                    update = message.session_resumption_update
                    if update.resumable and update.new_handle and len(update.new_handle) <= 16_384:
                        self.state.handle = update.new_handle
                if message.usage_metadata:
                    self.state.usage.record(message.usage_metadata)
                    self.check_budget()
                if message.tool_call_cancellation:
                    self._cancel_tools(set(message.tool_call_cancellation.ids or []))
                if message.go_away is not None:
                    raise ProviderLost()
                if message.tool_call:
                    self.turn_open = True
                    self.tool_phase = True
                    for call in message.tool_call.function_calls or []:
                        self._enqueue(call)
                if activity := message.voice_activity:
                    starting = activity.voice_activity_type == "ACTIVITY_START"
                    if starting:
                        self.state.idle_at = monotonic()
                        self.caption_audio.start()
                        self._new_caption()
                    elif activity.voice_activity_type == "ACTIVITY_END":
                        await self._caption_end()
                    if starting or activity.voice_activity_type == "ACTIVITY_END":
                        await self.emit({"type": "speech", "active": starting})
                if message.server_content:
                    await self._content(message.server_content)
            if not received:
                raise ProviderLost()

    def _enqueue(self, call: types.FunctionCall) -> None:
        if not call.id or len(call.id) > 256 or not call.name or len(call.name) > 80:
            raise ProviderLost()
        args = call.args or {}
        fingerprint = sha256(dumps([call.name, args], sort_keys=True, separators=(",", ":")).encode()).digest()
        if self.state.tool_fingerprints.setdefault(call.id, fingerprint) != fingerprint:
            raise ProviderLost()
        if call.id in self.queued_ids:
            return
        self.state.usage.tool_calls += 1
        if self.state.usage.tool_calls > self.settings.max_tools:
            raise SocketStop(_LIMIT, 4408, fallback=True)
        self.queued_ids.add(call.id)
        self.tool_queue.put_nowait(call)

    async def _content(self, content: types.LiveServerContent) -> None:
        usage = self.state.usage
        if content.interrupted:
            self.mute_turn = True
            self.tool_phase = False
            self._cancel_tools(self.queued_ids)
            if self.gate is not None:
                self.gate.reset()
                self.gate.facts.clear()
            if self.gate_interrupting:
                self.gate_interrupting = False  # The gate already told the client.
            else:
                await self.emit({"type": "interrupted", "reason": "barge_in"})
        for source, transcript in (("input", content.input_transcription), ("output", content.output_transcription)):
            if not transcript or not transcript.text:
                continue
            if source == "output" and self.state.language != Language.ENGLISH:
                # Gemini sometimes ends an Urdu or Punjabi sentence with the Devanagari danda; show the Urdu full stop.
                transcript.text = transcript.text.replace("\u0965", "۔").replace("\u0964", "۔")
            if source == "input":
                # Keep what the worker actually said this turn, so a reworded bank lookup can fall back to it.
                if (live_tools := getattr(self, "live_tools", None)) is not None:
                    if getattr(self, "heard_closed", True):
                        live_tools.heard = ""
                        self.heard_closed = False
                    live_tools.heard = (live_tools.heard + transcript.text)[-500:]
                if self.state.language != Language.ENGLISH or not caption_script_matches(
                    transcript.text, Language.ENGLISH
                ):
                    continue
            else:
                self.heard_closed = True
                if self.mute_turn:
                    continue
                if self.gate is not None:
                    blocked = self.gate.blocked
                    await self._gate_release(self.gate.transcript(transcript.text, monotonic()))
                    if blocked or self.gate.blocked:
                        continue  # Withhold the caption of a blocked reply.
                if self.state.language != Language.ENGLISH and has_indic_script(transcript.text):
                    continue
                self.turn_open = True
                self.tool_phase = False
            await self.emit(
                {
                    "type": "transcript",
                    "source": source,
                    "text": transcript.text[:4000],
                    "final": bool(transcript.finished),
                }
            )
        if interim := content.interim_input_transcription:
            if (
                self.state.language == Language.ENGLISH
                and interim.text
                and caption_script_matches(interim.text, Language.ENGLISH)
            ):
                await self.emit({"type": "transcript_interim", "text": interim.text[:4000]})
        if content.model_turn:
            self.turn_open = True
            for part in content.model_turn.parts or []:
                if not part.thought and (blob := part.inline_data) and blob.data:
                    await self._audio(blob)
        if content.turn_complete:
            if self.gate is not None:
                await self._gate_release(self.gate.finish(monotonic()))
                self.gate_interrupting = False  # An echo of a gate interruption precedes the boundary.
            usage.turns += 1
            self.state.idle_at = monotonic()
            event = {"type": "turn_complete", "usage": usage.snapshot()}
            if self.tool_phase:
                # 3.8 Live can finish a function-call phase before starting its audio reply.
                self.tool_phase = False
                event["awaiting_response"] = True
            else:
                self.turn_open = False
                self.mute_turn = False
                self.audio_pending = False
                if self.gate is not None:
                    self.gate.facts.clear()  # Grounding lasts for one worker turn.
            await self.emit(event)
            self.check_budget()

    async def latest_caption(self) -> str | None:
        """The Urdu-script caption of the worker's latest turn, waiting briefly while it is being recognised."""
        pending = self.caption_text
        if pending is None:
            return None
        try:
            async with asyncio.timeout(self.settings.caption_wait_seconds):
                return await asyncio.shield(pending)
        except TimeoutError:
            return None

    def _new_caption(self) -> None:
        """Open the caption slot for a new worker turn; a tool call this turn waits on it."""
        if self.recognize_caption is None:
            return
        if self.caption_text is not None and not self.caption_text.done():
            self.caption_text.set_result(None)
        self.caption_text = asyncio.get_running_loop().create_future()

    async def _caption_end(self) -> None:
        audio = self.caption_audio.end()
        if self.recognize_caption is None:
            return
        if self.caption_text is None or self.caption_text.done():
            self._new_caption()
        assert self.caption_text is not None
        if not audio or self.caption_queue.full():
            self.caption_text.set_result(None)
            await self.emit({"type": "caption_unavailable", "source": "input"})
        else:
            self.caption_queue.put_nowait((audio, self.caption_text))

    async def _run_captions(self, recognize: RecognizeCaption) -> None:
        while True:
            audio, text = await self.caption_queue.get()
            try:
                await self._caption(recognize, audio, text)
            finally:
                if not text.done():
                    text.set_result(None)

    async def _caption(self, recognize: RecognizeCaption, audio: bytes, text: asyncio.Future[str | None]) -> None:
        usage = self.state.usage
        cap = Decimal(str(self.settings.max_estimated_usd))
        reserved = Decimal(str(recognition_reservation(len(audio) * 1000 // (2 * INPUT_RATE))))
        if usage.caption_calls >= self.settings.max_turns or usage.known_cost + reserved >= cap:
            await self.emit({"type": "caption_unavailable", "source": "input"})
            return
        usage.caption_calls += 1
        # Hold the upper estimate until the provider reports actual billed duration.
        usage.estimated_caption_cost += reserved
        try:
            transcript = await recognize(audio)
        except RuntimeFailure:
            await self.emit({"type": "caption_unavailable", "source": "input"})
            return
        if transcript.usage.estimated_cost_usd is not None:
            usage.estimated_caption_cost += Decimal(str(transcript.usage.estimated_cost_usd)) - reserved
        if transcript.status == "ok" and caption_script_matches(transcript.text, self.state.language):
            if not text.done():
                text.set_result(transcript.text)
            await self.emit(
                {
                    "type": "transcript",
                    "source": "input",
                    "text": transcript.text,
                    "final": True,
                    "provider": transcript.provider,
                    "experimental": transcript.experimental,
                }
            )
        else:
            await self.emit({"type": "caption_unavailable", "source": "input"})

    async def _audio(self, blob: types.Blob) -> None:
        self.tool_phase = False
        data = blob.data or b""
        if blob.mime_type != _OUTPUT_FORMAT or len(data) % 2:
            raise ProviderLost()
        usage = self.state.usage
        usage.output_bytes += len(data)
        if usage.output_bytes > self.settings.max_output_seconds * 2 * OUTPUT_RATE:
            raise SocketStop(_LIMIT, 4408, fallback=True)
        if usage.first_audio_ms is None and usage.turn_started is not None:
            usage.first_audio_ms = round((monotonic() - usage.turn_started) * 1000, 1)
        if self.gate is None:
            await self._play([data])
        else:
            await self._gate_release(self.gate.audio(data, monotonic()))
            self.gate_wake.set()

    async def _play(self, chunks: list[bytes]) -> None:
        if chunks and not self.state.quiet and not self.mute_turn:
            async with self.outgoing:
                for data in chunks:
                    if self.mute_turn:
                        break
                    await self.socket.send_bytes(data)

    async def _gate_release(self, release: Release) -> None:
        usage = self.state.usage
        usage.gate_unverified_chunks += release.unverified
        if self.gate is not None:
            usage.gate_max_hold_ms = max(usage.gate_max_hold_ms, round(self.gate.max_hold_ms, 1))
        await self._play(release.chunks)
        if release.blocked:
            await self._block(release.blocked)

    async def _block(self, reason: str) -> None:
        """Withhold the rest of an ungrounded reply and give the client deterministic speech instead."""
        self.state.usage.gate_blocks += 1
        await self.emit({"type": "interrupted", "reason": "unverified"})
        await self.emit(
            {
                "type": "safety_fallback",
                "reason": reason,
                "language": self.state.language.value,
                "text": fallback_text(self.state.language, reason),
            }
        )
        if self.settings.gate_interrupt_model and self.session is not None:
            # Client content interrupts the current generation; turn_complete=False asks for no new reply.
            self.gate_interrupting = True
            note = types.Content(role="user", parts=[types.Part(text=model_note(reason))])
            async with self.provider_write:
                await self.session.send_client_content(turns=note, turn_complete=False)

    async def _run_gate(self, session) -> None:
        assert self.gate is not None
        while True:
            self.gate_wake.clear()
            deadline = self.gate.deadline()
            try:
                if deadline is None:
                    await self.gate_wake.wait()
                else:
                    await asyncio.wait_for(self.gate_wake.wait(), max(0, deadline - monotonic()))
            except TimeoutError:
                pass
            await self._gate_release(self.gate.due(monotonic()))

    async def _run_tools(self, session, tools: LiveTools) -> None:
        while True:
            call = await self.tool_queue.get()
            call_id, name = call.id, call.name
            assert call_id and name
            self.active_tool_id = call_id
            try:
                if call_id in self.cancelled:
                    continue
                self.check_budget()
                # Re-emit a wage review after reconnect through Core's durable proposal replay.
                cache = self.tool_results if name == "prepare_wage_record" else self.state.tool_results
                result = cache.get(call_id)
                if result is None:
                    self.tool_task = asyncio.create_task(tools.call(name, call.args or {}, call_id))
                    try:
                        result = await self.tool_task
                    except asyncio.CancelledError:
                        if asyncio.current_task().cancelling():
                            raise
                        continue  # The provider cancelled this individual tool.
                    cache[call_id] = result
                self.check_budget()
                async with self.provider_write:
                    if call_id not in self.cancelled:
                        await session.send_tool_response(
                            function_responses=types.FunctionResponse(id=call_id, name=name, response=result)
                        )
                        if self.gate is not None:
                            self.gate.facts.add(name, result)
            finally:
                self.queued_ids.discard(call_id)
                self.cancelled.discard(call_id)
                self.tool_task = None
                self.active_tool_id = None


def _audible(data: bytes) -> bool:
    samples = array("h", data)
    if byteorder != "little":
        samples.byteswap()
    return any(abs(sample) >= 400 for sample in samples)
