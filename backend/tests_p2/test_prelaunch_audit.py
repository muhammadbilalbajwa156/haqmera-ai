import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest

from evaluations.phase2.greeting_checks import Case, greeting, wage
from evaluations.phase2.http import ONBOARDING_CONSENTS, assert_error
from haqmera.assistant.greeting import GreetingService
from haqmera.assistant.onboarding import OnboardingService
from haqmera.core.interfaces import Principal
from haqmera.core.orchestrator import build_core
from haqmera.runtime.errors import Conflict, Unavailable
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.schemas.assistant import GreetingRequest, OnboardingRespondRequest
from haqmera.schemas.common import pakistan_today
from haqmera.schemas.domain import ProfilePatch

from .support import ANSWER, CONFIRM, START, STATUS, reach_review
from .test_greeting import seed_for


def test_explicit_language_action_updates_settings_and_preserves_other_preferences(worker):
    worker.send("PATCH", "/preferences", {"language": "en", "quiet_mode": True})
    session = worker.send("POST", "/sessions", {}, status=201)
    answer = worker.send(
        "POST",
        "/agent/message",
        {
            "session_id": session["session_id"],
            "action": "LANGUAGE_SELECTION",
            "action_payload": {"language": "pa", "script": "roman"},
        },
    )
    assert answer["execution"]["model_calls"] == 0 and answer["pending_confirmation"] is None
    view = worker.get("/preferences")
    assert view["preferences"]["quiet_mode"] is True
    assert (view["preferences"]["language"], view["preferences"]["script"], view["localisation"]["direction"]) == (
        "pa",
        "native",
        "rtl",
    )
    worker.send("PATCH", "/preferences", {"text_size": "extra_large"})
    assert worker.get("/profile")["preferred_language"] == "pa"


def test_quiet_mode_blocks_legacy_synthesis_before_provider(worker, monkeypatch):
    synthesize = AsyncMock()
    monkeypatch.setattr("haqmera.api.assistant._TTS", None)
    monkeypatch.setattr("haqmera.assistant.speech.TextToSpeech.synthesize", synthesize)
    worker.send("PATCH", "/preferences", {"quiet_mode": True})
    for source in ("greeting", "tour_step", "onboarding_question"):
        response = worker.request("POST", "/assistant/speech", json={"source": source, "index": 0})
        assert_error(response, 403, "FORBIDDEN")
    synthesize.assert_not_awaited()


def test_tour_points_to_shipped_rights_complaint_and_nearby_help(worker):
    worker.send("PATCH", "/preferences", {"language": "en"})
    tour = worker.get("/assistant/tour")
    steps = {step["key"]: step for step in tour["steps"]}
    assert steps["rights"]["action"]["action"] == "rights"
    assert "verified source" in steps["rights"]["text"]
    assert steps["complaint"]["action"]["action"] == "complaint"
    assert "submit it yourself" in steps["complaint"]["text"]
    assert steps["help"]["action"]["action"] == "help_centres"
    assert "directions where available" in steps["help"]["text"]


def test_legacy_speech_enforces_request_cost_limit(worker, app_client, monkeypatch):
    _, _, settings = app_client
    monkeypatch.setattr(settings, "request_cost_limit_usd", 0.000000001)
    synthesize = AsyncMock()
    monkeypatch.setattr("haqmera.assistant.speech.TextToSpeech.synthesize", synthesize)
    response = worker.request("POST", "/assistant/speech", json={"source": "tour_step", "index": 0})
    assert_error(response, 429, "BUDGET_EXCEEDED")
    synthesize.assert_not_awaited()


def test_failed_speech_does_not_use_daily_greeting(app_client, worker, monkeypatch):
    seed_for(app_client, worker, Case(pakistan_today(), (), (), None))
    monkeypatch.setattr("haqmera.api.assistant._TTS", None)
    monkeypatch.setattr("haqmera.assistant.speech.TextToSpeech.synthesize", AsyncMock(side_effect=Unavailable()))
    response = worker.request("POST", "/assistant/speech", json={"source": "greeting"})
    assert_error(response, 503, "STORAGE_UNAVAILABLE")
    assert greeting(worker)["speak"] is True


