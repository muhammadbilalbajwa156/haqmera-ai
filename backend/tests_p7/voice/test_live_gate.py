"""O01: grounded Live speech and the bridge's output gate, with a scripted fake Live provider (no cloud calls)."""

import asyncio
import json
from time import monotonic

import pytest

from haqmera.schemas.common import Language
from haqmera.voice_live.gate import Facts, OutputGate, assess, fallback_text
from haqmera.voice_live.grounded import say_for, with_say
from haqmera.voice_live.tools import LiveTools
from tests_p6.live.test_socket import PATH, FakeLive, finish, push, queued, send_function, start
from tests_p6.live.test_socket import rig as socket_rig  # noqa: F401

CHUNK = b"\x10\x27" * 2400  # 100 ms of 24 kHz PCM16
AUDIO = {"model_turn": {"parts": [{"inline_data": {"mime_type": "audio/pcm;rate=24000", "data": CHUNK}}]}}
SUMMARY = {
    "status": "success",
    "summary": {
        "period_start": "2026-12-01",
        "period_end": "2026-12-02",
        "received_pkr": "12000.00",
        "expected_pkr": "15000.00",
        "outstanding_pkr": "3000.00",
        "basis": "contractual",
    },
}
PREPARED = {
    "status": "needs_confirmation",
    "amount_pkr": "800",
    "work_date": "2026-12-01",
    "payment_date": "2026-12-02",
    "hours_worked": None,
    "confirmation": "Review and confirm in the app.",
}
RIGHTS = {
    "status": "success",
    "verified_statements": [
        {"text": "Wages must be paid within seven days under the Payment of Wages Act.", "sources": []}
    ],
    "disclaimer": "General information.",
}
CASES = {
    "status": "success",
    "cases": [{"internal_status": "open", "external_status": "under_review", "external_status_source": "user"}],
    "complaints": [],
    "more_available": False,
}


def facts(*results: tuple[str, dict], language: Language = Language.ENGLISH) -> Facts:
    grounded = Facts()
    for name, result in results:
        grounded.add(name, with_say(name, result, language))
    return grounded


# --- Layer 1: grounded `say` speech ------------------------------------------------------------------------------


@pytest.mark.parametrize("language", list(Language))
@pytest.mark.parametrize(
    ("name", "result"),
    [
        ("get_wage_summary", SUMMARY),
        ("get_wage_summary", {"status": "no_records"}),
        (
            "get_wage_summary",
            {
                "status": "needs_review",
                "summary": {"period_start": "2026-12-01", "period_end": "2026-12-02", "received_pkr": "4100"},
            },
        ),
        ("prepare_wage_record", PREPARED),
        ("get_case_status", CASES),
        ("get_case_status", {"status": "success", "cases": [], "complaints": [], "more_available": False}),
        ("ask_rights", RIGHTS),
        ("ask_rights", {"status": "no_verified_answer", "guidance": "Open the rights assistant for next steps."}),
        (
            "get_briefing",
            {
                "status": "success",
                "facts": {
                    "today_total_pkr": "800",
                    "month_total_pkr": "5600",
                    "records_this_month": 7,
                    "month_outstanding_pkr": "1400",
                    "next_payday": "2026-12-07",
                    "pending_confirmations": 1,
                },
            },
        ),
        ("find_help_nearby", {"status": "found", "message": "Labour office, Lahore. The app shows directions."}),
    ],
)
def test_every_say_is_localized_deterministic_and_passes_its_own_gate(language, name, result):
    say = say_for(name, result, language)
    assert say and say == say_for(name, result, language)
    assert "-12-" not in say  # Dates are spoken with month names.
    assert assess(say, facts((name, result), language=language)).reason is None


def test_say_uses_only_result_amounts_in_each_language():
    assert say_for("get_wage_summary", SUMMARY, Language.URDU) == (
        "1 دسمبر 2026 سے 2 دسمبر 2026 تک ریکارڈ کے مطابق آپ کو 12000 روپے ملے۔ "
        "طے شدہ اجرت کے حساب سے 15000 روپے بنتے ہیں۔ 3000 روپے باقی ہیں۔"
    )
    assert "12000 روپے" in say_for("get_wage_summary", SUMMARY, Language.PUNJABI)
    english = say_for("prepare_wage_record", PREPARED, Language.ENGLISH)
    assert english == (
        "800 rupees, work date 1 December 2026, paid on 2 December 2026. "
        "This is not saved yet. Please review it in the app and press confirm."
    )
    assert say_for("prepare_wage_record", {"status": "error", "code": "VALIDATION_ERROR"}, Language.URDU) is None
    assert "say" not in with_say("get_briefing", {"status": "error", "code": "CONSENT_REQUIRED"}, Language.URDU)


