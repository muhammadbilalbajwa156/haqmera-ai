"""Published list-price estimates and text-free voice usage."""

import json
from decimal import Decimal
from importlib.resources import files
from typing import Literal

from pydantic import Field

from haqmera.schemas.common import StrictModel

STT_MODEL = "chirp_2"
TTS_MODEL = "chirp3-hd"
_PRICES = json.loads(files("haqmera.voice").joinpath("pricing.json").read_text(encoding="utf-8"))
_STT_PER_MINUTE = Decimal(_PRICES[STT_MODEL]["usd_per_minute"])
_TTS_PER_MILLION = Decimal(_PRICES[TTS_MODEL]["usd_per_million"])


def stt_cost(billed_seconds: float) -> float:
    return float(Decimal(str(billed_seconds)) * _STT_PER_MINUTE / 60)


def tts_cost(characters: int) -> float:
    return float(characters * _TTS_PER_MILLION / 1_000_000)


class SpeechUsage(StrictModel):
    kind: Literal["stt", "tts"]
    provider: str
    model: str
    latency_ms: int = 0
    audio_ms: int = 0
    billed_seconds: float | None = None
    characters: int = 0
    estimated_cost_usd: float | None = None
    cached: bool = False
    failed: bool = False


class SessionUsage(StrictModel):
    stt_audio_ms: int = 0
    stt_billed_seconds: float = 0
    tts_audio_ms: int = 0
    tts_characters: int = 0
    tts_billable_characters: int = 0
    speech_latency_ms: int = 0
    speech_calls: int = 0
    speech_failures: int = 0
    tts_cache_hits: int = 0
    models: list[str] = Field(default_factory=list)
    speech_estimated_cost_usd: float = 0
    llm_estimated_cost_usd: float = 0
    model_calls: int = 0
    tool_calls: int = 0
    tokens: dict[str, int] = Field(default_factory=dict)
    unpriced_calls: int = 0

    def add_speech(self, item: SpeechUsage, *, cost_in_execution: bool = False) -> None:
        if item.kind == "stt":
            self.stt_audio_ms += item.audio_ms
            self.stt_billed_seconds += item.billed_seconds or 0
        else:
            self.tts_audio_ms += item.audio_ms
            self.tts_characters += item.characters
            if item.estimated_cost_usd is not None and not item.cached:
                self.tts_billable_characters += item.characters
            self.tts_cache_hits += int(item.cached)
        self.speech_latency_ms += item.latency_ms
        self.speech_calls += int(not item.cached)
        self.speech_failures += int(item.failed)
        if not cost_in_execution:
            self.speech_estimated_cost_usd += item.estimated_cost_usd or 0
            self.unpriced_calls += int(item.estimated_cost_usd is None)
        self.models = sorted({*self.models, item.model})

    def add_execution(self, snapshot: dict) -> None:
        self.model_calls += snapshot["model_calls"]
        self.tool_calls += snapshot["tool_calls"]
        self.llm_estimated_cost_usd += snapshot["est_cost_usd"] or 0
        if snapshot["est_cost_usd"] is None:
            self.unpriced_calls += snapshot["model_calls"]
        for name, count in snapshot["tokens"].items():
            self.tokens[name] = self.tokens.get(name, 0) + count
        self.models = sorted({*self.models, *snapshot["models_used"]})