def test_truncated_briefing_does_not_publish_partial_money_totals(app_client, worker):
    today = pakistan_today()
    entries = tuple(wage(worker.uid, index, today, "20") for index in range(63))
    seed_for(app_client, worker, Case(today, entries, (), Decimal("1900")))
    result = greeting(worker)
    assert not {"today_total", "month_total", "month_shortfall"}.intersection(f["key"] for f in result["facts"])
    assert "Open your diary to see all your payments." in result["text"]


def test_concurrent_foreground_greetings_reserve_one_playback(app_client, worker, monkeypatch):
    client, repo, _ = app_client
    seed_for(app_client, worker, Case(pakistan_today(), (), (), None))
    original = GreetingService._briefing
    principal = Principal(worker.uid, "dev")

    async def run():
        barrier = asyncio.Barrier(2)

        async def brief(service, *args, **kwargs):
            result = await original(service, *args, **kwargs)
            await asyncio.wait_for(barrier.wait(), 3)
            return result

        monkeypatch.setattr(GreetingService, "_briefing", brief)
        service = GreetingService(repo)
        return await asyncio.gather(
            service.greet(principal, GreetingRequest(event="app_open")),
            service.greet(principal, GreetingRequest(event="foreground")),
        )

    results = client.portal.call(run)
    assert sorted(r.reason for r in results) == ["frequency", "ok"]
    assert sum(r.speak for r in results) == 1


def test_duplicate_greeting_does_not_extend_the_playback_window(app_client, worker, monkeypatch):
    clock = datetime(2026, 12, 2, 5, tzinfo=UTC)
    monkeypatch.setattr("haqmera.assistant.greeting.utcnow", lambda: clock)
    seed_for(app_client, worker, Case(pakistan_today(), (), (), None))
    worker.send("PATCH", "/preferences", {"greeting_frequency": "every_open"})
    assert greeting(worker)["speak"]
    clock += timedelta(minutes=9)
    assert greeting(worker)["reason"] == "duplicate"
    clock += timedelta(minutes=1)
    assert greeting(worker)["speak"]


def test_onboarding_stale_review_cannot_approve_another_draft(worker):
    reach_review(worker)
    reviewed = worker.request("GET", STATUS).headers["ETag"]
    edit = worker.request("POST", ANSWER, headers={"If-Match": reviewed}, json={"step": "name", "value": "Amna Ali"})
    latest = edit.headers["ETag"]
    assert latest != reviewed
    approval = {"approved": True, "consents": ONBOARDING_CONSENTS}
    response = worker.request("POST", CONFIRM, headers={"If-Match": reviewed}, json=approval)
    assert_error(response, 409, "CONFLICT")
    assert worker.get("/employment") == []
    approved = worker.request("POST", CONFIRM, headers={"If-Match": latest}, json=approval)
    assert approved.status_code == 200 and approved.headers["ETag"] != latest
    assert worker.get("/profile")["display_name"] == "Amna Ali"
    assert_error(worker.request("POST", ANSWER, json={"step": "name", "value": "Amna Noor"}), 409, "CONFLICT")
    assert worker.get(STATUS)["status"] == "completed"


def test_onboarding_rejects_unstated_model_fields_and_corrections(worker, fake_llm):
    worker.send("POST", START, {"language": "en"})
    worker.send("POST", ANSWER, {"value": "Amna Noor"})
    worker.send("POST", ANSWER, {"value": "factory_worker"})
    fake_llm.replies.append({"province": "Punjab", "name": "Sana Noor", "corrections": ["name"], "wage_amount": "999"})
    answer = worker.send("POST", ANSWER, {"text": "I worked in Sindh before but now I work in Punjab."})
    assert answer["understood"] == {"province": "punjab"}
    assert answer["summary"]["Name"] == "Amna Noor"


