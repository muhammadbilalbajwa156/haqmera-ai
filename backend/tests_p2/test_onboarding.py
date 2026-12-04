from datetime import timedelta
from types import SimpleNamespace

import pytest
from httpx import ConnectError

from evaluations.phase2.http import (
    ONBOARDING_CONSENTS,
    WAGE_CONSENT,
    assert_error,
    make_client,
    settings_for,
    worker_for,
)
from haqmera.config import Settings
from haqmera.core.localization import for_speech
from haqmera.models.errors import ModelQuotaExhausted, ModelUnavailable
from haqmera.models.genai_client import GenAIClient
from haqmera.schemas.common import pakistan_today

from .support import ANSWER, CONFIRM, START, STATUS, STRUCTURED, reach_review

PAKISTANI_SCRIPT = range(0x0600, 0x0700)

READBACKS = {
    "ur": ("فیکٹری ورکر", "جی، آپ کی طے شدہ اجرت روزانہ 1,200 روپے ہے۔", "آپ کی پروفائل مکمل ہو گئی ہے۔"),
    "ur-roman": (
        "Factory worker",
        "Ji, aap ki tay shuda ujrat rozana 1,200 rupay hai.",
        "Aap ki profile mukammal ho gayi hai.",
    ),
    "pa": ("فیکٹری ورکر", "جی، تہاڈی طے شدہ مزدوری روز 1,200 روپے اے۔", "تہاڈا پروفائل پورا ہو گیا اے۔"),
    "en": ("Factory worker", "Got it. Your agreed pay is Rs 1,200 per day.", "your profile is all set."),
}


def assert_spoken_readback(turn):
    acknowledgement = turn["acknowledgement"]
    assert acknowledgement and acknowledgement not in turn["question"]
    assert turn["speak_text"] == for_speech(f"{acknowledgement} {turn['question']}")


def test_default_rate_limit_allows_onboarding_and_first_diary_entry(monkeypatch):
    monkeypatch.delenv("RATE_LIMIT_PER_MINUTE", raising=False)
    settings = Settings(_env_file=None, **settings_for("mock").model_dump(exclude={"rate_limit_per_minute"}))
    client, _ = make_client(settings)
    client.app.state.services.limiter.clock = lambda: 0.0

    with client:
        worker = worker_for(client, "first-run-worker", settings)
        assert_error(worker.request("GET", "/profile"), 404, "NOT_FOUND")
        worker.get("/employment")
        worker.get("/preferences")
        worker.get(STATUS)
        worker.send("POST", "/assistant/greeting", {"event": "app_open"})
        reach_review(worker)
        worker.send("POST", CONFIRM, {"approved": True, "consents": {**ONBOARDING_CONSENTS, WAGE_CONSENT: True}})
        worker.get("/profile")
        (job,) = worker.get("/employment")
        worker.get("/preferences")
        worker.send("POST", "/assistant/greeting", {"event": "foreground"})
        worker.get("/assistant/tour")
        worker.send("POST", "/assistant/tour/progress", {"action": "skip"})

        today = pakistan_today()
        for start in (today.replace(day=1), today):
            worker.get("/wages/analysis", params={"start": start.isoformat(), "end": today.isoformat()})
        worker.get(f"/employment/{job['employment_id']}/terms")
        for path in ("/diary/records", "/wages", "/alerts", "/cases"):
            worker.get(path, params={"limit": 5})

        receipt = worker.send(
            "POST",
            "/diary/records",
            {"kind": "payment", "amount_pkr": "1234.50", "payment_date": today.isoformat()},
            status=201,
            headers={"Idempotency-Key": "first-diary-payment"},
        )
        assert receipt["amount_pkr"] == "1234.50"


