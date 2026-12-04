"""Small paid round-trips using only synthetic fixtures."""

import re
from dataclasses import dataclass
from time import perf_counter

from haqmera.assistant.speech import TextToSpeech, decode
from haqmera.core.interfaces import Principal
from haqmera.runtime.context import RequestExecutionContext
from haqmera.schemas.assistant import AssistantVoice
from haqmera.schemas.common import Language
from haqmera.schemas.envelope import ExecutionBudget
from haqmera.tools.number_parser import find_amount, find_sole_amount
from haqmera.voice.settings import VoiceSettings
from haqmera.voice.stt import SpeechToText
from haqmera.voice.tts import synthesize


@dataclass(frozen=True)
class Clip:
    language: Language
    text: str
    reference: str


CLIPS = (
    Clip(Language.URDU, "آج مجھے پندرہ سو روپے ملے۔", "آج مجھے پندرہ سو روپے ملے۔"),
    Clip(Language.ENGLISH, "I received fifteen hundred rupees today.", "I received fifteen hundred rupees today."),
    Clip(Language.PUNJABI, "ਅੱਜ ਮੈਨੂੰ ਪੰਦਰਾਂ ਸੌ ਰੁਪਏ ਮਿਲੇ।", "اج مینوں پندراں سو روپے ملے۔"),
)


def _words(value: str) -> list[str]:
    return re.findall(r"[^\W_]+(?:[,.](?=\d)\d+)*", value.casefold())


def word_score(reference: str, hypothesis: str) -> tuple[int, int, float]:
    expected, observed = _words(reference), _words(hypothesis)
    row = list(range(len(observed) + 1))
    for index, term in enumerate(expected, 1):
        next_row = [index]
        for column, candidate in enumerate(observed, 1):
            next_row.append(min(next_row[-1] + 1, row[column] + 1, row[column - 1] + (term != candidate)))
        row = next_row
    errors = row[-1]
    return errors, len(expected), 1 - errors / len(expected) if expected else float(not observed)


async def round_trip(project: str, sample: Clip) -> dict:
    provider = TextToSpeech(project)
    stt = SpeechToText(project, VoiceSettings(cloud_timeout_seconds=15), provider)
    ctx = RequestExecutionContext(
        "synthetic-voice-evaluation",
        Principal("synthetic-voice-evaluation", "offline"),
        budget=ExecutionBudget(max_model_calls=0, max_tool_calls=2, cost_limit_usd=0.01, timeout_seconds=35),
    )
    started = perf_counter()
    tts_data = await synthesize(
        provider,
        sample.text,
        sample.language,
        AssistantVoice.FEMALE,
        0.95,
        "voice-live-synthetic",
        ctx,
        provider_timeout=15,
        allow_experimental=sample.language == Language.PUNJABI,
    )
    if tts_data.audio is None:
        raise RuntimeError(f"Synthetic TTS probe failed with {tts_data.error}")
    transcript = await stt.transcribe(decode(tts_data.audio), tts_data.audio.mime_type, sample.language, ctx)
    elapsed = round((perf_counter() - started) * 1000)
    errors, count, accuracy = word_score(sample.reference, transcript.text)
    amount = find_amount(transcript.text) or find_sole_amount(transcript.text)
    return {
        "language": sample.language,
        "reference": sample.reference,
        "tts_input": sample.text,
        "transcript": transcript.text,
        "status": transcript.status,
        "error": transcript.error,
        "confidence": transcript.confidence,
        "provider_language": transcript.provider_language,
        "word_edits": errors,
        "reference_words": count,
        "word_accuracy": accuracy,
        "recognized_pkr": str(amount) if amount is not None else None,
        "elapsed_ms": elapsed,
        "tts_voice": tts_data.audio.voice,
        "tts": tts_data.usage.model_dump(),
        "stt": transcript.usage.model_dump(),
        "gemini_calls": ctx.snapshot()["model_calls"],
    }
