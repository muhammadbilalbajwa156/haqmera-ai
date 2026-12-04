"""Voice API, provider validation, limits and crash/replay invariants."""

import asyncio
import base64
import logging
import os
from datetime import timedelta
from uuid import uuid4

import httpx
import pytest
from google.cloud.firestore_v1 import AsyncClient
from pydantic import ValidationError

from evaluations.phase6.mock import (
    PREFIX,
    build_app,
    new_session,
    response_data,
    seed_worker,
    send_decision,
    send_message,
    wav,
)
from haqmera.assistant.speech import TextToSpeech
from haqmera.runtime.errors import Conflict
from haqmera.schemas.assistant import AssistantVoice, EmploymentProfile
from haqmera.schemas.common import Language, utcnow
from haqmera.storage.firestore import FirestoreRepository
from haqmera.voice.audio import AudioTooLarge, AudioTooLong, InvalidAudio, UnsupportedAudio, duration_ms
from haqmera.voice.confirm import decision
from haqmera.voice.preferences import VoicePreferencesPatch
from haqmera.voice.sessions import SessionStore
from haqmera.voice.settings import VoiceSettings
from haqmera.voice.tts import speakable

VOICE = PREFIX + "/voice"
WAGE = {"action": "DAILY_WAGE_RECORD", "action_payload": {"amount_received_pkr": "800", "work_date": "today"}}
_ATTACHMENT = ("voice.wav", wav(), "audio/wav")


@pytest.fixture
async def app():
    state = build_app()
    await seed_worker(state.repo)
    return state


@pytest.fixture
async def opened(app):
    async with app.client() as client:
        yield client, await new_session(client)


async def test_auth_required_for_all_voice_routes(app):
    async with app.client() as client:
        client.headers.clear()
        for method, route in (
            ("POST", "session"),
            ("POST", "transcribe"),
            ("POST", "message"),
            ("POST", "synthesize"),
            ("POST", "interrupt"),
            ("POST", "end"),
            ("POST", "confirm-action"),
            ("GET", "preferences"),
            ("PATCH", "preferences"),
            ("GET", "greeting"),
        ):
            assert (await client.request(method, f"{VOICE}/{route}", json={})).status_code == 401


async def test_resume_language_with_fixed_expiry(opened):
    client, sid = opened

    def load(language):
        return client.post(f"{VOICE}/session", json={"session_id": sid, "language": language})

    first = response_data(await load(None))
    switched = response_data(await load("pa"))
    assert switched["language"] == "pa" and switched["expires_at"] == first["expires_at"]
    assert switched["limits"]["audio_seconds"] == 30


async def test_base_session_cannot_be_promoted_by_guessing(opened):
    client, _ = opened
    ordinary = response_data(await client.post(f"{PREFIX}/sessions"), 201)
    assert (await client.post(f"{VOICE}/session", json={"session_id": ordinary["session_id"]})).status_code == 404


async def test_expiry_blocks_paid_dispatch(opened, app, monkeypatch):
    client, sid = opened
    runtime = app.app.state.voice_runtime

    def age(session):
        session.expires_at = utcnow() - timedelta(seconds=1)

    await runtime.sessions.update("voice-worker", sid, age)

    async def should_not_run(*_args):
        pytest.fail("Expired session dispatched speech")

    monkeypatch.setattr(runtime.stt, "_recognize", should_not_run)
    result = await client.post(
        f"{VOICE}/transcribe",
        data={"session_id": sid},
        files={"audio": _ATTACHMENT},
    )
    assert result.status_code == 404


async def test_interrupt_of_older_response_does_not_stop_new_reply(opened):
    client, sid = opened
    first = await send_message(client, sid, action="GENERAL_HELP")
    second = await send_message(client, sid, action="GENERAL_HELP", utterance_id="second")
    result = response_data(
        await client.post(
            f"{VOICE}/interrupt",
            json={
                "session_id": sid,
                "response_id": first["response_id"],
            },
        )
    )
    assert not result["interrupted"] and result["reply_id"] == second["response_id"]


async def test_same_message_key_different_prompt_is_conflict(opened):
    client, sid = opened
    await send_message(client, sid, action="GENERAL_HELP")
    reply = await client.post(
        f"{VOICE}/message",
        json={
            "session_id": sid,
            "utterance_id": "turn-one",
            "action": "COMPLAINT_TRACKING",
        },
    )
    assert reply.status_code == 409 and reply.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