def test_concurrent_onboarding_fallback_enforces_draft_attempt_cap(app_client, worker, fake_llm, monkeypatch):
    worker.send("POST", START, {"language": "en"})
    worker.send("POST", ANSWER, {"value": "Amna Noor"})
    worker.send("POST", ANSWER, {"value": "factory_worker"})
    client, repo, _ = app_client

    async def run():
        service = OnboardingService(repo, fake_llm)
        original = service._state
        state = await original(worker.uid)
        state.model_calls = 7
        await service._save(state)
        barrier = asyncio.Barrier(2)

        async def load(uid):
            state = await original(uid)
            await asyncio.wait_for(barrier.wait(), 3)
            return state

        monkeypatch.setattr(service, "_state", load)
        fake_llm.replies.append({"province": "Punjab"})
        req = OnboardingRespondRequest(text="I worked in Sindh before but now I work in Punjab.")
        principal = Principal(worker.uid, "dev")
        results = await asyncio.gather(
            service.respond(principal, req), service.respond(principal, req), return_exceptions=True
        )
        assert sum(isinstance(result, Conflict) for result in results) == 1
        assert (await original(worker.uid)).model_calls == 8

    client.portal.call(run)
    assert len(fake_llm.calls) == 1


def test_onboarding_approval_rolls_back_if_employment_staging_fails(worker, monkeypatch):
    reach_review(worker)
    reviewed = worker.request("GET", STATUS).headers["ETag"]
    headers = {"If-Match": reviewed}
    original = "haqmera.assistant.employment._bootstrap_terms"
    approval = {"approved": True, "consents": ONBOARDING_CONSENTS}
    with monkeypatch.context() as m:
        m.setattr(original, AsyncMock(side_effect=Unavailable()))
        assert_error(worker.request("POST", CONFIRM, headers=headers, json=approval), 503, "STORAGE_UNAVAILABLE")
    assert worker.request("GET", STATUS).headers["ETag"] == reviewed
    assert worker.get("/employment") == []
    assert_error(worker.request("GET", "/profile"), 404, "NOT_FOUND")
    assert worker.request("POST", CONFIRM, headers=headers, json=approval).status_code == 200
    assert len(worker.get("/employment")) == 1


def test_memory_summary_is_suppressed_immediately_after_withdrawal(worker):
    session = worker.send("POST", "/sessions", {}, status=201)["session_id"]
    worker.send("PATCH", "/profile/consents", {"consents": {"store_conversation_history": True}})
    worker.send("POST", "/assistant/message", {"session_id": session, "action": "GENERAL_HELP"})
    category = {"categories": "conversation_summaries"}
    assert worker.get("/assistant/memory", params=category)["conversation_summaries"]
    worker.send("PATCH", "/profile/consents", {"consents": {"store_conversation_history": False}})
    assert worker.get("/assistant/memory", params=category)["conversation_summaries"] == []
    assert worker.get(f"/sessions/{session}")["messages"] == []


@pytest.mark.parametrize("legacy", [False, True])
def test_execution_lookup_handles_core_only_and_legacy_records(app_client, worker, monkeypatch, legacy):
    client, repo, settings = app_client
    client.app.state.services.orchestrator = build_core(settings, repo, None, DefaultStateChangeApplier(repo))
    original = repo.record_execution

    async def save_core_only(uid, record):
        if record["request_id"] in written:
            raise Unavailable()
        written.add(record["request_id"])
        if legacy:
            record = dict(record)
            record["error_codes"] = record.pop("errors", [])
            record.pop("tool_statuses", None)
        await original(uid, record)

    written = set()
    monkeypatch.setattr(repo, "record_execution", save_core_only)
    session = worker.send("POST", "/sessions", {}, status=201)["session_id"]
    answer = worker.send("POST", "/agent/message", {"session_id": session, "action": "GENERAL_HELP"})
    request_id = answer["execution"]["request_id"]
    record = worker.get(f"/executions/{request_id}")
    assert record["request_id"] == request_id and record["errors"] == []


