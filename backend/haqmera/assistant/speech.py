"""Spoken output via Google Cloud Text-to-Speech (Chirp 3 HD).

The legacy endpoint selects server-generated text and caches its non-personal clips. The voice transport
has a bounded, session-scoped cache for repeat playback. Punjabi uses an opt-in experimental voice.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import math
from collections import OrderedDict
from hashlib import sha256
from threading import Lock
from time import monotonic
from typing import Literal

import google.auth
import httpx
from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import Request as AuthRequest

from haqmera.core.localization import for_speech
from haqmera.runtime.errors import InvalidRequest, NotImplementedFeature, Unavailable
from haqmera.schemas.assistant import AssistantVoice
from haqmera.schemas.common import Language, StrictModel
from haqmera.voice.persona import voice_persona
from haqmera.voice.usage import tts_cost

ENDPOINT = "https://texttospeech.googleapis.com/v1/text:synthesize"
_CACHE: OrderedDict[str, str] = OrderedDict()
_CACHE_MAX = 256
_SCOPED_CACHE_MAX = 48
_SCOPED_CLIP_MAX = 256 * 1024  # base64 bytes, with a bounded entry count
_SCOPED_CACHE_SECONDS = 120
_SCOPED_CACHE: OrderedDict[str, tuple[float, str]] = OrderedDict()


class SpeechRequest(StrictModel):
    source: Literal["greeting", "tour_step", "onboarding_question"]
    index: int | None = None
    allow_experimental: bool = False


class SpeechAudio(StrictModel):
    mime_type: Literal["audio/mpeg"] = "audio/mpeg"
    audio_base64: str
    voice: str
    characters: int
    estimated_cost_usd: float
    cached: bool


class TextToSpeech:
    def __init__(self, project: str | None) -> None:
        self.project = project
        self._credentials = None
        self._auth_lock = Lock()

    def _token(self) -> str:
        with self._auth_lock:
            if self._credentials is None:
                self._credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            if not self._credentials.valid:
                self._credentials.refresh(AuthRequest())
            return self._credentials.token

    async def authorization_headers(self) -> dict[str, str]:
        token = await asyncio.to_thread(self._token)
        headers = {"Authorization": f"Bearer {token}"}
        if self.project:
            headers["x-goog-user-project"] = self.project
        return headers

    async def synthesize(
        self,
        text: str,
        language: Language,
        voice: AssistantVoice,
        *,
        cacheable: bool,
        allow_experimental: bool,
        speaking_rate: float = 0.95,
        cache_scope: str | None = None,
    ) -> SpeechAudio:
        if language == Language.PUNJABI and not allow_experimental:
            raise NotImplementedFeature()
        if not math.isfinite(speaking_rate) or not 0.25 <= speaking_rate <= 2:
            raise InvalidRequest()
        text = speech_input(text)
        selected = voice_persona(language, voice)
        lang_code, name = selected.tts_locale, selected.tts_voice
        key = _cache_key(self.project, cache_scope, name, language, speaking_rate, text)
        _expire_scoped()
        if cacheable:
            if cache_scope is None:
                existing = _CACHE.get(key)
                if existing:
                    _CACHE.move_to_end(key)
            else:
                clip = _SCOPED_CACHE.get(key)
                existing = clip[1] if clip else None
                if clip:
                    _SCOPED_CACHE.move_to_end(key)
            if existing:
                return SpeechAudio(
                    audio_base64=existing, voice=name, characters=len(text), estimated_cost_usd=0, cached=True
                )
        if not text.strip():
            raise InvalidRequest()
        body = {
            "input": {"text": text},
            "voice": {"languageCode": lang_code, "name": name},
            "audioConfig": {"audioEncoding": "MP3", "speakingRate": speaking_rate},
        }
        try:
            headers = await self.authorization_headers()
            async with httpx.AsyncClient(timeout=10) as client:
                response = await client.post(ENDPOINT, json=body, headers=headers)
            if response.status_code != 200:
                raise Unavailable()
            audio = response.json()["audioContent"]
            if not isinstance(audio, str) or not audio or len(audio) > 4 * 1024 * 1024:
                raise Unavailable()
            base64.b64decode(audio, validate=True)
        except (GoogleAuthError, httpx.HTTPError, KeyError, TypeError, ValueError, binascii.Error):
            raise Unavailable() from None
        if cacheable:
            if cache_scope is None:
                _CACHE[key] = audio
                if len(_CACHE) > _CACHE_MAX:
                    _CACHE.popitem(last=False)
            elif len(audio) <= _SCOPED_CLIP_MAX:
                _SCOPED_CACHE[key] = (monotonic() + _SCOPED_CACHE_SECONDS, audio)
                _SCOPED_CACHE.move_to_end(key)
                if len(_SCOPED_CACHE) > _SCOPED_CACHE_MAX:
                    _SCOPED_CACHE.popitem(last=False)
        return SpeechAudio(
            audio_base64=audio,
            voice=name,
            characters=len(text),
            estimated_cost_usd=tts_cost(len(text)),
            cached=False,
        )


def speech_input(text: str) -> str:
    return for_speech(text)[:1500]


def _cache_key(project: str | None, scope: str | None, voice: str, language: Language, rate: float, text: str) -> str:
    prefix = sha256(scope.encode()).hexdigest()[:24] if scope is not None else ""
    return prefix + sha256(f"{project!r}|{scope!r}|{voice}|{language.value}|{rate}|{text}".encode()).hexdigest()


def clear_scoped_speech(cache_scope: str) -> None:
    # Voice replies own a session cache. Drop those bytes on end without disturbing legacy public clips.
    prefix = sha256(cache_scope.encode()).hexdigest()[:24]
    for key in list(_SCOPED_CACHE):
        if key.startswith(prefix):
            _SCOPED_CACHE.pop(key, None)


def _expire_scoped() -> None:
    now = monotonic()
    for key, (expires_at, _) in list(_SCOPED_CACHE.items()):
        if expires_at <= now:
            _SCOPED_CACHE.pop(key, None)


def decode(audio: SpeechAudio) -> bytes:
    return base64.b64decode(audio.audio_base64)