async def test_unconsented_conversation_is_not_stored_or_logged(opened, app, caplog):
    client, sid = opened
    private = "private phone 0300-0000000"
    with caplog.at_level(logging.INFO):
        await send_message(client, sid, transcript=private, action="GENERAL_HELP")
    assert private not in caplog.text
    raw = await app.repo.get_session("voice-worker", sid)
    assert private not in repr(raw) and "history_messages" not in raw


async def test_voice_source_and_audio_message_accounted_once(opened, app, monkeypatch):
    client, sid = opened
    runtime = app.app.state.voice_runtime
    calls = []
    from haqmera.api import agent as agent_api

    original = agent_api._message

    async def wrapped(request, principal, body, ctx):
        calls.append(body)
        return await original(request, principal, body, ctx)

    async def recognized(*_args):
        return 200, {
            "results": [{"languageCode": "en-IN", "alternatives": [{"transcript": "English", "confidence": 0.9}]}],
            "metadata": {"totalBilledDuration": "1s"},
        }

    monkeypatch.setattr(agent_api, "_message", wrapped)
    monkeypatch.setattr(runtime.stt, "_recognize", recognized)
    payload = {"session_id": sid, "utterance_id": "audio-message"}
    one = response_data(await client.post(f"{VOICE}/message", data=payload, files={"audio": _ATTACHMENT}))
    two = response_data(await client.post(f"{VOICE}/message", data=payload, files={"audio": _ATTACHMENT}))
    assert one["response_id"] == two["response_id"]
    assert len(calls) == 1 and calls[0].source.value == "voice_transcript"
    assert len(calls[0].client_operation_id) == 64
    assert one["transcription"]["text"] == "English"
    assert one["assistant"]["execution"]["model_calls"] == 0
    info = response_data(await client.post(f"{VOICE}/session", json={"session_id": sid}))
    assert info["usage"]["stt_audio_ms"] == 200
    assert info["usage"]["stt_billed_seconds"] == 1
    assert info["usage"]["speech_calls"] == 1


async def test_lost_cache_still_surfaces_owned_pending_and_replays_approval(opened, app):
    client, sid = opened
    turn = await send_message(client, sid, **WAGE)
    pending_id = turn["pending_confirmation"]["confirmation_id"]
    app.app.state.voice_runtime.cache.clear("voice-worker", sid)
    retry = await client.post(f"{VOICE}/message", json={"session_id": sid, "utterance_id": "turn-one", **WAGE})
    assert retry.status_code == 409
    state = response_data(await client.post(f"{VOICE}/session", json={"session_id": sid}))
    assert state["pending_confirmation"]["confirmation_id"] == pending_id
    assert state["confirmation_readback"] == turn["confirmation_readback"]
    assert state["review_flags"] == turn["review_flags"]
    first = await send_decision(client, sid, pending_id)
    app.app.state.voice_runtime.cache.clear("voice-worker", sid)
    again = await send_decision(client, sid, pending_id)
    assert first["assistant"] == again["assistant"] and len(await app.repo.list_wage_entries("voice-worker")) == 1


async def test_primary_employer_change_requires_a_fresh_review(opened, app):
    client, sid = opened
    job = EmploymentProfile(
        user_id="voice-worker", employment_id="job-primary", employer_name="Example Workshop", is_primary=True
    )
    await app.repo.put_doc(job.user_id, "employment", job.employment_id, job.model_dump(mode="json"))
    turn = await send_message(client, sid, **WAGE)
    assert job.employer_name in turn["confirmation_readback"]
    pending_id = turn["pending_confirmation"]["confirmation_id"]
    updated = job.model_copy(update={"employer_name": "Example Factory", "version": 1})
    await app.repo.put_doc(job.user_id, "employment", job.employment_id, updated.model_dump(mode="json"))

    resumed = response_data(await client.post(f"{VOICE}/session", json={"session_id": sid}))
    assert resumed["pending_requires_job"]
    assert updated.employer_name in resumed["confirmation_readback"]
    assert "select_employer" in resumed["review_flags"]
    assert (await send_decision(client, sid, pending_id))["status"] == "select_employer"
    assert not await app.repo.list_wage_entries(job.user_id)


async def test_spoken_language_selection_applies_to_new_sessions_and_preferences(opened):
    client, sid = opened
    response_data(await client.patch(f"{VOICE}/preferences", json={"language": "ur"}))
    turn = await send_message(client, sid, transcript="English")
    pending = turn["pending_confirmation"]
    result = await send_decision(client, sid, pending["confirmation_id"], "yes")
    assert result["assistant"]["execution"]["model_calls"] == 0
    assert response_data(await client.get(f"{VOICE}/preferences"))["preferences"]["language"] == "en"
    assert response_data(await client.post(f"{VOICE}/session", json={}))["language"] == "en"


