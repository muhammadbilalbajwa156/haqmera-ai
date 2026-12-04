import asyncio
import json
import time
from collections import deque
from types import SimpleNamespace

import pytest
from google.genai import types

from evaluations.phase2.http import ONBOARDING_CONSENTS, assert_error, data
from haqmera.assistant import onboarding_voice
from haqmera.config import AIProvider
from haqmera.core.localization import for_speech
from haqmera.models.errors import ModelQuotaExhausted, ModelTimeout, ModelUnavailable
from haqmera.models.genai_client import GenAIClient
from haqmera.observability.pricing import estimate_audio_cost, pricing_for
from haqmera.schemas.common import pakistan_today
from haqmera.voice.stt import SpeechToText

from .support import ANSWER, CONFIRM, START, STATUS, STRUCTURED

VOICE = "/onboarding/voice"
real_transcribe = SpeechToText.transcribe


def ogg(packets=1):
    """Build Opus pages with 120 ms packets for the duration validator."""
    entries = [b"OpusHead\x01\x01" + bytes(9), b"OpusTags", *([b"\x1b\x02"] * packets)]
    granule_position = (packets * 5760).to_bytes(8, "little")
    return (
        b"OggS\x00\x06" + granule_position + bytes(12) + bytes([len(entries), *map(len, entries)]) + b"".join(entries)
    )


def upload(worker, *, etag=None, step=None, audio=None, mime="audio/ogg"):
    return worker.request(
        "POST",
        VOICE,
        files={"audio": ("sample.ogg", ogg() if audio is None else audio, mime)},
        data={"step": step} if step else None,
        headers={"If-Match": etag} if etag else {},
    )


@pytest.fixture
def gemini(monkeypatch, app_client):
    _, _, settings = app_client
    model_settings = settings.model_copy(
        update={"ai_provider": AIProvider.VERTEX, "model_fallbacks": ["gemini-3.5-flash"], "model_max_retries": 2}
    )
    model = GenAIClient(model_settings, pricing_for(model_settings))
    replies = deque()
    calls = []

    async def generate_content(**kwargs):
        calls.append(kwargs)
        assert replies, "unexpected Gemini call"
        reply = replies.popleft()
        if isinstance(reply, Exception):
            raise reply
        return types.GenerateContentResponse(
            candidates=[types.Candidate(content=types.Content(parts=[types.Part.from_text(text=json.dumps(reply))]))],
        )

    sdk = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate_content)))
    monkeypatch.setattr(model, "_sdk", sdk)
    monkeypatch.setattr("haqmera.api.assistant._llm", lambda _: model)

    async def unexpected_stt(*_):
        pytest.fail("unexpected call to Cloud STT")

    monkeypatch.setattr(SpeechToText, "transcribe", unexpected_stt)
    return SimpleNamespace(replies=replies, calls=calls)


def reply(heard, answer=None, *, intent="answer", **extra):
    return {"heard": heard, "answer": answer, "intent": intent, "no_speech": False} | extra


def advance(worker, target, language="pa"):
    turn = worker.send("POST", START, {"language": language})
    for step, body in STRUCTURED:
        if step == target:
            break
        turn = worker.send("POST", ANSWER, body)
    assert turn["step"] == target
    return turn