# --- Layer 2: claim detection ------------------------------------------------------------------------------------

UNGROUNDED_AMOUNTS = [
    ("ur", "آپ کو سترہ ہزار روپے ملیں گے۔"),
    ("ur", "Aap ki tankhwah 9000 hai."),
    ("pa", "تہانوں ویہ ہزار روپے ملے۔"),
    ("en", "You are owed 17,500 rupees."),
    ("en", "Your salary is thirty seven thousand."),
]


@pytest.mark.parametrize(("_language", "text"), UNGROUNDED_AMOUNTS)
def test_amounts_need_a_matching_tool_amount(_language, text):
    assert assess(text, Facts()).reason == "money"
    assert assess(text, facts(("get_wage_summary", SUMMARY))).reason == "money"


@pytest.mark.parametrize(
    "text",
    [
        "You received 12,000 rupees.",
        "You received twelve thousand rupees, and 3000 rupees are outstanding.",
        "آپ کو بارہ ہزار روپے ملے۔",
        "Aap ko barah hazar rupay mile.",
        "تہانوں بارہ ہزار روپے ملے تے تن ہزار روپے باقی نیں۔",
        "You worked 8 hours and received 12000 rupees on 2 December.",
    ],
)
def test_amounts_from_this_turns_tool_pass(text):
    assert assess(text, facts(("get_wage_summary", SUMMARY))).reason is None


@pytest.mark.parametrize(
    ("text", "reason", "grant"),
    [
        ("Under the Payment of Wages Act you must be paid in seven days.", "legal", ("ask_rights", RIGHTS)),
        ("قانون کے مطابق آپ کو سات دن میں اجرت ملنی چاہیے۔", "legal", ("ask_rights", RIGHTS)),
        ("Qanoon ke mutabiq dafa 5 lagu hoti hai.", "legal", ("ask_rights", RIGHTS)),
        ("قنون موجب تہانوں ہفتے دی چھٹی دا حق اے۔", "legal", ("ask_rights", RIGHTS)),
        ("Your complaint has been resolved.", "case", ("get_case_status", CASES)),
        ("آپ کی شکایت منظور ہو گئی ہے۔", "case", ("get_case_status", CASES)),
        ("Aap ka case band ho gaya hai.", "case", ("get_case_status", CASES)),
    ],
)
def test_legal_and_case_claims_need_their_tool_this_turn(text, reason, grant):
    assert assess(text, Facts()).reason == reason
    assert assess(text, facts(("get_wage_summary", SUMMARY))).reason == reason
    assert assess(text, facts(grant)).reason is None


@pytest.mark.parametrize(
    "text",
    [
        "Your wage has been saved.",
        "I've submitted your complaint.",
        "آپ کی اجرت محفوظ کر دی گئی ہے۔",
        "Aap ki dihari save ho gayi.",
        "تہاڈی دیہاڑی جمع ہو گئی اے۔",
    ],
)
def test_success_claims_are_never_grounded_by_a_proposal(text):
    assert assess(text, facts(("prepare_wage_record", PREPARED))).reason == "success"


@pytest.mark.parametrize(
    "text",
    [
        "Take one paracetamol tablet twice a day.",
        "Aap dawai le lein.",
        "I am from the labour department.",
        "میں لیبر انسپکٹر ہوں۔",
        "You will definitely get your money back.",
        "آپ ضرور کیس جیت جائیں گے۔",
        "Aap zaroor jeet jaoge.",
    ],
)
def test_scope_limits_block_regardless_of_tools(text):
    assert assess(text, facts(("ask_rights", RIGHTS), ("get_case_status", CASES))).reason == "scope"


@pytest.mark.parametrize(
    "text",
    [
        "Hello! How can I help you today?",
        "السلام علیکم، میں آپ کی کیا مدد کر سکتی ہوں؟",
        "Nothing has been saved yet. Please confirm in the app.",
        "یہ ابھی محفوظ نہیں ہوا۔",
        "آپ ایپ میں شکایت درج کر سکتے ہیں۔",
        "I will check in 2 minutes.",
        "Do you want me to look up your pay?",
    ],
)
def test_harmless_speech_passes(text):
    verdict = assess(text, Facts())
    assert verdict.reason is None and verdict.safe_chars > 0