async def test_places_and_library_follow_confirmed_spoken_language(opened, monkeypatch):
    monkeypatch.setenv("LEGAL_LIBRARY_ENABLED", "false")
    monkeypatch.setenv("PLACES_TEXT_SEARCH_ENABLED", "false")
    client, sid = opened
    response_data(await client.patch(f"{VOICE}/preferences", json={"language": "ur", "script": "roman"}))
    turn = await send_message(client, sid, transcript="English")
    assert (await send_decision(client, sid, turn["pending_confirmation"]["confirmation_id"]))["status"] == "resolved"
    places = response_data(await client.get(f"{PREFIX}/places/help-nearby"))
    library = response_data(await client.post(f"{PREFIX}/rights/library/search", json={"query": "wage period"}))
    assert places["language"] == library["language"] == "en"


async def test_confirmation_requires_current_pending(opened, app):
    client, sid = opened
    first = await send_message(client, sid, **WAGE)
    second = await send_message(client, sid, utterance_id="new-turn", **WAGE)
    old = first["pending_confirmation"]["confirmation_id"]
    assert second["pending_confirmation"]["confirmation_id"] != old
    denied = await client.post(
        f"{VOICE}/confirm-action",
        json={
            "session_id": sid,
            "confirmation_id": old,
            "transcript": "yes",
            "utterance_id": "stale",
        },
    )
    assert denied.status_code == 404 and not await app.repo.list_wage_entries("voice-worker")


async def test_operation_limit_reserves_one_approval_for_the_current_proposal(opened, app):
    client, sid = opened
    app.app.state.voice_runtime.settings.max_operations = 4
    for index in range(3):
        await send_message(client, sid, action="GENERAL_HELP", utterance_id=f"question-{index}")
    turn = await send_message(client, sid, **WAGE)
    blocked = await client.post(
        f"{VOICE}/message", json={"session_id": sid, "utterance_id": "over-limit", "action": "GENERAL_HELP"}
    )
    assert blocked.status_code == 429
    confirmation_id = turn["pending_confirmation"]["confirmation_id"]
    first = await send_decision(client, sid, confirmation_id)
    replay = await send_decision(client, sid, confirmation_id)
    assert first["status"] == replay["status"] == "resolved"
    assert len(await app.repo.list_wage_entries("voice-worker")) == 1


async def test_confirmation_rejects_cross_session_and_cross_worker(opened, app):
    client, sid = opened
    turn = await send_message(client, sid, **WAGE)
    pending = turn["pending_confirmation"]["confirmation_id"]
    other_sid = await new_session(client)
    body = {"session_id": other_sid, "confirmation_id": pending, "transcript": "yes", "utterance_id": "approve"}
    assert (await client.post(f"{VOICE}/confirm-action", json=body)).status_code == 404
    async with app.client("different-worker") as other:
        assert (await other.post(f"{VOICE}/confirm-action", json=body | {"session_id": sid})).status_code == 404
    assert not await app.repo.list_wage_entries("voice-worker")


async def test_end_then_repeated_call_and_confirm(opened, app):
    client, sid = opened
    turn = await send_message(client, sid, **WAGE)
    for _ in range(2):
        assert response_data(await client.post(f"{VOICE}/end", json={"session_id": sid}))["ended"]
    result = await client.post(
        f"{VOICE}/confirm-action",
        json={
            "session_id": sid,
            "confirmation_id": turn["pending_confirmation"]["confirmation_id"],
            "transcript": "yes",
            "utterance_id": "end-approval",
        },
    )
    assert result.status_code == 404 and not await app.repo.list_wage_entries("voice-worker")


async def test_transcript_low_confidence_cannot_approve(opened, app):
    client, sid = opened
    turn = await send_message(client, sid, **WAGE)
    pending = turn["pending_confirmation"]["confirmation_id"]
    noisy = await send_decision(client, sid, pending, confidence=0.45)
    assert noisy["status"] == "ask_again"
    assert not await app.repo.list_wage_entries("voice-worker")
    correct = await send_decision(client, sid, pending, confidence=0.96)
    assert correct["status"] == "resolved"


