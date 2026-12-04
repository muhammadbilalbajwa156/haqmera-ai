"""Deterministic voice scenarios over the actual API, core and local repository."""

import json
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from wave import open as open_wave

from httpx import ASGITransport, AsyncClient
from starlette.routing import NoMatchFound

from haqmera.api.voice import router
from haqmera.config import Settings
from haqmera.contracts.versioning import content_hash
from haqmera.core.interfaces import ModelUsage, StructuredOutput
from haqmera.core.orchestrator import build_core
from haqmera.core.routing import RouterOutput
from haqmera.main import create_app
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.schemas.common import pakistan_today, utcnow
from haqmera.schemas.domain import WageEntry, WorkerProfile
from haqmera.schemas.rights import Case, Complaint, ComplaintApproval, ComplaintContent, ComplaintVersion
from haqmera.security.consent import Consent
from haqmera.security.dev_tokens import mint_token
from haqmera.storage.local import LocalDevRepository
from haqmera.storage.rights_store import build_rights_store

_DATASET = Path(__file__).parents[1] / "datasets" / "voice_scenarios.jsonl"
_SECRET = "synthetic-voice-evaluation-secret"
PREFIX = "/api/v1"


def dataset() -> list[dict]:
    return [json.loads(line) for line in _DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]


def wav(seconds: float = 0.2) -> bytes:
    payload = BytesIO()
    with open_wave(payload, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(8000)
        out.writeframes(b"\0\0" * round(8000 * seconds))
    return payload.getvalue()


def headers(uid: str = "voice-worker") -> dict[str, str]:
    return {"Authorization": f"Bearer {mint_token(uid, _SECRET)}"}


class ScriptedRouter:
    def __init__(self, scenario: dict) -> None:
        self.scenario = scenario
        self.calls = 0

    async def generate_structured(self, *, response_model, **_kwargs):
        self.calls += 1
        if response_model != RouterOutput:
            raise AssertionError(f"Unexpected model schema {response_model.__name__}")
        hypothesis = self.scenario.get("routing", self.scenario)
        value = RouterOutput.model_validate(
            {
                "primary": {
                    "intent": hypothesis.get("intent", "GENERAL_HELP"),
                    "confidence": 1,
                    "extracted": hypothesis.get("slots", {}),
                },
                "detected_language": self.scenario.get("language", "en"),
            }
        )
        return StructuredOutput(value, ModelUsage("mock-router", None, None, None, 0, 0))


@dataclass
class App:
    app: object
    repo: LocalDevRepository
    llm: ScriptedRouter

    def client(self, uid: str = "voice-worker") -> AsyncClient:
        return AsyncClient(transport=ASGITransport(app=self.app), base_url="http://voice.test", headers=headers(uid))


def build_app(scenario: dict | None = None, **settings_overrides) -> App:
    settings = Settings(
        _env_file=None,
        **{
            "environment": "test",
            "storage_backend": "local-dev",
            "ai_provider": "disabled",
            "google_cloud_project": "demo-haqmera",
            "auth_mode": "dev",
            "dev_auth_secret": _SECRET,
            "request_cost_limit_usd": 0.03,
            "max_tool_calls_per_request": 14,
            "otel_exporter": "none",
            "rate_limit_per_minute": 200,
            **settings_overrides,
        },
    )
    llm = ScriptedRouter(scenario or {})
    repo = LocalDevRepository()
    core = build_core(settings, repo, llm, DefaultStateChangeApplier(repo))
    app = create_app(settings, repo=repo, orchestrator=core)
    try:
        app.url_path_for("voice_session")
    except NoMatchFound:
        app.include_router(router, prefix=PREFIX)
    return App(app, repo, llm)


async def seed_worker(repo, uid: str = "voice-worker", *, onboarded: bool = True) -> None:
    await repo.upsert_profile(
        WorkerProfile(
            user_id=uid,
            onboarding_completed=onboarded,
            consents={Consent.WAGE_RECORDS.value: True},
        ),
        expected_version=0,
    )


async def seed_wage(repo, uid: str, amount: str, entry_id: str) -> None:
    await repo.create_wage_entry(
        WageEntry(
            user_id=uid,
            entry_id=entry_id,
            source_request_id="seed",
            idempotency_key=f"voice:{entry_id}",
            work_date=pakistan_today(),
            amount_received_pkr=Decimal(amount),
        )
    )


async def seed_case(repo, uid: str, case_id: str) -> None:
    store = build_rights_store(repo)
    content = ComplaintContent(
        language="en",
        worker_name="Synthetic worker",
        employer_name="Synthetic employer",
        issue="unpaid_wages",
        description="Fixture for testing an owned case lookup.",
        requested_resolution="Review the recorded payment.",
    )
    digest = content_hash(content)
    complaint_id = f"complaint-{case_id}"
    await store.create_complaint(
        Complaint(
            complaint_id=complaint_id,
            user_id=uid,
            status="approved",
            current_version=1,
            versions=[ComplaintVersion(version=1, content=content, content_sha256=digest)],
            approval=ComplaintApproval(version=1, content_sha256=digest, approved_at=utcnow()),
        )
    )
    await store.create_case(
        Case(
            case_id=case_id,
            user_id=uid,
            complaint_id=complaint_id,
            complaint_version=1,
            category="unpaid_wages",
        )
    )


def response_data(response, status: int = 200) -> dict:
    if response.status_code != status:
        raise AssertionError(
            f"{response.request.method} {response.request.url.path} → {response.status_code}: {response.json()}"
        )
    return response.json()["data"]


async def new_session(client, language: str = "en") -> str:
    return response_data(await client.post(f"{PREFIX}/voice/session", json={"language": language}))["session_id"]


async def send_message(client, sid: str, **fields) -> dict:
    return response_data(
        await client.post(
            f"{PREFIX}/voice/message",
            json={"session_id": sid, "utterance_id": "turn-one", **fields},
        )
    )


async def send_decision(client, sid: str, confirmation_id: str, transcript: str = "yes", **fields) -> dict:
    return response_data(
        await client.post(
            f"{PREFIX}/voice/confirm-action",
            json={
                "session_id": sid,
                "confirmation_id": confirmation_id,
                "transcript": transcript,
                "utterance_id": "approval-one",
                **fields,
            },
        )
    )


async def _wage_case(app, client, sid: str, row: dict) -> None:
    fields = {"transcript": row["text"]}
    if "confidence" in row:
        fields["confidence"] = row["confidence"]
    first = await send_message(client, sid, **fields)
    assert first["status"] == row.get("status", "needs_confirmation"), first
    if "amount" not in row:
        assert first["pending_confirmation"] is None
        return
    pending = first["pending_confirmation"]
    assert Decimal(pending["change"]["payload"]["amount_received_pkr"]) == Decimal(row["amount"])
    assert all(flag in first["review_flags"] for flag in row.get("flags", []))
    assert row["readback"] in first["confirmation_readback"], first
    assert not await app.repo.list_wage_entries("voice-worker")
    if "approve" in row:
        decision = row["approve"]
        approved = await send_decision(client, sid, pending["confirmation_id"], decision)
        assert approved["status"] == row.get("decision_status", "resolved"), approved
        if row.get("duplicate"):
            retry = await send_message(client, sid, **fields)
            assert retry["response_id"] == first["response_id"] and retry["pending_confirmation"] is None
            assert (await send_decision(client, sid, pending["confirmation_id"], decision))["status"] == "resolved"
        assert len(await app.repo.list_wage_entries("voice-worker")) == int(row.get("saved", False))


async def _workflow_case(app, client, sid: str, row: dict) -> None:
    mode = row["mode"]
    flags = {"transcript": row["text"]} if "text" in row else {"action": row["action"]}
    if mode == "case_data":
        await seed_case(app.repo, "voice-worker", "case-public-test")
        await seed_case(app.repo, "other-worker", "case-private-test")
    result = await send_message(client, sid, **flags)
    assert result["assistant"]["execution"]["intents"] == [row["expected_intent"]]
    assert result["assistant"]["execution"]["model_calls"] == row["model_calls"]
    assert result["pending_confirmation"] is None
    data = result["assistant"]["results"][0]["data"]
    if mode == "complaint":
        assert {item["key"] for item in data["actions"]} == {
            "investigate_complaint",
            "generate_complaint",
            "review_complaint",
        }
        assert not await app.repo.list_docs("voice-worker", "complaints")
    elif mode == "case_data":
        assert [item["case_id"] for item in data["cases"]] == ["case-public-test"]
        assert result["assistant"]["results"][0]["data"]["cases"][0]["external_status"] == "not_submitted"
    elif mode == "case_empty":
        assert data["cases"] == []
    elif mode == "rights":
        assert "answer" in data


async def _lifecycle_case(app, client, sid: str, row: dict) -> None:
    mode = row["mode"]
    if mode in {"greeting", "quiet", "opt_out"}:
        await seed_wage(app.repo, "voice-worker", "920", "known-record")
        await seed_wage(app.repo, "other-worker", "1900", "foreign-record")
        if mode != "opt_out":
            response_data(
                await client.patch(
                    f"{PREFIX}/voice/preferences",
                    json={
                        "quiet_mode": mode == "quiet",
                        "spoken_greeting_opt_in": True,
                        "autoplay": True,
                    },
                )
            )
        result = response_data(await client.get(f"{PREFIX}/voice/greeting", params={"session_id": sid}))
        today = next(item for item in result["facts"] if item["key"] == "today_total")
        assert Decimal(today["value"]) == 920 and today["source_record_ids"] == ["known-record"]
        assert result["model_calls"] == 0
        assert result["speak"] == (mode == "greeting")
        assert result["autoplay"] == (mode == "greeting")
        return
    result = await send_message(client, sid, action="GENERAL_HELP")
    if mode == "interrupt":
        for _ in range(2):
            state = response_data(
                await client.post(
                    f"{PREFIX}/voice/interrupt",
                    json={"session_id": sid, "response_id": result["response_id"]},
                )
            )
            assert state["interrupted"]
        denied = await client.post(
            f"{PREFIX}/voice/synthesize",
            json={
                "session_id": sid,
                "response_id": result["response_id"],
            },
        )
        assert denied.status_code == 409
    elif mode == "isolation":
        async with app.client("other-worker") as other:
            assert (
                await other.post(
                    f"{PREFIX}/voice/synthesize",
                    json={
                        "session_id": sid,
                        "response_id": result["response_id"],
                    },
                )
            ).status_code == 404
    elif mode == "end":
        result = response_data(await client.post(f"{PREFIX}/voice/end", json={"session_id": sid}))
        assert result["ended"]
        assert (await client.post(f"{PREFIX}/voice/session", json={"session_id": sid})).status_code == 404


async def _provider_case(app, client, sid: str, row: dict) -> None:
    runtime = app.app.state.voice_runtime
    mode = row["mode"]
    if mode == "tts_failure":

        async def fail(*_args, **_kwargs):
            from haqmera.runtime.errors import Unavailable

            raise Unavailable()

        runtime.tts.synthesize = fail
        result = response_data(
            await client.post(
                f"{PREFIX}/voice/synthesize",
                json={"session_id": sid, "text": "Example reply."},
            )
        )
        assert result["status"] == "text_only" and result["text"] == "Example reply." and result["audio"] is None
        return

    async def recognize(*_args):
        return row.get("http_status", 200), {
            "results": row.get("results", []),
            "metadata": {"totalBilledDuration": "1s"},
        }

    runtime.stt._recognize = recognize
    result = response_data(
        await client.post(
            f"{PREFIX}/voice/transcribe",
            data={
                "session_id": sid,
                "utterance_id": "recording-one",
            },
            files={"audio": ("mic.wav", wav(), "audio/wav")},
        )
    )
    assert result["status"] == row["status"]
    assert result["error"] == row.get("error")
    assert result["text"] == row.get("expected_text", "")


async def exercise(row: dict) -> None:
    app = build_app(row)
    await seed_worker(app.repo)
    mode = row["mode"]
    async with app.client() as client:
        sid = await new_session(client, row.get("language", "en"))
        if mode == "wage":
            await _wage_case(app, client, sid, row)
        elif mode in {"rights", "complaint", "case_data", "case_empty", "button"}:
            await _workflow_case(app, client, sid, row)
        elif mode in {"stt", "tts_failure"}:
            await _provider_case(app, client, sid, row)
        else:
            await _lifecycle_case(app, client, sid, row)
