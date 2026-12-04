"""In-process regressions for Punjabi voice, demo protection and exhausted model chains."""

import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google.genai import errors, types

from evaluations.phase6.mock import PREFIX, build_app, headers, new_session, response_data, seed_worker, wav
from haqmera.api import internal
from haqmera.assistant.account import DELETE_CONFIRMATION
from haqmera.config import Settings
from haqmera.core.interfaces import Principal
from haqmera.models.genai_client import GenAIClient
from haqmera.observability.pricing import pricing_for
from haqmera.schemas.common import utcnow
from haqmera.security.auth import get_principal
from haqmera.security.scheduler_auth import require_scheduler
from haqmera.voice.stt import PROVIDER
from haqmera.voice.usage import stt_cost

VOICE = f"{PREFIX}/voice"
PUNJABI = "ایس مہینے مینوں ۸۰۰ روپے دیہاڑی دے نیں۔"
AUDIO = ("worker.wav", wav(), "audio/x-wav")


def _response(payload, *, audio=False):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(parts=[types.Part.from_text(text=json.dumps(payload))]))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=100,
            candidates_token_count=40,
            prompt_tokens_details=[types.ModalityTokenCount(modality="AUDIO", token_count=8)] if audio else None,
        ),
    )


def _gemini_app(dispatch, *, max_calls=3, model_timeout=12, model="gemini-3.5-flash-lite"):
    state = build_app(
        ai_provider="gemini_api",
        gemini_api_key="synthetic-key",
        lightweight_model=model,
        model_fallbacks=["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"],
        max_model_calls_per_request=max_calls,
        model_timeout_seconds=model_timeout,
    )
    services = state.app.state.services
    services._orchestrator = None
    llm = GenAIClient(services.settings, pricing_for(services.settings))
    llm._sdk = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=dispatch)))
    services.llm = llm
    return state


@pytest.mark.parametrize("endpoint", ["transcribe", "message"])
async def test_punjabi_audio_remains_verbatim_and_is_priced_once(endpoint, monkeypatch):
    async def dispatch(*, contents, config, **_kwargs):
        if isinstance(contents, str):
            return _response({"primary": {"intent": "GENERAL_HELP", "confidence": 1}, "detected_language": "pa"})
        assert len(contents) == 1
        assert contents[0].inline_data.mime_type == "audio/wav"
        assert contents[0].inline_data.data == AUDIO[1]
        assert all(word in config.system_instruction for word in ("مینوں", "دیہاڑی", "Shahmukhi"))
        return _response({"text": PUNJABI, "no_speech": False}, audio=True)

    state = _gemini_app(dispatch, model="gemini-3.1-flash-lite")
    await seed_worker(state.repo)
    async with state.client() as client:
        sid = await new_session(client, "pa")
        runtime = state.app.state.voice_runtime
        cloud = AsyncMock(side_effect=AssertionError("Cloud STT was dispatched"))
        monkeypatch.setattr(runtime.stt, "_recognize", cloud)
        result = response_data(
            await client.post(
                f"{VOICE}/{endpoint}", data={"session_id": sid, "utterance_id": "audio"}, files={"audio": AUDIO}
            )
        )
        transcript = result if endpoint == "transcribe" else result["transcription"]
        assert transcript["text"] == PUNJABI
        assert transcript["confidence"] is None
        assert (transcript["provider"], transcript["model"]) == ("gemini_api", "gemini-3.1-flash-lite")
        expected = (92 * 0.25 + 8 * 0.5 + 40 * 1.5) / 1_000_000
        assert transcript["usage"]["estimated_cost_usd"] == pytest.approx(expected)
        session = await runtime.sessions.get("voice-worker", sid)
        assert session.usage.speech_estimated_cost_usd == 0
        assert session.cost_committed_usd == pytest.approx(session.usage.llm_estimated_cost_usd)
        assert session.cost_committed_usd >= expected
        cloud.assert_not_awaited()


@pytest.mark.parametrize(
    ("mode", "language", "expected_calls"),
    [
        ("busy", "pa", 1),
        ("quota", "pa", 1),
        ("timeout", "pa", 1),
        ("budget", "pa", 0),
        ("invalid", "pa", 1),
        ("wrong-script", "pa", 1),
        ("bypass", "ur", 0),
        ("bypass", "en", 0),
        ("silent", "pa", 1),
    ],
)
async def test_speech_fallback_and_language_selection(mode, language, expected_calls, monkeypatch):
    async def dispatch(**_kwargs):
        if mode == "busy":
            raise errors.APIError(503, {"error": {"message": "high demand"}})
        if mode == "quota":
            raise errors.APIError(429, {"error": {"message": "daily quota"}})
        if mode == "timeout":
            await asyncio.Event().wait()
        if mode == "invalid":
            return _response({"text": " ", "no_speech": False}, audio=True)
        if mode == "wrong-script":
            return _response({"text": "ਮੇਰੀ ਦਿਹਾੜੀ", "no_speech": False}, audio=True)
        assert mode == "silent"
        return _response({"text": "", "no_speech": True}, audio=True)

    gemini = AsyncMock(side_effect=dispatch)
    state = _gemini_app(gemini, max_calls=0 if mode == "budget" else 3, model_timeout=0.02)
    text = "Cloud recognized this" if language == "en" else "مزدوری"
    cloud = AsyncMock(
        return_value=(
            200,
            {"metadata": {"totalBilledDuration": "1s"}, "results": [{"alternatives": [{"transcript": text}]}]},
        )
    )
    async with state.client() as client:
        sid = await new_session(client, language)
        runtime = state.app.state.voice_runtime
        monkeypatch.setattr(runtime.stt, "_recognize", cloud)
        result = response_data(
            await client.post(f"{VOICE}/transcribe", data={"session_id": sid}, files={"audio": AUDIO})
        )
        assert gemini.await_count == expected_calls
        session = await runtime.sessions.get("voice-worker", sid)
        if mode == "silent":
            cloud.assert_not_awaited()
            assert result["status"] == "no_speech"
            assert result["provider"] == "gemini_api"
        else:
            cloud.assert_awaited_once()
            assert cloud.await_args.args[1].value == language
            assert (result["text"], result["provider"], result["model"]) == (text, PROVIDER, "chirp_2")
            assert session.usage.speech_estimated_cost_usd == pytest.approx(stt_cost(1))
            assert session.cost_committed_usd >= stt_cost(1)
            if expected_calls:
                assert session.cost_committed_usd > stt_cost(1)