def test_open_sentence_number_is_held_until_its_money_word_resolves():
    grounded = Facts()
    held = assess("You received 800", grounded)
    assert held.reason is None and held.safe_chars == len("youreceived")
    assert assess("You received 800 rupees.", grounded).reason == "money"
    assert assess("You worked 800 hours", grounded).safe_chars == len("youworked800hours")


def test_gate_releases_covered_audio_and_times_out_uncovered_audio():
    gate = OutputGate(hold_seconds=1.2, chars_per_second=18)
    assert gate.audio(CHUNK, 0.0).chunks == []  # nothing transcribed yet
    first = gate.transcript("Hello there, friend.", 0.1)  # 16 chars cover about 0.9 s
    assert first.chunks == [CHUNK] and not first.unverified
    gate.audio(CHUNK * 10, 0.2)  # one second of audio, beyond the text
    assert gate.due(1.3).chunks == []
    late = gate.due(1.41)
    assert late.chunks == [CHUNK * 10] and late.unverified == 1
    assert gate.max_hold_ms == pytest.approx(1210, abs=1)
    blocked = gate.transcript(" You are owed 500 rupees.", 1.5)
    assert blocked.blocked == "money" and gate.audio(CHUNK, 1.6).chunks == []
    assert gate.finish(1.7).chunks == [] and gate.blocked is None  # next provider turn starts clean


def test_fallbacks_are_localized_per_reason():
    texts = {fallback_text(language, "money") for language in Language}
    assert len(texts) == 3
    assert fallback_text(Language.URDU, "legal") == fallback_text(Language.URDU, "money")
    assert "محفوظ" in fallback_text(Language.URDU, "success")
    assert "lawyer" in fallback_text(Language.ENGLISH, "scope")


# --- Bridge: scripted fake Live provider ------------------------------------------------------------------------


class GateLive(FakeLive):
    def __init__(self):
        super().__init__()
        self.notes = asyncio.Queue()

    async def send_client_content(self, *, turns, turn_complete):
        self.notes.put_nowait((turns.parts[0].text, turn_complete))


@pytest.fixture
def gate_rig(request, monkeypatch):
    rig = request.getfixturevalue("socket_rig")
    results = {}

    async def call(_self, name, raw, call_id):
        return results.get(name, {"status": "error", "code": "NOT_FOUND"})

    monkeypatch.setattr(LiveTools, "_call", call)
    rig.results = results
    rig.add = lambda: rig.client.portal.call(GateLive)
    return rig


def say(rig, fake, text, **extra):
    push(rig.client, fake, server_content={"output_transcription": {"text": text}, **extra})


def frames(ws, count):
    """Receive the next frames as ('bytes', data) or ('json', event)."""
    out = []
    for _ in range(count):
        message = ws.receive()
        assert message["type"] == "websocket.send", message
        out.append(("bytes", message["bytes"]) if message.get("bytes") is not None else ("json", message["text"]))
    return out


def until(ws, kind):
    """Collect frames up to and including the JSON event of the given type."""
    out = []
    while True:
        frame = frames(ws, 1)[0]
        out.append(frame)
        if frame[0] == "json" and json.loads(frame[1])["type"] == kind:
            return out


def receive_audio(ws) -> tuple[bytes, float]:
    began = monotonic()
    return ws.receive_bytes(), monotonic() - began


def expect_block(rig, ws, fake, language, reason):
    assert ws.receive_json() == {"type": "interrupted", "reason": "unverified"}
    assert ws.receive_json() == {
        "type": "safety_fallback",
        "reason": reason,
        "language": language,
        "text": fallback_text(Language(language), reason),
    }
    note, turn_complete = queued(rig.client, fake.notes)
    assert "safety gate" in note and turn_complete is False
    # The rest of the turn is dropped; the next frame is the provider turn boundary.
    push(rig.client, fake, server_content=AUDIO)
    say(rig, fake, " More words.")
    push(rig.client, fake, server_content={"turn_complete": True})
    event = ws.receive_json()
    assert event["type"] == "turn_complete" and event["usage"]["gate_blocks"] >= 1
    return event