@pytest.mark.parametrize(
    ("language", "answers", "name_question", "name_label", "name", "direction"),
    [
        pytest.param(
            "اردو",
            [
                "میرا نام ثنا بی بی ہے",
                "فیکٹری",
                "پنجاب",
                "لاہور",
                "دیہاڑی",
                "آج",
                "۱۲۰۰ روزانہ",
                "آٹھ گھنٹے",
                "ہفتہ وار",
                "اتوار",
                "نور فیکٹری",
            ],
            "آپ کا نام کیا ہے؟",
            "نام",
            "ثنا بی بی",
            "rtl",
            id="urdu",
        ),
        pytest.param(
            "Urdu",
            [
                "Mera naam Sana Bibi hai",
                "factory",
                "Punjab",
                "Lahore",
                "rozana",
                "aaj",
                "1200 rozana",
                "8 ghante",
                "haftay",
                "itwaar",
                "Noor Mill",
            ],
            "Aap ka naam kya hai?",
            "Naam",
            "Sana Bibi",
            "ltr",
            id="roman-urdu",
        ),
        pytest.param(
            "English",
            [
                "My name is Sana Bibi",
                "factory",
                "Punjab",
                "Lahore",
                "daily wage",
                "today",
                "1200 per day",
                "8 hours",
                "weekly",
                "Sunday",
                "Noor Mill",
            ],
            "What is your name?",
            "Name",
            "Sana Bibi",
            "ltr",
            id="english",
        ),
        pytest.param(
            "پنجابی",
            [
                "ناں ثنا بی بی اے",
                "فیکٹری",
                "پنجاب",
                "لاہور",
                "دہاڑی",
                "اج",
                "۱۲۰۰ دیہاڑی",
                "۸ گھنٹے",
                "ہفتے",
                "ایتوار",
                "نور فیکٹری",
            ],
            "تہاڈا ناں کی اے؟",
            "ناں",
            "ثنا بی بی",
            "rtl",
            id="shahmukhi",
        ),
        pytest.param(
            "Punjabi",
            [
                "Naam Sana Bibi ae",
                "factory da kam",
                "Panjab",
                "Lahore vich",
                "dihari",
                "aaj",
                "1200 dihari",
                "8 ghante",
                "haftay",
                "itwaar",
                "Noor Mill",
            ],
            "تہاڈا ناں کی اے؟",
            "ناں",
            "Sana Bibi",
            "rtl",
            id="roman-punjabi",
        ),
        pytest.param(
            "پنجابی",
            [
                "My name is ثنا بی بی",
                "میں factory میں کام کرتی ہوں",
                "Punjab",
                "لاہور",
                "daily wage",
                "آج",
                "Rs 1200 روزانہ",
                "8 گھنٹے",
                "weekly",
                "Sunday",
                "Noor فیکٹری",
            ],
            "تہاڈا ناں کی اے؟",
            "ناں",
            "ثنا بی بی",
            "rtl",
            id="mixed",
        ),
    ],
)
def test_one_question_at_a_time_through_review_and_confirmation(
    worker, fake_llm, language, answers, name_question, name_label, name, direction
):
    if language == "Urdu":
        # Script can be selected before onboarding, without selecting the language.
        worker.send("PATCH", "/preferences", {"script": "roman"})
    today = pakistan_today()
    initial = worker.send("POST", START, {})
    assert initial["step"] == "language"
    assert initial["answered"] == 0 and initial["total"] == 11
    assert initial["input_kind"] == "choice" and initial["model_calls"] == 0
    assert initial["acknowledgement"] is None and initial["speak_text"] == for_speech(initial["question"])
    turn = worker.send("POST", ANSWER, {"text": language})
    expected_language = {"English": "en", "اردو": "ur", "Urdu": "ur"}.get(language, "pa")
    occupation_label, wage_readback, completed_readback = READBACKS[
        "ur-roman" if language == "Urdu" else expected_language
    ]
    assert turn["question"] == name_question
    assert turn["localisation"]["language"] == expected_language
    assert turn["localisation"]["direction"] == direction
    assert turn["localisation"]["script"] == ("roman" if language == "Urdu" else "native")
    steps = [step for step, _ in STRUCTURED]
    for index, (step, answer) in enumerate(zip(steps, answers, strict=True)):
        assert turn["step"] == step
        assert turn["status"] == "in_progress"
        assert turn["answered"] == index and turn["total"] == 11
        assert turn["optional"] == (step in {"weekly_holidays", "employer"})
        assert_spoken_readback(turn)
        if expected_language == "pa":
            assert any(ord(character) in PAKISTANI_SCRIPT for character in turn["question"])
        turn = worker.send("POST", ANSWER, {"text": answer})
        assert turn["error"] is None
        assert turn["model_calls"] == 0
        if step == "name":
            assert name in turn["acknowledgement"]
        elif step == "occupation":
            assert occupation_label in turn["acknowledgement"]
        elif step == "wage":
            assert turn["acknowledgement"] == wage_readback
            assert turn["speak_text"].startswith(for_speech(wage_readback))
        elif step == "start_date":
            assert turn["understood"][step] == {"date": today.isoformat(), "approximate": False}
    assert turn["step"] == "review" and turn["input_kind"] == "confirm"
    assert turn["speak_text"].startswith(for_speech(turn["acknowledgement"]))
    assert for_speech(turn["question"]) in turn["speak_text"]
    assert name in turn["speak_text"]
    assert turn["status"] == "awaiting_confirmation" and turn["answered"] == 11
    assert len(turn["summary"]) == 11
    assert turn["summary"][name_label] == name
    assert any(str(value).startswith("1,200") for value in turn["summary"].values())
    completed = worker.send("POST", CONFIRM, {"approved": True, "consents": ONBOARDING_CONSENTS})
    assert completed["status"] == "completed"
    assert_spoken_readback(completed)
    assert name in completed["acknowledgement"] and completed["acknowledgement"].endswith(completed_readback)
    assert worker.get("/profile")["display_name"] == name
    (employment,) = worker.get("/employment")
    assert employment["district"] == "Lahore" and employment["weekly_holidays"] == ["sunday"]
    assert employment["start_date"] == today.isoformat()
    assert worker.get("/preferences")["preferences"]["language"] == expected_language
    assert not fake_llm.calls