@pytest.mark.parametrize(
    ("path", "language", "script", "copy"),
    [
        ("agent", "en", "native", "Please try again in a moment."),
        ("agent", "ur", "roman", "Thori dair baad phir koshish karein."),
        ("voice", "pa", "native", "تھوڑی دیر بعد فیر کوشش کرو۔"),
    ],
)
@pytest.mark.parametrize(("mode", "attempts"), [("exhausted", 2), ("budget", 1), ("invalid", 2), ("timeout", 2)])
async def test_failed_model_chain_returns_a_localized_retryable_turn(path, language, script, copy, mode, attempts):
    async def dispatch(*, model, **_kwargs):
        if mode == "invalid":
            return _response({"bad": "schema"})
        if mode == "timeout":
            await asyncio.Event().wait()
        status = 503 if model == "gemini-3.5-flash-lite" else 429
        raise errors.APIError(status, {"error": {"message": "provider unavailable"}})

    gemini = AsyncMock(side_effect=dispatch)
    state = _gemini_app(gemini, max_calls=1 if mode == "budget" else 3, model_timeout=0.02)
    question = "Could you explain what all of this means to me?"
    async with state.client() as client:
        if path == "voice":
            sid = await new_session(client, language)
            request = {"session_id": sid, "utterance_id": "retry-turn", "transcript": question}
            result = response_data(await client.post(f"{VOICE}/message", json=request))
            assert result["text"].endswith(copy)
            assert result["speakable"]["first"]
            assistant = result["assistant"]
        else:
            sid = response_data(await client.post(f"{PREFIX}/sessions"), 201)["session_id"]
            result = response_data(
                await client.post(
                    f"{PREFIX}/agent/message",
                    json={"session_id": sid, "text": question, "client_language": language, "client_script": script},
                )
            )
            assistant = result
        assert result["retryable"] is True
        assert assistant["message"].endswith(copy)
        assert assistant["results"][0]["next_action"] == "retry_later"
        assert [call.kwargs["model"] for call in gemini.await_args_list] == [
            "gemini-3.5-flash-lite",
            "gemini-3.1-flash-lite",
        ][:attempts]
        if path == "voice":
            # The prior failure did not seal the utterance.
            assert response_data(await client.post(f"{VOICE}/message", json=request))["retryable"] is True
            assert gemini.await_count == attempts * 2


async def test_demo_deletion_uses_verified_uid_and_leaves_export_and_other_accounts_available(monkeypatch):
    monkeypatch.setenv("PROTECTED_DEMO_UIDS", '["shared-demo"]')
    settings = Settings(_env_file=None, ai_provider="disabled")
    assert settings.protected_demo_uids == ["shared-demo"]
    state = build_app(auth_mode="firebase", protected_demo_uids=settings.protected_demo_uids)
    services = state.app.state.services
    firebase = SimpleNamespace(delete_account=AsyncMock(return_value=True))
    services.firebase = firebase
    principal = Principal("shared-demo", "firebase")
    state.app.dependency_overrides[get_principal] = lambda: principal
    await seed_worker(state.repo, "shared-demo")
    await seed_worker(state.repo, "personal")
    async with state.client() as client:
        assert (await client.patch(f"{VOICE}/preferences", json={"language": "en"})).is_success
        route = f"{PREFIX}/account"
        refusal = await client.request(
            "DELETE", route, headers=headers("personal"), json={"confirmation": DELETE_CONFIRMATION}
        )
        assert refusal.status_code == 403
        assert refusal.json()["error"] == {
            "code": "FORBIDDEN",
            "message": (
                "This is the shared demo account, so it cannot be deleted. Create your own account to try deletion."
            ),
            "retryable": False,
            "details": {},
        }
        firebase.delete_account.assert_not_awaited()
        assert await state.repo.get_account_deletion("shared-demo") is None
        assert (await client.get(f"{route}/export")).is_success
        assert (await client.get(f"{route}/export", params={"format": "zip"})).is_success
        assert (await client.post(f"{VOICE}/session", json={})).is_success

        principal = Principal("personal", "firebase")
        removed = await client.request("DELETE", route, json={"confirmation": DELETE_CONFIRMATION})
        assert response_data(removed)["auth_account_deleted"]
        firebase.delete_account.assert_awaited_once_with("personal")
        assert await state.repo.get_profile("shared-demo") is not None


async def test_scheduler_skips_queued_deletion_for_protected_demo(monkeypatch):
    state = build_app(protected_demo_uids=["shared-demo"])
    state.app.dependency_overrides[require_scheduler] = lambda: None
    await state.repo.start_account_deletion("shared-demo", remove_sign_in=False)
    job = await state.repo.get_account_deletion("shared-demo")
    monkeypatch.setattr(internal, "utcnow", lambda: utcnow() + timedelta(minutes=10))
    async with state.client() as client:
        assert (await client.post("/internal/jobs/run-due")).is_success
    assert await state.repo.get_account_deletion("shared-demo") == job