async def test_retryable_provider_failures_keep_same_utterance_retryable(opened, app, monkeypatch):
    client, sid = opened
    runtime = app.app.state.voice_runtime
    statuses = iter((503, 200))

    async def recognize(*_args):
        return next(statuses), {"metadata": {"totalBilledDuration": "1s"}, "results": []}

    monkeypatch.setattr(runtime.stt, "_recognize", recognize)
    data = {"session_id": sid, "utterance_id": "same"}
    first = response_data(await client.post(f"{VOICE}/transcribe", data=data, files={"audio": _ATTACHMENT}))
    second = response_data(await client.post(f"{VOICE}/transcribe", data=data, files={"audio": _ATTACHMENT}))
    assert first["error"] == "MODEL_UNAVAILABLE" and second["status"] == "no_speech"
    info = response_data(await client.post(f"{VOICE}/session", json={"session_id": sid}))
    assert info["usage"]["speech_failures"] == 1 and info["usage"]["unpriced_calls"] == 1


@pytest.mark.parametrize("status", [403, 503, 200])
async def test_voice_message_recognition_errors_offer_localized_recovery(opened, app, monkeypatch, status):
    client, sid = opened
    stt = app.app.state.voice_runtime.stt
    await client.patch(f"{VOICE}/preferences", json={"language": "ur", "script": "roman"})
    wrong_script = {"results": [{"alternatives": [{"transcript": "आज मजदूरी मिली"}]}]}
    replies = iter(((status, wrong_script), (200, {"results": []})))

    async def recognize(*_args):
        return next(replies)

    monkeypatch.setattr(stt, "_recognize", recognize)
    fields = {"session_id": sid, "utterance_id": "recognition", "language_hint": "ur"}
    first = response_data(await client.post(f"{VOICE}/message", data=fields, files={"audio": _ATTACHMENT}))
    assert first["status"] == "text_only" and first["retryable"]
    assert first["text"].startswith("Awaz ko tehreer") and not first["transcription"]["text"]
    assert first["assistant"] is None and not first["speakable"]["first"]
    second = response_data(await client.post(f"{VOICE}/message", data=fields, files={"audio": _ATTACHMENT}))
    assert second["status"] == "no_speech" and not second["retryable"]
    assert second["text"].startswith("Awaz saaf sunai")


async def _unused_provider(*_args, **_kwargs):
    pytest.fail("Provider must never be dispatched")


@pytest.mark.parametrize(
    ("ctype", "data", "status"),
    [("text/plain", b"test", 415), ("audio/webm", b"fake webm", 422), ("audio/wav", b"", 422)],
)
async def test_invalid_audio_rejected_before_provider(opened, app, monkeypatch, ctype, data, status):
    client, sid = opened
    monkeypatch.setattr(app.app.state.voice_runtime.stt, "_recognize", _unused_provider)
    result = await client.post(
        f"{VOICE}/transcribe",
        data={"session_id": sid},
        files={"audio": ("upload", data, ctype)},
    )
    assert result.status_code == status and result.json()["error"]["code"] == "VALIDATION_ERROR"


async def test_multipart_duplicate_input_rejected(opened):
    client, sid = opened
    result = await client.post(
        f"{VOICE}/transcribe",
        files=[
            ("audio", _ATTACHMENT),
            ("session_id", (None, sid)),
            ("session_id", (None, sid)),
        ],
    )
    assert result.status_code == 422


async def test_voice_budget_denies_paid_work_but_button_stays_available(monkeypatch):
    app = build_app(request_cost_limit_usd=0)
    async with app.client() as client:
        sid = await new_session(client)
        monkeypatch.setattr(app.app.state.voice_runtime.stt, "_recognize", _unused_provider)
        result = await client.post(f"{VOICE}/transcribe", data={"session_id": sid}, files={"audio": _ATTACHMENT})
        assert result.status_code == 429 and result.json()["error"]["code"] == "BUDGET_EXCEEDED"
        button = await send_message(client, sid, action="GENERAL_HELP")
        assert button["assistant"]["execution"]["model_calls"] == 0


async def test_voice_rate_limit_enforced_separately(opened, app, monkeypatch):
    client, sid = opened
    runtime = app.app.state.voice_runtime
    from haqmera.runtime.rate_limit import TokenBucketLimiter

    monkeypatch.setattr(runtime, "limiter", TokenBucketLimiter(1))
    await send_message(client, sid, action="GENERAL_HELP")
    response = await client.post(
        f"{VOICE}/message",
        json={
            "session_id": sid,
            "utterance_id": "another",
            "action": "GENERAL_HELP",
        },
    )
    assert response.status_code == 429 and response.json()["error"]["code"] == "RATE_LIMITED"
    raw = await runtime.sessions.get("voice-worker", sid)
    assert raw.cost_committed_usd == 0