@pytest.mark.parametrize(
    ("language", "script", "skip_readback"),
    [
        ("ur", "native", "ٹھیک ہے، یہ سوال چھوڑ دیا۔"),
        ("ur", "roman", "Theek hai, yeh sawal chhor diya."),
        ("pa", "native", "ٹھیک اے، ایہہ سوال چھڈ دِتا اے۔"),
        ("en", "native", "All right, we'll skip this question."),
    ],
)
def test_optional_skip_and_invalid_answer_readbacks(worker, fake_llm, language, script, skip_readback):
    worker.send("PATCH", "/preferences", {"script": script})
    worker.send("POST", START, {"language": language})
    invalid = worker.send("POST", ANSWER, {"value": "Sana 99"})
    assert invalid["error"] and invalid["acknowledgement"] is None
    assert invalid["speak_text"] == for_speech(invalid["question"])
    skipped = worker.send("POST", ANSWER, {"step": "weekly_holidays", "skip": True})
    assert skipped["error"] is None and skipped["acknowledgement"] == skip_readback
    assert_spoken_readback(skipped)
    assert worker.get(STATUS)["acknowledgement"] is None
    assert not fake_llm.calls


def test_volunteered_answers_correction_resume_and_restart(worker, fake_llm):
    worker.send("POST", START, {"language": "ur"})
    worker.send("POST", ANSWER, {"text": "Mera naam Nida hai"})
    worker.send("POST", ANSWER, {"text": "darzi"})
    turn = worker.send("POST", ANSWER, {"text": "Lahore"})
    assert turn["answered"] == 4 and turn["step"] == "employment_type"
    assert turn["understood"] == {"province": "punjab", "district": "Lahore"}
    assert "لاہور، پنجاب" in turn["acknowledgement"]
    turn = worker.send("POST", ANSWER, {"text": "1200 rozana"})
    assert turn["answered"] == 6 and turn["step"] == "start_date"
    assert turn["understood"] == {"employment_type": "daily_wage", "wage": {"amount": "1200", "period": "daily"}}
    status = worker.get(STATUS)
    assert status["step"] == "start_date" and status["summary"] == turn["summary"]
    assert worker.send("POST", START, {"language": "en"}) == status
    corrected = worker.send("POST", ANSWER, {"step": "name", "text": "Nida Noor"})
    assert corrected["step"] == "start_date" and corrected["answered"] == 6
    assert corrected["summary"]["نام"] == "Nida Noor"
    restarted = worker.send("POST", START, {"restart": True, "language": "en"})
    assert restarted["step"] == "name" and restarted["answered"] == 0 and not restarted["summary"]
    assert worker.get(STATUS) == restarted
    assert not fake_llm.calls