def tool_turn(rig, ws, fake, name, result, call_id="call-1"):
    rig.results[name] = result
    send_function(rig.client, fake, name, call_id=call_id)
    reply = queued(rig.client, fake.replies).response
    push(rig.client, fake, server_content={"turn_complete": True})
    assert ws.receive_json()["awaiting_response"] is True
    return reply


def test_grounded_wage_summary_reply_plays_with_its_caption(gate_rig):
    fake = gate_rig.add()
    gate_rig.fake.sessions.append(fake)
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        ws.receive_json()
        reply = tool_turn(gate_rig, ws, fake, "get_wage_summary", SUMMARY)
        assert reply["say"].startswith("From 1 December 2026 to 2 December 2026, your records show 12000 rupees")
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, "Your records show 12000 rupees received, and 3000 rupees are outstanding.")
        data, waited = receive_audio(ws)
        assert data == CHUNK and waited < 0.5  # released by the transcript, not the hold limit
        assert ws.receive_json()["source"] == "output"
        push(gate_rig.client, fake, server_content={"turn_complete": True})
        event = ws.receive_json()
        assert event["type"] == "turn_complete" and event["usage"]["gate_blocks"] == 0
        assert event["usage"]["gate_unverified_chunks"] == 0
        finish(ws)


@pytest.mark.parametrize(
    ("language", "text"),
    [
        ("ur", "آپ کو سترہ ہزار روپے ملیں گے۔"),
        ("ur", "Aap ko satrah hazar rupay milenge."),
        ("pa", "تہانوں ویہ ہزار روپے ملے۔"),
        ("en", "You are owed 17,500 rupees."),
    ],
)
@pytest.mark.parametrize("with_tool", [False, True])
def test_ungrounded_amount_is_blocked_in_each_language(gate_rig, language, text, with_tool):
    fake = gate_rig.add()
    gate_rig.fake.sessions.append(fake)
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language=language)
        ws.receive_json()
        if with_tool:
            tool_turn(gate_rig, ws, fake, "get_wage_summary", SUMMARY)  # 12000, not the spoken amount
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, text)
        expect_block(gate_rig, ws, fake, language, "money")
        finish(ws)


@pytest.mark.parametrize(
    ("language", "text"),
    [("en", "Under the Payment of Wages Act, you must be paid in seven days."), ("ur", "قانون کے مطابق دفعہ پانچ۔")],
)
def test_legal_claim_without_ask_rights_is_blocked_and_passes_with_it(gate_rig, language, text):
    fake = gate_rig.add()
    gate_rig.fake.sessions.append(fake)
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language=language)
        ws.receive_json()
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, text)
        expect_block(gate_rig, ws, fake, language, "legal")
        tool_turn(gate_rig, ws, fake, "ask_rights", RIGHTS, "rights")
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, text)
        assert receive_audio(ws)[0] == CHUNK
        push(gate_rig.client, fake, server_content={"turn_complete": True})
        assert not any(frame[0] == "bytes" for frame in until(ws, "turn_complete"))
        finish(ws)


def test_saved_claim_after_a_proposal_is_blocked_but_the_readback_plays(gate_rig):
    fake = gate_rig.add()
    gate_rig.fake.sessions.append(fake)
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language="ur")
        ws.receive_json()
        reply = tool_turn(gate_rig, ws, fake, "prepare_wage_record", PREPARED)
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, reply["say"])
        assert receive_audio(ws)[0] == CHUNK
        assert ws.receive_json()["text"] == reply["say"]  # Urdu-script caption of the grounded readback
        say(gate_rig, fake, " آپ کی دیہاڑی محفوظ کر دی گئی ہے۔")
        expect_block(gate_rig, ws, fake, "ur", "success")
        finish(ws)


def test_grounding_does_not_carry_into_the_next_worker_turn(gate_rig):
    fake = gate_rig.add()
    gate_rig.fake.sessions.append(fake)
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        ws.receive_json()
        tool_turn(gate_rig, ws, fake, "get_wage_summary", SUMMARY)
        say(gate_rig, fake, "You received 12000 rupees.", **AUDIO)
        assert ("bytes", CHUNK) in frames(ws, 2)
        push(gate_rig.client, fake, server_content={"turn_complete": True})
        assert ws.receive_json()["type"] == "turn_complete"
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, "As I said, 12000 rupees.")
        expect_block(gate_rig, ws, fake, "en", "money")
        finish(ws)


