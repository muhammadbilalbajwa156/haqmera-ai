import base64
import json
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from wave import open as open_wave

import httpx
import pytest

from evaluations.phase6.mock import build_app, new_session, response_data, seed_worker, wav
from haqmera.assistant.employment import create_employment
from haqmera.core.interfaces import Principal
from haqmera.schemas.assistant import AssistantVoice, EmploymentDetails
from haqmera.schemas.common import Language, pakistan_today
from haqmera.security.consent import Consent
from haqmera.voice.amounts import normalize_amount_words, spoken_amount
from haqmera.voice.persona import CustomVoiceSettings, voice_persona
from haqmera.voice.settings import VoiceSettings
from haqmera.voice.stt import REGION, SpeechToText
from haqmera.voice.transcript_script import caption_script_matches
from haqmera.voice.vocabulary import WAGE_PHRASES
from haqmera.voice_live.captions import CaptionAudio, as_wav
from haqmera.voice_live.config import INPUT_RATE, VoiceLiveSettings
from haqmera.voice_live.provider import live_config
from haqmera.voice_live.tools import LiveTools
from haqmera.voice_live.usage import Usage


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("پندرہ سو روپے", "1500"),
        ("ساڑھے بارہ سو", "1250"),
        ("ساڈھے باراں سو", "1250"),
        ("ساڈے باراں سو", "1250"),
        ("ساڑھےـ باراں سو", "1250"),
        ("پندرہں سو", "1500"),
        ("پندراں سو", "1500"),
        ("barah sau", "1200"),
        ("saadhey baran sau", "1250"),
        ("pandraan sau", "1500"),
        ("ڈیرھ ہزار", "1500"),
        ("۲٬۵۰۰٫۲۵", "2500.25"),
        ("Rs 1,200", "1200"),
        ("1.2k", "1200"),
        ("1200.250", "1200.25"),
        ("1200 or 1500", None),
        ("1200 یا 1500 روپے", None),
        ("تقریباً پندرہ سو", None),
        ("لگ بھگ پندراں سو", None),
        ("1500?", None),
        ("800.123", None),
        ("₹1500", None),
        ("USD 800", None),
        ("0", None),
        ("-500", None),
        ("1,20", None),
        ("پندرہ بارہ", None),
    ],
)
def test_spoken_amount_is_deterministic_and_does_not_pick_between_guesses(phrase, expected):
    assert spoken_amount(phrase) == (Decimal(expected) if expected else None)


@pytest.mark.parametrize("phrase", ["one thousand -800", "one thousand +200", "ہزار −۸۰۰", "1500–1800"])
def test_spoken_amount_does_not_perform_signed_arithmetic(phrase):
    assert spoken_amount(phrase) is None
    assert spoken_amount("1,500/-") == Decimal("1500")


@pytest.mark.parametrize(
    ("language", "text", "allowed"),
    [
        (Language.URDU, "اج مجھے 1500 روپے ملے۔", True),
        (Language.URDU, "آج overtime کے پیسے ملے۔", True),
        (Language.URDU, "आज मुझे ₹1500 मिले।", False),
        (Language.URDU, "آج मुझे १५०० ملے۔", False),
        (Language.URDU, "today", False),
        (Language.PUNJABI, "مینوں پندراں سو روپے ملے۔", True),
        (Language.PUNJABI, "ਮੈਨੂੰ 1250 ਰੁਪਏ ਮਿਲੇ।", False),
        (Language.PUNJABI, "۱۲۵۰۔", True),
        (Language.PUNJABI, "१२५०।", False),
        (Language.ENGLISH, "Paid Rs. 1,200 for café work.", True),
        (Language.ENGLISH, "Paid ۱۵۰۰ today.", True),
        (Language.ENGLISH, "Paid آج", False),
    ],
)
def test_caption_script_controls(language, text, allowed):
    assert caption_script_matches(text, language) is allowed