@pytest.mark.parametrize(
    ("step", "body", "message"),
    [
        ("name", {"skip": True}, "ایس سوال دا جواب دینا ضروری اے۔"),
        ("name", {"text": "0300-0000000"}, "فون نمبر یا قومی شناختی کارڈ نمبر نہ دسو"),
        ("name", {"text": "00000-0000000-0"}, "فون نمبر یا قومی شناختی کارڈ نمبر نہ دسو"),
        ("employer", {"text": "Mill 0300-0000000"}, "فون نمبر یا قومی شناختی کارڈ نمبر نہ دسو"),
        ("employer", {"text": "00000-0000000-0"}, "فون نمبر یا قومی شناختی کارڈ نمبر نہ دسو"),
        ("start_date", None, "ایہہ تاریخ ہجے آئی نئیں۔"),
        ("hours", {"value": 25}, "سمجھ نئیں سکیا۔"),
    ],
)
def test_invalid_answer_keeps_step_and_localises_error(worker, fake_llm, step, body, message):
    turn = worker.send("POST", START, {"language": "pa"})
    for prior, valid in STRUCTURED:
        if prior == step:
            break
        turn = worker.send("POST", ANSWER, valid)
    assert turn["step"] == step
    if body is None:
        body = {"value": (pakistan_today() + timedelta(days=1)).isoformat()}
    rejected = worker.send("POST", ANSWER, body)
    assert rejected["step"] == step and rejected["answered"] == turn["answered"]
    assert rejected["summary"] == turn["summary"] and not rejected["understood"]
    assert message in rejected["error"] and rejected["question"].startswith(rejected["error"])
    assert rejected["acknowledgement"] is None
    assert not fake_llm.calls


def test_review_requires_consent_and_approval_and_saves_only_once(worker):
    preferences_before = worker.get("/preferences")["preferences"]
    review = reach_review(worker)
    assert review["answered"] == review["total"] == 11
    assert len(review["summary"]) == 9
    assert_error(worker.request("GET", "/profile"), 404, "NOT_FOUND")
    assert worker.get("/employment") == []
    assert worker.get("/preferences")["preferences"]["language"] == preferences_before["language"] == "ur"
    assert worker.get("/preferences")["preferences"]["language_confirmed"] is False
    assert_error(worker.request("POST", CONFIRM, json={"approved": True}), 403, "CONSENT_REQUIRED")
    assert_error(worker.request("GET", "/profile"), 404, "NOT_FOUND")
    editing = worker.send("POST", CONFIRM, {"approved": False})
    assert editing["step"] == "name" and editing["status"] == "in_progress"
    assert editing["summary"] == review["summary"]
    review = worker.send("POST", ANSWER, {"step": "name", "value": "Amna Ali"})
    assert review["acknowledgement"] == "Thank you, Amna Ali. I've noted your name."
    approved = worker.send("POST", CONFIRM, {"approved": True, "consents": ONBOARDING_CONSENTS})
    assert approved["status"] == "completed" and approved["summary"] == review["summary"]
    profile = worker.get("/profile")
    employment = worker.get("/employment")
    preferences = worker.get("/preferences")
    categories = {"categories": ["confirmed_facts", "recent_activity"]}
    memory = worker.get("/assistant/memory", params=categories)
    assert profile["onboarding_completed"] is True and profile["display_name"] == "Amna Ali"
    assert profile["consents"] == ONBOARDING_CONSENTS
    assert profile["employment"]["agreed_rate_pkr"] == "1200.5"
    (record,) = employment
    assert record["is_primary"] is True and record["source"] == "onboarding"
    assert record["weekly_holidays"] is None and record["employer_name"] is None
    assert preferences["preferences"]["language"] == "en"
    assert preferences["preferences"]["language_confirmed"] is True
    assert worker.send("POST", CONFIRM, {"approved": True}) == approved
    assert worker.get("/profile") == profile
    assert worker.get("/employment") == employment
    assert worker.get("/preferences") == preferences
    assert worker.get("/assistant/memory", params=categories) == memory