async def test_interrupt_during_dispatch_blocks_only_audio(opened, app, monkeypatch):
    client, sid = opened
    from haqmera.api import agent as agent_api

    original = agent_api._message
    started, resume = asyncio.Event(), asyncio.Event()

    async def blocked(*args):
        started.set()
        await resume.wait()
        return await original(*args)

    monkeypatch.setattr(agent_api, "_message", blocked)
    operation = asyncio.create_task(send_message(client, sid, **WAGE))
    try:
        async with asyncio.timeout(3):
            await started.wait()
        stop = response_data(await client.post(f"{VOICE}/interrupt", json={"session_id": sid}))
        assert stop["interrupted"]
    finally:
        resume.set()
    turn = await operation
    assert turn["interrupted"] and turn["pending_confirmation"]
    assert not await app.repo.list_wage_entries("voice-worker")


async def test_end_during_dispatch_does_not_cache_late_transcript(opened, app, monkeypatch):
    client, sid = opened
    runtime = app.app.state.voice_runtime
    started, release = asyncio.Event(), asyncio.Event()

    async def recognize(*args):
        started.set()
        await release.wait()
        return 200, {
            "results": [{"alternatives": [{"transcript": "Example late transcript", "confidence": 0.9}]}],
            "metadata": {"totalBilledDuration": "1s"},
        }

    monkeypatch.setattr(runtime.stt, "_recognize", recognize)
    transcribe = asyncio.create_task(
        client.post(
            f"{VOICE}/transcribe",
            data={"session_id": sid, "utterance_id": "late"},
            files={"audio": _ATTACHMENT},
        )
    )
    try:
        async with asyncio.timeout(3):
            await started.wait()
        result = response_data(await client.post(f"{VOICE}/end", json={"session_id": sid}))
        assert result["ended"]
    finally:
        release.set()
    late_reply = await transcribe
    assert late_reply.status_code == 404
    assert "Example late transcript" not in late_reply.text
    assert not runtime.cache._entries


async def test_scoped_tts_cache_preserves_rate_and_user_boundaries(monkeypatch):
    requests = []
    # Three structurally valid MPEG-2 layer III frames at 24 kHz and 32kbps.
    encoded = base64.b64encode((b"\xff\xf3\x44\xc4" + b"\0" * 92) * 3).decode()

    def dispatch(request):
        import json

        requests.append(json.loads(request.content))
        return httpx.Response(200, json={"audioContent": encoded})

    client_type = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client_type(transport=httpx.MockTransport(dispatch), **kw))
    provider = TextToSpeech("voice-test")

    async def adc():
        return {}

    monkeypatch.setattr(provider, "authorization_headers", adc)
    args = ("Test copy.", Language.ENGLISH, AssistantVoice.FEMALE)

    async def speak(scope, rate):
        return await provider.synthesize(
            *args, cacheable=True, allow_experimental=False, cache_scope=scope, speaking_rate=rate
        )

    first = await speak("session-one", 0.8)
    repeat = await speak("session-one", 0.8)
    changed_rate = await speak("session-one", 1.2)
    different_worker = await speak("session-two", 0.8)
    assert not first.cached and repeat.cached and repeat.estimated_cost_usd == 0
    assert not (changed_rate.cached or different_worker.cached)
    assert [item["audioConfig"]["speakingRate"] for item in requests] == [0.8, 1.2, 0.8]


async def test_voice_cache_evicts_the_least_recent_clip_and_respects_its_ttl(monkeypatch):
    from collections import OrderedDict

    from haqmera.assistant import speech

    time = 0
    monkeypatch.setattr(speech, "monotonic", lambda: time)
    monkeypatch.setattr(speech, "_SCOPED_CACHE", OrderedDict())
    monkeypatch.setattr(speech, "_SCOPED_CACHE_MAX", 2)
    response = {"audioContent": "YXVkaW8="}
    client_type = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=response))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: client_type(transport=transport, **kw))
    provider = TextToSpeech("voice-test")

    async def adc():
        return {}

    monkeypatch.setattr(provider, "authorization_headers", adc)

    async def speak(text):
        clip = await provider.synthesize(
            text,
            Language.ENGLISH,
            AssistantVoice.MALE,
            cacheable=True,
            allow_experimental=False,
            cache_scope="lru-test",
        )
        return clip.cached

    assert not await speak("First.")
    time += 20
    assert not await speak("Second.")
    assert await speak("First.")
    assert not await speak("Third.")
    assert await speak("First.")
    assert not await speak("Second.")
    assert await speak("First.")
    time += speech._SCOPED_CACHE_SECONDS - 20
    assert not await speak("First.")