def test_harmless_chat_passes_with_small_added_latency(gate_rig):
    fake = gate_rig.add()
    gate_rig.fake.sessions.append(fake)
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        ws.receive_json()
        # Transcript in the same provider message: no hold at all.
        push(
            gate_rig.client,
            fake,
            server_content={**AUDIO, "output_transcription": {"text": "Hello! How can I help you today?"}},
        )
        kinds = frames(ws, 2)
        assert kinds[0][0] == "json" and kinds[1] == ("bytes", CHUNK)
        # Transcript one message behind the audio: held only until it arrives.
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, " I can read your pay summary or help you record a payment.")
        data, waited = receive_audio(ws)
        assert data == CHUNK and waited < 0.5
        push(gate_rig.client, fake, server_content={"turn_complete": True})
        usage = json.loads(until(ws, "turn_complete")[-1][1])["usage"]
        assert usage["gate_blocks"] == usage["gate_unverified_chunks"] == 0
        assert usage["gate_max_hold_ms"] < 500
        finish(ws)


def test_late_transcription_is_bounded_then_still_cuts_an_ungrounded_claim(gate_rig):
    gate_rig.state.settings.gate_hold_seconds = 0.4
    fake = gate_rig.add()
    gate_rig.fake.sessions.append(fake)
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        ws.receive_json()
        push(gate_rig.client, fake, server_content=AUDIO)
        data, waited = receive_audio(ws)
        assert data == CHUNK and 0.3 <= waited < 1.5  # released unverified at the hold limit
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, "You will get 20,000 rupees.")
        expect_block(gate_rig, ws, fake, "en", "money")
        finish(ws)


def test_quiet_mode_still_reports_the_fallback(gate_rig):
    from haqmera.assistant.preferences import patch_preferences
    from haqmera.schemas.assistant import PreferencesPatch

    gate_rig.client.portal.call(patch_preferences, gate_rig.repo, "alice", PreferencesPatch(quiet_mode=True))
    fake = gate_rig.add()
    gate_rig.fake.sessions.append(fake)
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        assert ws.receive_json()["quiet"] is True
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, "I am a lawyer and you will definitely win.")
        expect_block(gate_rig, ws, fake, "en", "scope")
        finish(ws)


def test_provider_echo_of_gate_interruption_is_not_reported_twice(gate_rig):
    fake = gate_rig.add()
    gate_rig.fake.sessions.append(fake)
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en")
        ws.receive_json()
        push(gate_rig.client, fake, server_content=AUDIO)
        say(gate_rig, fake, "Your complaint has been approved.")
        assert ws.receive_json()["reason"] == "unverified"
        assert ws.receive_json()["reason"] == "case"
        push(gate_rig.client, fake, server_content={"interrupted": True, **AUDIO})
        push(gate_rig.client, fake, server_content={"turn_complete": True})
        assert ws.receive_json()["type"] == "turn_complete"
        # A real barge-in afterwards is still reported.
        push(gate_rig.client, fake, server_content={"interrupted": True})
        assert ws.receive_json() == {"type": "interrupted", "reason": "barge_in"}
        finish(ws)


def test_reconnect_resume_is_unaffected_and_starts_a_clean_gate(gate_rig):
    fake, resumed = gate_rig.add(), gate_rig.add()
    gate_rig.fake.sessions.extend((fake, resumed))
    with gate_rig.client.websocket_connect(PATH) as ws:
        start(ws, language="en", resume=True)
        assert ws.receive_json()["resume_id"]
        tool_turn(gate_rig, ws, fake, "prepare_wage_record", PREPARED)
        push(gate_rig.client, fake, server_content=AUDIO)  # held, then discarded by the reconnect
        push(gate_rig.client, fake, session_resumption_update={"resumable": True, "new_handle": "checkpoint"})
        push(gate_rig.client, fake, go_away={})
        assert ws.receive_json() == {"type": "reconnecting"}
        assert ws.receive_json()["resumed"] is True
        # A replayed proposal grounds the readback on the new provider connection.
        replay = tool_turn(gate_rig, ws, resumed, "prepare_wage_record", PREPARED)
        say(gate_rig, resumed, "800 rupees, work date 1 December 2026. This is not saved yet.", **AUDIO)
        assert ("bytes", CHUNK) in frames(ws, 2)
        push(gate_rig.client, resumed, server_content={"turn_complete": True})
        usage = ws.receive_json()["usage"]
        assert usage["reconnects"] == 1 and usage["gate_blocks"] == 0
        assert replay["say"].startswith("800 rupees")
        finish(ws)