@pytest.mark.parametrize("correction", [False, True])
def test_fallback_is_one_call_and_model_corrections_are_explicit(worker, fake_llm, correction):
    worker.send("POST", START, {"language": "en"})
    worker.send("POST", ANSWER, {"text": "Sana Ali"})
    worker.send("POST", ANSWER, {"text": "factory"})
    statement = "I worked in Sindh before but now I work in Punjab."
    if correction:
        statement = "Please correct my name to Sana Noor. " + statement
    fake_llm.replies.append({"province": "Punjab", "name": "Sana Noor", "corrections": ["name"] if correction else []})
    turn = worker.send("POST", ANSWER, {"text": statement})
    assert turn["step"] == "district" and turn["error"] is None
    assert turn["model_calls"] == len(fake_llm.calls) == 1
    assert turn["acknowledgement"] == "Got it. You work in Punjab."
    assert turn["summary"]["Name"] == ("Sana Noor" if correction else "Sana Ali")
    assert (turn["understood"].get("name") == "Sana Noor") is correction
    (call,) = fake_llm.calls
    assert call.tier == "lightweight"
    assert statement in call.untrusted_input and statement not in call.system_instruction


@pytest.mark.parametrize("failure", [ModelQuotaExhausted, ModelUnavailable])
def test_model_failure_leaves_a_localised_retry(worker, fake_llm, failure):
    worker.send("POST", START, {"language": "pa"})
    worker.send("POST", ANSWER, {"text": "Sana Ali"})
    worker.send("POST", ANSWER, {"text": "factory"})
    fake_llm.replies.append(failure())
    retry = worker.send("POST", ANSWER, {"text": "Sindh te Punjab vichon hun mera ilaqa kehra?"})
    assert retry["step"] == "province" and retry["answered"] == 2
    assert "سمجھ نئیں سکی" in retry["error"]
    assert retry["model_calls"] == len(fake_llm.calls) == 1
    recovered = worker.send("POST", ANSWER, {"text": "Lahore"})
    assert recovered["step"] == "employment_type" and recovered["model_calls"] == 0


def test_explicit_consent_denial_cannot_leave_a_saved_job(worker):
    worker.send("PATCH", "/profile/consents", {"consents": ONBOARDING_CONSENTS})
    reach_review(worker)
    rejected = worker.request(
        "POST", CONFIRM, json={"approved": True, "consents": {**ONBOARDING_CONSENTS, "store_employment_details": False}}
    )
    assert_error(rejected, 403, "CONSENT_REQUIRED")
    assert not worker.get("/profile")["onboarding_completed"]
    assert worker.get("/employment") == [], "rejected confirmation persisted an employment record"


def test_wage_that_exceeds_employment_limit_is_rejected_during_the_answer(worker):
    worker.send("POST", START, {"language": "en"})
    for step, body in STRUCTURED:
        if step == "wage":
            break
        worker.send("POST", ANSWER, body)
    turn = worker.send("POST", ANSWER, {"value": {"amount": "10000001", "period": "daily"}})
    assert turn["step"] == "wage" and turn["error"], "out-of-range wage advanced the draft without a validation error"
    assert not turn["understood"]


def test_transient_provider_failure_still_respects_one_attempt_per_answer(worker, app_client, monkeypatch):
    _, _, settings = app_client
    model = GenAIClient(settings, lambda *_: None)
    transport_calls = 0

    async def fail_once_per_attempt(**_):
        nonlocal transport_calls
        transport_calls += 1
        raise ConnectError("synthetic connection error")

    fake_sdk = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=fail_once_per_attempt)))
    monkeypatch.setattr(model, "_sdk", fake_sdk)
    monkeypatch.setattr("haqmera.api.assistant._llm", lambda _: model)
    worker.send("POST", START, {"language": "en"})
    worker.send("POST", ANSWER, {"value": "Sana Ali"})
    worker.send("POST", ANSWER, {"value": "factory_worker"})
    retry = worker.send("POST", ANSWER, {"text": "I worked in Sindh before but now I work in Punjab."})
    assert retry["step"] == "province" and "didn't understand" in retry["error"]
    assert retry["model_calls"] == transport_calls == 1
