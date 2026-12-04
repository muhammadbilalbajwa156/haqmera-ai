from io import BytesIO
from wave import open as open_wave

import pytest

from haqmera.runtime.errors import BudgetExceeded
from haqmera.voice.stt import SpeechToText
from tests_p6.live.test_socket import PATH, PCM, finish, push, queued, start
from tests_p6.live.test_socket import rig as socket_rig  # noqa: F401


@pytest.mark.parametrize(
    ("language", "live_transcription", "correct_caption"),
    [
        ("ur", "आज मुझे ₹1500 मिले।", "آج مجھے پندرہ سو روپے ملے۔"),
        ("pa", "ਮੈਨੂੰ 1250 ਰੁਪਏ ਮਿਲੇ।", "مینوں ساڈھے باراں سو روپے ملے۔"),
    ],
)
@pytest.mark.parametrize("recognition", ["ok", "wrong_script", "unavailable"])
def test_native_caption_recognizes_same_pcm_and_never_leaks_incompatible_script(
    monkeypatch,
    request,
    language,
    live_transcription,
    correct_caption,
    recognition,
):
    calls = []
    rig = request.getfixturevalue("socket_rig")

    async def recognize(self, audio, selected_language):
        calls.append(selected_language)
        with open_wave(BytesIO(audio), "rb") as stream:
            assert (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) == (16000, 1, 2)
            assert stream.readframes(10000) == PCM * 2
        text = correct_caption if recognition == "ok" else live_transcription
        if recognition == "unavailable":
            return 503, {}
        return 200, {
            "results": [{"languageCode": "ur-PK", "alternatives": [{"transcript": text}]}],
            "metadata": {"totalBilledDuration": "1s"},
        }

    monkeypatch.setattr(SpeechToText, "_recognize", recognize)
    provider = rig.add()
    rig.fake.sessions.append(provider)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, language=language)
        assert ws.receive_json()["voice"]["name"] == "Achird"
        ws.send_bytes(PCM)
        assert queued(rig.client, provider.sent)["audio"].data == PCM
        push(rig.client, provider, voice_activity={"voice_activity_type": "ACTIVITY_START"})
        assert ws.receive_json() == {"type": "speech", "active": True}
        ws.send_bytes(PCM)
        assert queued(rig.client, provider.sent)["audio"].data == PCM
        push(
            rig.client,
            provider,
            server_content={
                "input_transcription": {"text": live_transcription},
                "interim_input_transcription": {"text": live_transcription},
                "output_transcription": {"text": live_transcription},
            },
        )
        push(rig.client, provider, voice_activity={"voice_activity_type": "ACTIVITY_END"})
        assert ws.receive_json() == {"type": "speech", "active": False}
        event = ws.receive_json()
        if recognition == "ok":
            assert event == {
                "type": "transcript",
                "source": "input",
                "text": correct_caption,
                "final": True,
                "provider": "google-cloud-speech-to-text-v2",
                "experimental": language == "pa",
            }
        else:
            assert event == {"type": "caption_unavailable", "source": "input"}
        push(rig.client, provider, server_content={"turn_complete": True})
        usage = ws.receive_json()["usage"]
        assert usage["caption_calls"] == 1 and usage["estimated_caption_usd"] > 0
        finish(ws)
    assert calls == [language]


def test_caption_tool_budget_failure_keeps_live_connection_open(request, monkeypatch):
    async def recognize(*_args):
        raise BudgetExceeded()

    monkeypatch.setattr(SpeechToText, "transcribe", recognize)
    rig = request.getfixturevalue("socket_rig")
    provider = rig.add()
    rig.fake.sessions.append(provider)
    with rig.client.websocket_connect(PATH) as ws:
        start(ws, language="ur")
        assert ws.receive_json()["type"] == "ready"
        push(rig.client, provider, voice_activity={"voice_activity_type": "ACTIVITY_START"})
        assert ws.receive_json() == {"type": "speech", "active": True}
        ws.send_bytes(PCM)
        assert queued(rig.client, provider.sent)["audio"].data == PCM
        push(rig.client, provider, voice_activity={"voice_activity_type": "ACTIVITY_END"})
        assert ws.receive_json() == {"type": "speech", "active": False}
        assert ws.receive_json() == {"type": "caption_unavailable", "source": "input"}
        push(rig.client, provider, server_content={"turn_complete": True})
        assert ws.receive_json()["type"] == "turn_complete"
        finish(ws)