@pytest.mark.parametrize("kind", ["profile", "language"])
def test_interrupted_approval_replays_same_operation_without_overwriting_newer_edit(
    app_client, worker, monkeypatch, kind
):
    _, repo, _ = app_client
    worker.send("PATCH", "/profile/consents", {"consents": {"store_profile_details": True}})
    session = worker.send("POST", "/sessions", {}, status=201)["session_id"]
    message = {"session_id": session}
    if kind == "profile":
        message.update(action="PROFILE_UPDATE", action_payload={"display_name": "Amna Ali"})
    else:
        message.update(text="English")
    proposed = worker.send("POST", "/agent/message", message)["pending_confirmation"]
    body = {"session_id": session, "confirmation_id": proposed["confirmation_id"], "approved": True}
    key = {"Idempotency-Key": "same-reviewed-operation"}
    original = repo.finish_replay
    fail = True

    async def publication(*args, **kwargs):
        nonlocal fail
        if fail:
            fail = False
            await repo.release_replay(*args[:3])
            raise Unavailable()
        return await original(*args, **kwargs)

    monkeypatch.setattr(repo, "finish_replay", publication)
    assert_error(worker.request("POST", "/agent/confirm", headers=key, json=body), 503, "STORAGE_UNAVAILABLE")
    assert_error(
        worker.request("POST", "/agent/confirm", headers={"Idempotency-Key": "another-attempt"}, json=body),
        409,
        "CONFLICT",
    )
    field, saved_value, newer_value = (
        ("display_name", "Amna Ali", "Amna Noor") if kind == "profile" else ("preferred_language", "en", "pa")
    )
    assert worker.get("/profile")[field] == saved_value
    newer = worker.send("PATCH", "/profile", {field: newer_value})
    replayed = worker.send("POST", "/agent/confirm", body, headers=key)
    assert replayed["results"][0]["data"]["profile"][field] == saved_value
    assert worker.get("/profile") == newer
    (confirmation,) = worker.get("/account/export")["data"]["confirmations"]
    assert "approved_profile" not in confirmation and "approved_operation" not in confirmation


def test_profile_approval_cannot_overwrite_an_edit_after_the_review_check(app_client, worker, monkeypatch):
    _, repo, _ = app_client
    worker.send("PATCH", "/profile/consents", {"consents": {"store_profile_details": True}})
    session = worker.send("POST", "/sessions", {}, status=201)["session_id"]
    message = {
        "session_id": session,
        "action": "PROFILE_UPDATE",
        "action_payload": {"display_name": "Reviewed worker"},
        "client_operation_id": "fixture-operation",
    }
    proposed = worker.send("POST", "/agent/message", message)["pending_confirmation"]
    original = repo.resolve_confirmation

    async def edit_after_approval(uid, confirmation):
        result = await original(uid, confirmation)
        await repo.patch_profile(uid, ProfilePatch(display_name="Newer worker"))
        return result

    monkeypatch.setattr(repo, "resolve_confirmation", edit_after_approval)
    body = {"session_id": session, "confirmation_id": proposed["confirmation_id"], "approved": True}
    reply = worker.request("POST", "/agent/confirm", json=body, headers={"Idempotency-Key": "fixture-confirm"})
    assert_error(reply, 409, "CONFLICT")
    assert worker.get("/profile")["display_name"] == "Newer worker"


@pytest.mark.parametrize("field", ["language", "script"])
def test_preferences_preserve_profile_ui_fields_and_language_selection_semantics(worker, field):
    worker.send("PATCH", "/profile", {"ui": {"hidden_features": ["tour"]}})
    value = "en" if field == "language" else "roman"
    prefs = worker.send("PATCH", "/preferences", {field: value})["preferences"]
    assert prefs["language_confirmed"] is (field == "language")
    assert worker.get("/profile")["language_confirmed"] is prefs["language_confirmed"]
    assert worker.get("/profile")["ui"]["hidden_features"] == ["tour"]


def test_profile_locale_and_ui_reject_conflicting_script_and_direction(worker):
    profile = worker.send("PATCH", "/profile", {"preferred_language": "pa", "preferred_script": "roman"})
    assert profile["preferred_script"] == "native"
    profile = worker.send("PATCH", "/profile", {"ui": {"language": "en", "script": "roman", "direction": "ltr"}})
    assert (profile["ui"]["language"], profile["ui"]["script"], profile["ui"]["direction"]) == ("pa", "native", "rtl")