@pytest.mark.parametrize(
    ("language", "heard", "name"),
    [
        ("pa", "میرا ناں محمد بلال باجوہ اے", "محمد بلال باجوہ"),
        ("en", "My name is Mohammed Bilal Bajwa.", "Mohammed Bilal Bajwa"),
    ],
)
def test_name_uses_one_audio_call_and_saves_only_in_draft(worker, gemini, language, heard, name):
    start = worker.request("POST", START, json={"language": language})
    gemini.replies.append(reply(heard, name))
    response = upload(worker, etag=start.headers["ETag"], mime="audio/ogg; codecs=opus")
    turn = data(response)
    assert response.headers["ETag"] != start.headers["ETag"]
    assert turn["heard"] == heard and turn["understood"] == {"name": name}
    assert name in turn["acknowledgement"] and turn["step"] == "occupation"
    assert turn["speak_text"] == for_speech(f"{turn['acknowledgement']} {turn['question']}")
    assert name in worker.get(STATUS)["summary"].values()
    assert_error(worker.request("GET", "/profile"), 404, "NOT_FOUND")
    assert turn["model_calls"] == len(gemini.calls) == 1
    (call,) = gemini.calls
    audio, question = call["contents"]
    assert audio.inline_data.data == ogg() and audio.inline_data.mime_type == "audio/ogg"
    assert data(start)["question"] in question.text and pakistan_today().isoformat() in question.text
    assert heard not in call["config"].system_instruction
    assert call["config"].thinking_config.thinking_level == types.ThinkingLevel.MINIMAL
    assert call["config"].max_output_tokens == 256


def test_occupation_and_volunteered_wage_from_free_speech(worker, gemini):
    advance(worker, "occupation")
    gemini.replies.append(
        reply("میں راج مستری آں تے روز دے پندرہ سو لیندا ہاں", "construction_mason", wage="1500 daily")
    )
    turn = data(upload(worker))
    assert turn["understood"] == {"occupation": "construction_mason", "wage": {"amount": "1500", "period": "daily"}}
    assert turn["step"] == "province"
    assert "راج مستری" in turn["speak_text"]
    assert "construction_mason" in gemini.calls[0]["contents"][1].text


def test_wage_canonical_answer_is_validated(worker, gemini):
    advance(worker, "wage")
    gemini.replies.append(reply("روز دے پندرہ سو", "1500 daily"))
    turn = data(upload(worker))
    assert turn["understood"] == {"wage": {"amount": "1500", "period": "daily"}}
    assert turn["step"] == "hours" and turn["model_calls"] == 1


def test_garbage_answer_and_ungrounded_extraction_leave_answers_unchanged(worker, gemini):
    before = advance(worker, "wage")
    gemini.replies.extend([reply("سمجھ نئیں آئی", "999999999 daily"), {"wage_amount": "1500", "wage_period": "daily"}])
    turn = data(upload(worker))
    assert turn["step"] == before["step"] and turn["summary"] == before["summary"]
    assert turn["error"] and turn["speak_text"].startswith(turn["error"])
    assert turn["understood"] == {} and turn["model_calls"] == 2
    assert turn["heard"] in gemini.calls[1]["contents"]


def test_bad_canonical_answer_can_be_recovered_by_grounded_text_extraction(worker, gemini):
    advance(worker, "wage")
    gemini.replies.extend([reply("روز دے 1500", "invalid"), {"wage_amount": "1500", "wage_period": "روز"}])
    turn = data(upload(worker))
    assert turn["understood"]["wage"] == {"amount": "1500", "period": "daily"}
    assert turn["model_calls"] == 2


@pytest.mark.parametrize(
    ("step", "next_step", "optional"), [("weekly_holidays", "employer", True), ("name", "name", False)]
)
def test_skip_is_allowed_only_on_optional_steps(worker, gemini, step, next_step, optional):
    advance(worker, step)
    gemini.replies.append(reply("ایہہ سوال چھڈ دیو", intent="skip"))
    turn = data(upload(worker))
    assert turn["step"] == next_step
    assert (turn["acknowledgement"] is not None) is optional
    assert (turn["error"] is None) is optional


def test_repeat_is_the_same_question_without_acknowledgement(worker, gemini):
    before = advance(worker, "occupation")
    gemini.replies.append(reply("فیر پچھو", intent="repeat_question"))
    turn = data(upload(worker))
    assert turn["step"] == before["step"] and turn["summary"] == before["summary"]
    assert turn["acknowledgement"] is None and turn["speak_text"] == before["question"]