@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize(("persona", "name"), [(AssistantVoice.FEMALE, "Achird"), (AssistantVoice.MALE, "Achird")])
def test_live_names_match_turn_based_voice(language, persona, name):
    config = live_config(language, resumable=False, persona=persona)
    selected = voice_persona(language, persona)
    assert config.speech_config.voice_config.prebuilt_voice_config.voice_name == selected.name == name
    assert selected.tts_voice.endswith(f"-Chirp3-HD-{name}")
    assert config.input_audio_transcription.language_codes == [{"en": "en-IN", "ur": "ur-PK", "pa": "pa"}[language]]
    assert "warmly" in config.system_instruction and "slowly" in config.system_instruction
    assert selected.experimental == (language == Language.PUNJABI)


def test_custom_voice_settings_are_server_only(monkeypatch):
    monkeypatch.setenv("VOICE_CUSTOM_VOICE_CHIRP_KEY", "fixture-secret")
    assert not CustomVoiceSettings().consent_verified
    assert VoiceSettings().custom_voice.chirp_key.get_secret_value() == "fixture-secret"
    assert "fixture-secret" not in str(VoiceSettings())
    assert "custom_voice" not in VoiceSettings().model_dump()


@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize("adapted", [True, False])
async def test_stt_sends_language_specific_inline_adaptation(monkeypatch, language, adapted):
    credentials = type("ADC", (), {})()

    async def authorize():
        return {"Authorization": "Bearer synthetic"}

    credentials.authorization_headers = authorize

    def respond(request):
        assert request.url.host == f"{REGION}-speech.googleapis.com"
        assert request.url.path.endswith(f"/locations/{REGION}/recognizers/_:recognize")
        body = json.loads(request.content)
        assert body["content"] == base64.b64encode(wav()).decode("ascii")
        config = body["config"]
        assert config["model"] == "chirp_2"
        assert config["languageCodes"] == ["en-IN" if language == Language.ENGLISH else "ur-PK"]
        if adapted:
            serialized = config["adaptation"]["phraseSets"][0]["inlinePhraseSet"]["phrases"]
            assert [phrase["value"] for phrase in serialized] == list(WAGE_PHRASES[language])
            assert {phrase["boost"] for phrase in serialized} == {5.0}
        else:
            assert "adaptation" not in config
        return httpx.Response(200, json={"results": []})

    client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
    speech = SpeechToText("fixture", VoiceSettings(stt_wage_adaptation=adapted), credentials)
    assert await speech._recognize(wav(), language) == (200, {"results": []})


def test_pcm_caption_buffer_keeps_only_one_second_of_preroll():
    buffer = CaptionAudio(max_seconds=3)
    buffer.add(b"\0" * INPUT_RATE * 2)
    buffered = b"\x01\x00" * INPUT_RATE
    buffer.add(buffered)
    buffer.start()
    buffer.add(buffered)
    out = buffer.end()
    with open_wave(BytesIO(as_wav(out)), "rb") as stream:
        assert (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) == (INPUT_RATE, 1, 2)
        assert stream.readframes(INPUT_RATE * 2) == buffered * 2
    assert not buffer.end()


def test_pcm_caption_buffer_drops_overlong_turn_and_recovers():
    buffer = CaptionAudio(max_seconds=1)
    buffer.start()
    buffer.add(b"\x00" * (2 * INPUT_RATE + 2))
    assert not buffer.end()
    buffer.start()
    buffer.add(b"\x01\x02")
    assert buffer.end() == b"\x01\x02"


def test_normalizer_preserves_case_and_non_amount_text():
    assert normalize_amount_words("آج ABC نے ساڈے باراں سو دیے۔") == "آج ABC نے ساڈھے باراں سو دیے۔"


