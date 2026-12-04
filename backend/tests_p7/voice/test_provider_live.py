"""Opt-in ADC smoke tests for the exact turn-based synthesis and caption recognizer."""

import os
from time import perf_counter

import pytest

from evaluations.phase6.mock import build_app
from haqmera.assistant.speech import TextToSpeech, decode
from haqmera.core.interfaces import Principal
from haqmera.runtime.context import RequestExecutionContext
from haqmera.schemas.assistant import AssistantVoice
from haqmera.schemas.common import Language
from haqmera.voice.settings import VoiceSettings
from haqmera.voice.stt import SpeechToText
from haqmera.voice.transcript_script import caption_script_matches


@pytest.mark.live
@pytest.mark.parametrize(
    ("language", "synthetic"),
    [
        (Language.URDU, "آج مجھے ٹھیکیدار سے پندرہ سو روپے دیہاڑی ملی۔"),
        (Language.PUNJABI, "چھنچھر مینوں ٹھیکیدار کولوں ساڈھے باراں سو روپے دیہاڑی ملی۔"),
        (Language.ENGLISH, "My contractor paid me barah sau rupees for overtime."),
    ],
)
async def test_google_turn_based_and_caption_recognizer(language, synthetic):
    project = os.getenv("VOICE_P7_TEST_PROJECT")
    if not project:
        pytest.skip("set VOICE_P7_TEST_PROJECT for three synthetic TTS and STT round trips")
    settings = build_app().app.state.services.settings
    ctx = RequestExecutionContext("p7-synthetic", Principal("p7-synthetic", "test"), settings)
    tts = TextToSpeech(project)
    stt = SpeechToText(project, VoiceSettings())
    now = perf_counter()
    clip = await tts.synthesize(synthetic, language, AssistantVoice.FEMALE, cacheable=False, allow_experimental=True)
    tts_ms = round((perf_counter() - now) * 1000)
    transcript = await stt.transcribe(decode(clip), clip.mime_type, language, ctx)
    print("Synthetic round trip", language, clip.voice, "TTS ms", tts_ms, "TTS USD", clip.estimated_cost_usd)
    print("Synthetic recognition", repr(transcript.text), transcript.usage.model_dump())
    assert transcript.status == "ok" and caption_script_matches(transcript.text, language)
    assert transcript.usage.billed_seconds is not None