@pytest.mark.parametrize("starting_step", ["occupation", "review"])
def test_correction_reopens_answered_step(worker, gemini, starting_step):
    before = advance(worker, starting_step)
    gemini.replies.append(reply("میرا ناں بدلو", intent="correct_previous", correct_step="name"))
    response = upload(worker)
    turn = data(response)
    assert turn["step"] == "name" and turn["acknowledgement"].startswith("جی،")
    assert turn["summary"] == before["summary"]
    assert worker.get(STATUS)["step"] == "name"
    assert turn["review_decision"] == ("change" if starting_step == "review" else None)
    gemini.replies.append(reply("میرا ناں آمنہ علی اے", "آمنہ علی"))
    turn = data(upload(worker, etag=response.headers["ETag"]))
    assert turn["understood"] == {"name": "آمنہ علی"} and turn["step"] == starting_step


def test_correction_cannot_open_unanswered_step(worker, gemini):
    before = advance(worker, "occupation")
    gemini.replies.append(reply("کم شروع کرن دی تاریخ", intent="correct_previous", correct_step="start_date"))
    turn = data(upload(worker))
    assert turn["step"] == before["step"] and turn["summary"] == before["summary"]


@pytest.mark.parametrize(
    ("language", "heard"),
    [
        ("en", "No, my city is Multan."),
        ("ur", "نہیں میرا شہر ملتان ہے"),
        ("pa", "نئیں، میرا شہر ملتان اے۔"),
    ],
)
def test_review_city_correction_uses_transcript_when_understanding_stalls(
    worker, app_client, gemini, monkeypatch, language, heard
):
    _, _, settings = app_client
    monkeypatch.setattr(settings, "google_cloud_project", "test-project")

    async def recognize(*_):
        return 200, {"results": [{"alternatives": [{"transcript": heard}]}]}

    async def slow_understanding(*_):
        await asyncio.sleep(30)

    monkeypatch.setattr(SpeechToText, "_recognize", recognize)
    monkeypatch.setattr(onboarding_voice.OnboardingVoice, "_understand", slow_understanding)
    review = advance(worker, "review", language)
    turn = data(upload(worker))
    # The new city is in the sentence, so it is stored and the review is read again with Multan.
    assert turn["heard"] == heard and turn["step"] == "review"
    assert turn["review_decision"] == "change"
    assert turn["summary"] != review["summary"]
    assert "Multan" in str(turn["summary"]) or "ملتان" in str(turn["summary"])
    assert worker.get(STATUS)["step"] == "review"


def test_punjabi_mason_is_recognized_when_the_transcript_joins_the_words():
    from haqmera.assistant.parsing import parse_occupation

    assert parse_occupation("میرا اج مستریاں") == ("construction_mason", None)


@pytest.mark.parametrize("no_speech", [True, False])
def test_unclear_audio_speaks_kind_retry_and_question(worker, gemini, no_speech):
    before = advance(worker, "name", "ur")
    gemini.replies.append(reply("" if no_speech else "ا", intent="unclear", no_speech=no_speech))
    turn = data(upload(worker))
    assert turn["step"] == "name" and turn["question"] == before["question"]
    assert turn["heard"] == (None if no_speech else "ا")
    assert turn["speak_text"] == f"{turn['error']} {turn['question']}"
    assert "آواز صاف نہیں آئی" in turn["error"]


def test_review_reads_details_and_voice_approval_requires_separate_confirmation(worker, gemini):
    review = advance(worker, "review", "ur")
    assert "Amna Noor" in review["speak_text"] and "1200.50 روپے" in review["speak_text"]
    assert "15 جنوری 2025" in review["speak_text"]
    assert "اگر ہاں، تو 'جی ہاں' کہیں، ہم آپ کی پروفائل اور کام کی تفصیل محفوظ کر لیں گے۔" in review["speak_text"]
    gemini.replies.append(reply("جی ہاں۔", "yes"))
    response = upload(worker, step="review")
    turn = data(response)
    assert turn["review_decision"] == "approve" and turn["step"] == "review"
    assert turn["status"] == "awaiting_confirmation"
    assert_error(worker.request("GET", "/profile"), 404, "NOT_FOUND")
    assert worker.get("/employment") == []
    approved = worker.send(
        "POST",
        CONFIRM,
        {"approved": True, "consents": ONBOARDING_CONSENTS},
        headers={"If-Match": response.headers["ETag"]},
    )
    assert approved["status"] == "completed"


