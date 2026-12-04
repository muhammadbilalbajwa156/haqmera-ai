"""Opt-in Google integration tests. Six paid requests for all three parameters."""

import json
import os

import pytest

from evaluations.phase6.live import CLIPS, round_trip


@pytest.mark.live
@pytest.mark.parametrize("sample", CLIPS, ids=lambda clip: clip.language.value)
async def test_synthetic_tts_stt_round_trip(sample):
    if not (project := os.getenv("VOICE_LIVE_PROJECT")):
        pytest.skip("Set VOICE_LIVE_PROJECT to an ADC-enabled project to run the paid voice probes.")
    result = await round_trip(project, sample)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    assert result["status"] == "ok"
    assert result["transcript"]
    assert result["tts"]["audio_ms"] > 0 and result["stt"]["billed_seconds"] > 0
    assert result["tts"]["estimated_cost_usd"] > 0 and result["stt"]["estimated_cost_usd"] > 0
    assert result["gemini_calls"] == 0