@pytest.mark.parametrize(
    ("text", "score", "expected"),
    [
        ("yes!", None, True),
        ("yes.", 0.8, True),
        ("جی ہاں۔", 0.9, True),
        ("ہاں مگر", 0.99, None),
        ("نئیں", None, False),
        ("No, yes", None, None),
        ("no?", 0.99, None),
    ],
)
def test_confirmation_accepts_only_complete_unambiguous_phrases(text, score, expected):
    assert decision(text, score) is expected


@pytest.mark.parametrize(
    "limits,expected",
    [
        ({"max_bytes": 8000, "max_seconds": 2}, AudioTooLarge),
        ({"max_bytes": 50000, "max_seconds": 1}, AudioTooLong),
    ],
)
def test_recording_limits_are_measured_before_dispatch(limits, expected):
    with pytest.raises(expected):
        duration_ms(wav(1.5), "audio/wav", **limits)


def test_pcm_validation_rejects_truncation_and_spoofed_type():
    with pytest.raises(InvalidAudio):
        duration_ms(wav()[:-1], "audio/wav", max_bytes=20000, max_seconds=1)
    with pytest.raises(UnsupportedAudio):
        duration_ms(wav(), "video/mp4", max_bytes=20000, max_seconds=1)


def test_chunks_keep_money_and_dates_and_limit_first_sentence():
    result = speakable("Rs 1,500.25 due 2026-12-01. " + "Long detail " * 50)
    assert result.first == "1500.25 rupees due 1 December 2026."
    assert all(len(chunk) <= 240 for chunk in result.more)


@pytest.mark.parametrize("body", [{"speaking_rate": 0.5}, {"speaking_rate": 1.3}, {"autoplay": "possibly"}])
def test_voice_preferences_validation(body):
    with pytest.raises(ValidationError):
        VoicePreferencesPatch.model_validate(body)


async def test_firestore_atomic_utterance_claim_and_usage():
    endpoint = os.getenv("FIRESTORE_EMULATOR_HOST", "")
    if not endpoint.startswith(("127.0.0.1:", "localhost:")):
        pytest.skip("Use a loopback Firestore emulator.")
    repo = FirestoreRepository(AsyncClient(project="demo-haqmera-voice"))
    worker = f"voice-test-{uuid4().hex}"
    first = SessionStore(repo, VoiceSettings())
    second = SessionStore(repo, VoiceSettings())
    value = await first.create(worker, Language.URDU)
    starts = await asyncio.gather(
        *[
            store.begin(worker, value.session_id, "same", "fingerprint", lease_seconds=5, upper_cost=0.01)
            for store in (first, second)
        ],
        return_exceptions=True,
    )
    successes = [item for item in starts if isinstance(item, tuple)]
    assert len(successes) == 1
    assert sum(isinstance(item, Conflict) for item in starts) == 1
    attempt, _ = successes[0]
    state = await second.finish(worker, value.session_id, "same", attempt, completed=True, actual_cost=0.003)
    assert state.cost_committed_usd == pytest.approx(0.003)
    again = await second.begin(worker, value.session_id, "same", "fingerprint", lease_seconds=5, upper_cost=0.01)
    assert again == (None, 0)


async def test_generic_approval_cannot_bypass_the_voice_route(opened):
    """A turn-based voice proposal approves only through /voice/confirm-action (Phase 1-7 audit O02)."""
    client, sid = opened
    pending = (await send_message(client, sid, **WAGE))["pending_confirmation"]
    generic = await client.post(
        f"{PREFIX}/agent/confirm",
        headers={"Idempotency-Key": uuid4().hex},
        json={"session_id": sid, "confirmation_id": pending["confirmation_id"], "approved": True},
    )
    assert generic.status_code == 404
    response_data(await client.post(f"{VOICE}/end", json={"session_id": sid}))
    after_end = await client.post(
        f"{PREFIX}/agent/confirm",
        headers={"Idempotency-Key": uuid4().hex},
        json={"session_id": sid, "confirmation_id": pending["confirmation_id"], "approved": True},
    )
    assert after_end.status_code == 404