@pytest.mark.parametrize(("heard", "answer", "expected"), [("جی نئیں", "no", "change"), ("ہیں؟", "yes", None)])
def test_review_rejection_or_ambiguous_approval_keeps_draft(worker, gemini, heard, answer, expected):
    advance(worker, "review")
    gemini.replies.append(reply(heard, answer))
    turn = data(upload(worker))
    assert turn["review_decision"] == expected and turn["step"] == "review"
    assert_error(worker.request("GET", "/profile"), 404, "NOT_FOUND")


@pytest.mark.parametrize("failure", [ModelUnavailable, ModelQuotaExhausted, ModelTimeout])
def test_gemini_failure_falls_back_to_stt(worker, app_client, gemini, monkeypatch, failure):
    client, _, settings = app_client
    monkeypatch.setattr(settings, "google_cloud_project", "test-project")
    calls = []

    async def transcribe(self, audio, content_type, language, ctx):
        calls.append(language)
        return await real_transcribe(self, audio, content_type, language, ctx)

    async def recognize(*_):
        return 200, {"results": [{"alternatives": [{"transcript": "My name is Amna Noor"}]}]}

    monkeypatch.setattr(SpeechToText, "transcribe", transcribe)
    monkeypatch.setattr(SpeechToText, "_recognize", recognize)
    advance(worker, "name", "en")
    gemini.replies.append(failure())
    turn = data(upload(worker))
    assert turn["heard"] == "My name is Amna Noor" and turn["understood"] == {"name": "Amna Noor"}
    # Cloud STT now runs beside Gemini from the start rather than after it fails.
    assert len(gemini.calls) == 1 and calls == []
    assert client.app.state.voice_runtime.stt.project == "test-project"


def test_exhausted_voice_allowance_uses_stt_even_when_text_budget_is_separate(worker, app_client, gemini, monkeypatch):
    _, _, settings = app_client
    monkeypatch.setattr(settings, "google_cloud_project", "test-project")
    monkeypatch.setattr(SpeechToText, "transcribe", real_transcribe)

    async def recognize(*_):
        return 200, {"results": [{"alternatives": [{"transcript": "mason"}]}]}

    monkeypatch.setattr(SpeechToText, "_recognize", recognize)
    monkeypatch.setattr(onboarding_voice, "MAX_VOICE_MODEL_CALLS_PER_ONBOARDING", 1)
    advance(worker, "name", "en")
    gemini.replies.append(reply("My name is Amna Noor", "Amna Noor"))
    assert data(upload(worker))["model_calls"] == 1
    turn = data(upload(worker))
    assert turn["understood"] == {"occupation": "construction_mason"}
    assert len(gemini.calls) == 1 and turn["model_calls"] == 0


def test_request_budget_exhaustion_returns_retryable_error_without_calls(worker, app_client, gemini, monkeypatch):
    _, _, settings = app_client
    monkeypatch.setattr(settings, "request_cost_limit_usd", 0)
    advance(worker, "name")
    response = upload(worker)
    assert_error(response, 503, "MODEL_UNAVAILABLE")
    assert response.json()["error"]["retryable"]
    assert not gemini.calls


def test_stt_failure_returns_retryable_error(worker, gemini, monkeypatch):
    monkeypatch.setattr(SpeechToText, "transcribe", real_transcribe)
    advance(worker, "name")
    gemini.replies.append(ModelUnavailable())
    response = upload(worker)
    assert_error(response, 503, "MODEL_UNAVAILABLE")
    assert response.json()["error"]["retryable"]


