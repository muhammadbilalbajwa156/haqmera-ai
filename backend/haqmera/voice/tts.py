"""Short-first presentation, repeat synthesis and text fallback."""

import asyncio
import re
from time import perf_counter
from typing import Literal

from pydantic import Field

from haqmera.assistant.speech import SpeechAudio, TextToSpeech, decode, speech_input
from haqmera.core.interfaces import ExecutionContext
from haqmera.core.localization import for_speech
from haqmera.runtime.errors import InvalidRequest, RuntimeFailure
from haqmera.schemas.assistant import AssistantVoice
from haqmera.schemas.common import ErrorCode, Language, StrictModel
from haqmera.voice.audio import duration_ms
from haqmera.voice.usage import TTS_MODEL, SpeechUsage, tts_cost

PROVIDER = "google-cloud-text-to-speech"
# Keep grouped money, decimals, dates and ids intact when selecting sentence breaks.
_SENTENCES = re.compile(r"(?<=[!?۔؟])\s*|(?<=\.)\s+|\n+")
FIRST_CHUNK_CHARS = 160
CHUNK_CHARS = 240
MAX_CHUNKS = 32


class Speakable(StrictModel):
    first: str = ""
    more: list[str] = Field(default_factory=list)


def speakable(text: str) -> Speakable:
    pieces = []
    for raw in _SENTENCES.split(for_speech(text)):
        segment = " ".join(raw.split())
        while segment and len(pieces) < MAX_CHUNKS:
            limit = CHUNK_CHARS if pieces else FIRST_CHUNK_CHARS
            end = len(segment) if len(segment) <= limit else segment.rfind(" ", 0, limit + 1)
            if end <= 0:
                end = limit
            pieces.append(segment[:end])
            segment = segment[end:].lstrip()
        if len(pieces) == MAX_CHUNKS:
            break
    return Speakable(first=pieces[0], more=pieces[1:]) if pieces else Speakable()


class Synthesis(StrictModel):
    text: str
    status: Literal["ok", "text_only"]
    error: ErrorCode | None = None
    audio: SpeechAudio | None = None
    usage: SpeechUsage | None = None


async def synthesize(
    provider: TextToSpeech,
    text: str,
    language: Language,
    voice: AssistantVoice,
    rate: float,
    scope: str,
    ctx: ExecutionContext,
    *,
    provider_timeout: float,
    allow_experimental: bool,
) -> Synthesis:
    if language == Language.PUNJABI and not allow_experimental:
        return Synthesis(text=text, status="text_only", error=ErrorCode.FEATURE_NOT_IMPLEMENTED)
    ctx.charge_tool("voice_synthesize")
    start = perf_counter()
    error = None
    audio = None
    audio_ms = 0
    try:
        async with asyncio.timeout(min(provider_timeout, ctx.remaining_seconds())):
            audio = await provider.synthesize(
                text,
                language,
                voice,
                cacheable=True,
                allow_experimental=allow_experimental,
                speaking_rate=rate,
                cache_scope=scope,
            )
        audio_ms = duration_ms(decode(audio), "audio/mpeg", max_bytes=3 * 1024 * 1024, max_seconds=180)
    except TimeoutError:
        error = ErrorCode.TIMEOUT
    except (RuntimeFailure, ValueError) as exc:
        error = ErrorCode.INVALID_MODEL_OUTPUT if isinstance(exc, InvalidRequest) else ErrorCode.MODEL_UNAVAILABLE
    usage = SpeechUsage(
        kind="tts",
        provider=PROVIDER,
        model=TTS_MODEL,
        latency_ms=round((perf_counter() - start) * 1000),
        audio_ms=audio_ms,
        characters=len(speech_input(text)),
        estimated_cost_usd=audio.estimated_cost_usd if audio is not None else None,
        cached=audio.cached if audio is not None else False,
        failed=error is not None,
    )
    if error:
        return Synthesis(text=text, status="text_only", error=error, usage=usage)
    return Synthesis(text=text, status="ok", audio=audio, usage=usage)


def synthesis_reservation(text: str) -> float:
    # Google documents billing per character, including whitespace. UTF-8 length is a conservative cap.
    return tts_cost(len(speech_input(text).encode()))