@pytest.mark.parametrize(
    ("language", "localized"),
    [
        ("en", "Add your job details first."),
        ("ur", "پہلے اپنی نوکری کی تفصیل درج کریں۔"),
        ("pa", "پہلاں اپنی نوکری دی تفصیل لکھو۔"),
    ],
)
@pytest.mark.parametrize("profile_exists", [True, False])
async def test_live_and_turn_based_offer_same_localized_job_guidance(language, localized, profile_exists):
    app = build_app()
    if profile_exists:
        await seed_worker(app.repo, onboarded=False)
    async with app.client() as client:
        sid = await new_session(client, language)
        events = []
        live = _live_tools(app, sid, language, events)
        day = pakistan_today().isoformat()
        result = await live.call("prepare_wage_record", {"amount_pkr": "800", "work_date": day}, "test")
        turn = await _turn_wage(client, sid, amount="800", day=day)
        assert result["status"] == turn["status"] == "needs_clarification"
        assert result["guidance"] == turn["text"] == localized
        assert result["missing_information"] == ["job"]
        assert events == [{"type": "guidance", "text": localized}]
        assert turn["pending_confirmation"] is None
    assert not await app.repo.list_pending_confirmations("voice-worker")
    assert app.llm.calls == 0


@pytest.mark.parametrize(
    ("amount", "date_kind", "consent", "expected_status"),
    [
        ("800", "today", False, "permission_denied"),
        ("0", "today", True, "needs_clarification"),
        ("1500.345", "today", True, "needs_clarification"),
        ("10000001", "today", True, "needs_clarification"),
        ("1500", "future", True, "needs_clarification"),
        ("1500", "malformed", True, "needs_clarification"),
        ("800", "today", True, "needs_confirmation"),
        ("සා", "today", True, "needs_clarification"),
    ],
)
async def test_live_and_turn_based_share_diary_validation_with_owned_employment(
    amount, date_kind, consent, expected_status
):
    app = build_app()
    await seed_worker(app.repo)
    principal = Principal("voice-worker", "dev")
    profile = await app.repo.get_profile(principal.user_id)
    profile.consents.update({Consent.EMPLOYMENT_DETAILS: True, Consent.WAGE_RECORDS: consent})
    await app.repo.upsert_profile(profile, expected_version=profile.version)
    await create_employment(app.repo, principal, EmploymentDetails(occupation="Painter"))
    day = {
        "today": pakistan_today().isoformat(),
        "future": (pakistan_today() + timedelta(days=1)).isoformat(),
        "malformed": "2025-02-31",
    }[date_kind]
    events = []
    async with app.client() as client:
        sid = await new_session(client, "en")
        live = _live_tools(app, sid, "en", events)
        result = await live.call("prepare_wage_record", {"amount_pkr": amount, "work_date": day}, "test")
        turn = await _turn_wage(client, sid, amount=amount, day=day)
        assert result["status"] == turn["status"] == expected_status
        if expected_status == "needs_confirmation":
            assert events[0]["financial_readback"] == turn["financial_readback"]
            assert events[0]["financial_readback"] == [{"amount_pkr": amount, "work_date": day, "payment_date": day}]
        else:
            assert events == [{"type": "guidance", "text": turn["text"]}]
            assert turn["pending_confirmation"] is None
    assert not await app.repo.list_wage_entries(principal.user_id)
    assert app.llm.calls == 0


def _live_tools(app, sid, language, events):
    async def emit(event):
        events.append(event)

    return LiveTools(
        app.app.state.services,
        VoiceLiveSettings(),
        Principal("voice-worker", "dev"),
        sid,
        Language(language),
        Usage(),
        emit,
        operation_scope="fixture",
    )


async def _turn_wage(client, sid, *, amount, day):
    return response_data(
        await client.post(
            "/api/v1/voice/message",
            json={
                "session_id": sid,
                "utterance_id": "turn",
                "action": "DAILY_WAGE_RECORD",
                "action_payload": {
                    "record": {
                        "kind": "payment",
                        "payment_type": "wage",
                        "amount_pkr": amount,
                        "work_date": day,
                        "payment_date": day,
                    }
                },
            },
        )
    )