def test_etag_conflict_and_bad_audio_never_reach_provider(worker, gemini):
    advance(worker, "name")
    assert_error(upload(worker, etag='"0"'), 409, "CONFLICT")
    assert_error(upload(worker, mime="audio/wav"), 415, "VALIDATION_ERROR")
    assert_error(upload(worker, audio=ogg(126)), 422, "VALIDATION_ERROR")
    assert_error(upload(worker, audio=b"broken"), 422, "VALIDATION_ERROR")
    assert_error(upload(worker, audio=bytes(1024 * 1024 + 1)), 413, "VALIDATION_ERROR")
    assert not gemini.calls


def test_default_audio_rates_price_modality_separately(app_client):
    _, _, settings = app_client
    settings = settings.model_copy(update={"ai_provider": AIProvider.VERTEX})
    assert estimate_audio_cost(settings, "gemini-3.1-flash-lite", 500, 100, 0, 320) == pytest.approx(0.000355)
    assert estimate_audio_cost(settings, "gemini-3.1-flash-lite", 500, 100, 0, None) == pytest.approx(
        0.000275
    )  # no audio tokens: text rates only
    assert estimate_audio_cost(settings, "gemini-3.5-flash-lite", 500, 100, 0, 320) == pytest.approx(0.0004)
    assert estimate_audio_cost(settings, "gemini-3.5-flash", 500, 100, 0, 320) == pytest.approx(0.00165)


def test_reply_switches_to_the_language_the_worker_speaks(worker, gemini):
    advance(worker, "occupation", language="en")
    gemini.replies.append(reply("میں مستری کا کام کرتا ہوں", "construction_mason", spoken_language="ur"))
    turn = data(upload(worker))
    assert turn["localisation"]["language"] == "ur"
    assert turn["understood"] == {"occupation": "construction_mason"} and turn["step"] == "province"
    assert worker.get(STATUS)["localisation"]["language"] == "ur"


def test_a_bare_name_does_not_switch_the_language(worker, gemini):
    start = worker.request("POST", START, json={"language": "ur"})
    gemini.replies.append(reply("Bilal Bajwa", "Bilal Bajwa", spoken_language="en"))
    turn = data(upload(worker, etag=start.headers["ETag"]))
    assert turn["localisation"]["language"] == "ur" and turn["step"] == "occupation"


def test_a_slow_model_is_overtaken_by_the_backup(monkeypatch):
    from haqmera.assistant import onboarding_voice

    monkeypatch.setattr(onboarding_voice, "_BACKUP_DELAY_SECONDS", 0.01)

    async def slow():
        await asyncio.sleep(5)
        return "slow"

    async def fast():
        return "fast"

    async def failing():
        raise RuntimeError("busy")

    assert asyncio.run(onboarding_voice._first_success(slow, fast)) == "fast"
    assert asyncio.run(onboarding_voice._first_success(failing, fast)) == "fast"
    assert asyncio.run(onboarding_voice._first_success(fast, None)) == "fast"
    with pytest.raises(RuntimeError):
        asyncio.run(onboarding_voice._first_success(failing, failing))


def test_a_clear_cloud_transcript_answers_without_waiting_for_a_slow_gemini(worker, app_client, gemini, monkeypatch):
    _, _, settings = app_client
    monkeypatch.setattr(settings, "google_cloud_project", "test-project")

    async def recognize(*_):
        return 200, {"results": [{"alternatives": [{"transcript": "My name is Amna Noor"}]}]}

    async def slow_understanding(*_):
        await asyncio.sleep(30)

    monkeypatch.setattr(SpeechToText, "_recognize", recognize)
    monkeypatch.setattr(onboarding_voice.OnboardingVoice, "_understand", slow_understanding)
    advance(worker, "name", "en")
    started = time.monotonic()
    turn = data(upload(worker))
    assert time.monotonic() - started < 2
    assert turn["heard"] == "My name is Amna Noor" and turn["understood"] == {"name": "Amna Noor"}
    assert turn["step"] == "occupation"


def test_a_language_name_is_not_taken_as_a_name():
    from haqmera.assistant.parsing import parse_name

    for word in ("اردو", "Punjabi", "پنجابی", "English"):
        assert parse_name(word) == (None, "not_understood")
    assert parse_name("محمد بلال باجوہ")[0] == "محمد بلال باجوہ"


@pytest.mark.parametrize(
    ("heard", "step"),
    [
        ("No, my city is Multan.", "district"),
        ("نہیں، میری دیہاڑی پندرہ سو ہے", "wage"),
        ("نئیں، میرا ناں علی اے", "name"),
        ("غلط ہے، میرے کام کے گھنٹے دس ہیں", "hours"),
        ("no, my employer is Ahmed", "employer"),
        ("نہیں، میں ترکھان ہوں، کام بدلیں", "occupation"),
        ("جی ہاں، سب درست ہے", None),
        ("no", None),
    ],
)
def test_review_correction_names_the_field(heard, step):
    from haqmera.assistant.onboarding_voice import review_correction

    found = review_correction(heard)
    assert (found.value if found else None) == step


def test_earlier_wage_is_changed_from_a_later_question(worker, gemini):
    advance(worker, "hours", "ur")
    gemini.replies.append(reply("نہیں، میری دیہاڑی روزانہ پندرہ سو روپے ہے", intent="unclear"))
    turn = data(upload(worker))
    assert turn["error"] is None and turn["step"] == "hours"
    assert turn["understood"] == {"wage": {"amount": "1500", "period": "daily"}}
    assert worker.get(STATUS)["step"] == "hours"


def test_go_back_reopens_the_previous_question(worker, gemini):
    advance(worker, "hours", "ur")
    gemini.replies.append(reply("پچھلا سوال دوبارہ پوچھیں", intent="unclear"))
    turn = data(upload(worker))
    assert turn["error"] is None and turn["step"] == "wage"


def test_next_question_skips_an_optional_question(worker, gemini):
    advance(worker, "weekly_holidays", "ur")
    gemini.replies.append(reply("اگلے سوال پر چلیں", "next"))
    turn = data(upload(worker))
    assert turn["step"] == "employer" and turn["error"] is None


def test_a_negative_answer_to_the_open_question_is_not_a_correction(worker, gemini):
    advance(worker, "weekly_holidays", "ur")
    gemini.replies.append(reply("کوئی چھٹی نہیں", "none"))
    turn = data(upload(worker))
    assert turn["step"] == "employer" and turn["error"] is None


def test_earlier_change_from_the_cloud_transcript(worker, app_client, gemini, monkeypatch):
    _, _, settings = app_client
    monkeypatch.setattr(settings, "google_cloud_project", "test-project")

    async def recognize(*_):
        return 200, {"results": [{"alternatives": [{"transcript": "میری دیہاڑی غلط ہے، ڈیلی بارہ سو ہے"}]}]}

    async def slow_understanding(*_):
        await asyncio.sleep(30)

    monkeypatch.setattr(SpeechToText, "_recognize", recognize)
    monkeypatch.setattr(onboarding_voice.OnboardingVoice, "_understand", slow_understanding)
    advance(worker, "payment_schedule", "ur")
    turn = data(upload(worker))
    assert turn["step"] == "payment_schedule"
    assert turn["understood"] == {"wage": {"amount": "1200", "period": "daily"}}


@pytest.mark.parametrize(
    "text",
    ["میری ڈیلی بارہ سو روپے ہے", "ایک دن کے بارہ سو روپے", "یومیہ 1200", "ہر دن کے 1200", "one day 1200 rupees"],
)
def test_spoken_daily_words_set_a_daily_wage_even_for_a_monthly_job(text):
    from haqmera.assistant.parsing import parse_wage

    assert parse_wage(None, text, "monthly_salary") == ({"amount": "1200", "period": "daily"}, None)