async def test_preferences_return_active_and_per_language_voice_without_changing_patch_contract():
    app = build_app()
    async with app.client() as client:
        first = response_data(await client.get("/api/v1/voice/preferences"))
        assert first["active_voice"]["name"] == "Achird"
        patched = response_data(
            await client.patch("/api/v1/voice/preferences", json={"assistant_voice": "male", "language": "pa"})
        )
    assert patched["preferences"]["assistant_voice"] == "male"
    assert patched["active_voice"] == patched["voices"]["pa"]
    assert patched["active_voice"]["experimental"]
    assert {voice["name"] for voice in patched["voices"].values()} == {"Achird"}


@pytest.mark.parametrize(
    "draft",
    [
        {"amount_received_pkr": "800", "work_date": "today"},
        {"draft": {"amount_received_pkr": "800", "work_date": "today", "currency": "PKR"}},
        {"amount": "بارہ سو", "date": "today"},
    ],
)
async def test_legacy_voice_form_cannot_offer_a_wage_proposal_to_a_new_account(draft):
    app = build_app()
    await seed_worker(app.repo, onboarded=False)
    async with app.client() as client:
        sid = await new_session(client, "en")
        turn = response_data(
            await client.post(
                "/api/v1/voice/message",
                json={
                    "session_id": sid,
                    "utterance_id": "legacy-form",
                    "action": "DAILY_WAGE_RECORD",
                    "action_payload": draft,
                },
            )
        )
    assert turn["text"] == "Add your job details first."
    assert turn["pending_confirmation"] is None
    assert not await app.repo.list_pending_confirmations("voice-worker")


@pytest.mark.parametrize(
    ("phrase", "value"), [("ساڈے باراں سو", "1250"), ("barah sau", "1200"), ("1200 or 1500", None)]
)
async def test_live_and_turn_based_normalize_the_same_spoken_slot(phrase, value):
    app = build_app()
    await seed_worker(app.repo)
    principal = Principal("voice-worker", "dev")
    profile = await app.repo.get_profile(principal.user_id)
    profile.consents[Consent.EMPLOYMENT_DETAILS] = True
    await app.repo.upsert_profile(profile, expected_version=profile.version)
    await create_employment(app.repo, principal, EmploymentDetails(occupation="Painter"))
    today = pakistan_today().isoformat()
    events = []
    async with app.client() as client:
        sid = await new_session(client, "pa")
        live = _live_tools(app, sid, "pa", events)
        result = await live.call("prepare_wage_record", {"amount_pkr": phrase, "work_date": "today"}, "test")
        turn = await _turn_wage(client, sid, amount=phrase, day="today")
    assert result["status"] == turn["status"]
    if value is None:
        assert result["status"] == "needs_clarification"
        assert events == [{"type": "guidance", "text": turn["text"]}]
        assert not turn["financial_readback"]
    else:
        assert result["status"] == "needs_confirmation"
        assert events[0]["financial_readback"] == turn["financial_readback"]
        assert turn["financial_readback"] == [{"amount_pkr": value, "work_date": today, "payment_date": today}]


@pytest.mark.parametrize(
    ("language", "question", "expected"),
    [
        ("en", "how do I log out?", "Log out"),
        ("ur", "میرا شہر کون سا ہے؟", "شہر"),
        ("en", "what colour is the moon?", "Sorry"),
    ],
)
async def test_live_answers_app_and_profile_questions_from_the_knowledge_base(language, question, expected):
    app = build_app()
    await seed_worker(app.repo)
    async with app.client() as client:
        sid = await new_session(client, language)
        events: list[dict] = []
        live = _live_tools(app, sid, language, events)
        result = await live.call("answer_app_question", {"question": question}, "call-1")
    assert result["status"] in {"success", "not_found"} and expected in result["say"]
    # A clear bank match needs no model; an unmatched question may ask the small model to pick (never to write).
    assert app.llm.calls <= (0 if result["status"] == "success" else 1)
