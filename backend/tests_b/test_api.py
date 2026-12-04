"""Exercise endpoint isolation, deterministic writes, confirmation races and transport."""

import asyncio
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from types import ModuleType

import httpx
import pytest

from haqmera.schemas.domain import EmploymentInfo, WageEntry, WageSummary

from .conftest import CoreStub, allow_wages, assert_error, bearer, new_session

WAGE = {"work_date": "2026-01-01", "amount_received_pkr": "800.00"}
PREFIX = "/api/v1"


@pytest.fixture
def calculator_stub(monkeypatch: pytest.MonkeyPatch) -> None:
    module = ModuleType("haqmera.tools.wage_calculator")

    def summarize(entries: list[WageEntry], employment: EmploymentInfo) -> WageSummary:
        assert isinstance(employment, EmploymentInfo)
        return WageSummary(
            user_id="ignored-calculator-value",
            period_start=min((entry.work_date for entry in entries), default=None),
            period_end=max((entry.work_date for entry in entries), default=None),
            entry_count=len(entries),
            total_received_pkr=sum((entry.amount_received_pkr for entry in entries), start=Decimal(0)),
            total_expected_pkr=None,
            total_difference_pkr=None,
            underpaid_days=0,
        )

    module.summarize = summarize  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, module.__name__, module)


async def prepare_confirmation(
    client: httpx.AsyncClient,
    owner: dict[str, str],
    session_id: str,
) -> dict:
    response = await client.post(
        f"{PREFIX}/agent/message",
        headers=owner,
        json={"session_id": session_id, "action": "DAILY_WAGE_RECORD", "action_payload": WAGE},
    )
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["execution"]["model_calls"] == 0
    return {
        "session_id": session_id,
        "confirmation_id": result["pending_confirmation"]["confirmation_id"],
        "approved": True,
    }


async def test_cross_user_scopes(client: httpx.AsyncClient, calculator_stub: None) -> None:
    owner, other = bearer("worker-a"), bearer("worker-b")
    session_id = await new_session(client, owner)
    other_session = await new_session(client, other)
    await allow_wages(client, owner)
    for headers in (owner, other):
        result = await client.patch(f"{PREFIX}/profile", headers=headers, json={"preferred_language": "en"})
        assert result.status_code == 200
    assert (await client.get(f"{PREFIX}/profile", headers=other)).json()["data"]["user_id"] == "worker-b"
    assert (await client.get(f"{PREFIX}/sessions/{session_id}", headers=owner)).status_code == 200
    assert_error(await client.get(f"{PREFIX}/sessions/{session_id}", headers=other), 404, "NOT_FOUND")
    pending = await prepare_confirmation(client, owner, session_id)
    response = await client.post(
        f"{PREFIX}/agent/message", headers=owner, json={"session_id": session_id, "text": "Hi"}
    )
    request_id = response.json()["request_id"]
    execution = await client.get(f"{PREFIX}/executions/{request_id}", headers=owner)
    assert execution.status_code == 200
    assert execution.json()["data"]["tool_calls"] == 1
    assert_error(await client.get(f"{PREFIX}/executions/{request_id}", headers=other), 404, "NOT_FOUND")
    for path in ("agent/message", "agent/message/stream"):
        response = await client.post(f"{PREFIX}/{path}", headers=other, json={"session_id": session_id, "text": "Hi"})
        assert_error(response, 404, "NOT_FOUND")
    response = await client.post(
        f"{PREFIX}/agent/confirm",
        headers={**other, "Idempotency-Key": "attempt"},
        json={**pending, "session_id": other_session},
    )
    assert_error(response, 404, "NOT_FOUND")
    wrong_session = await new_session(client, owner)
    response = await client.post(
        f"{PREFIX}/agent/confirm",
        headers={**owner, "Idempotency-Key": "wrong-session"},
        json={**pending, "session_id": wrong_session},
    )
    assert_error(response, 404, "NOT_FOUND")

    response = await client.post(f"{PREFIX}/wages", headers={**owner, "Idempotency-Key": "shared"}, json=WAGE)
    assert response.status_code == 200, response.text
    assert (await client.get(f"{PREFIX}/wages", headers=other)).json()["data"] == []
    summary = await client.get(f"{PREFIX}/wages/summary", headers=other)
    assert (summary.json()["data"]["entry_count"], summary.json()["data"]["user_id"]) == (0, "worker-b")
    await allow_wages(client, other)
    response = await client.post(f"{PREFIX}/wages", headers={**other, "Idempotency-Key": "shared"}, json=WAGE)
    assert response.json()["data"]["user_id"] == "worker-b"
    assert len((await client.get(f"{PREFIX}/wages", headers=owner)).json()["data"]) == 1
    assert (await client.get(f"{PREFIX}/agent/capabilities", headers=owner)).json()["data"] == []


async def test_twenty_concurrent_identical_wages(client: httpx.AsyncClient, core: CoreStub) -> None:
    headers = {**bearer(), "Idempotency-Key": "daily-001"}
    assert_error(await client.post(f"{PREFIX}/wages", headers=headers, json=WAGE), 403, "CONSENT_REQUIRED")
    await allow_wages(client, headers)
    responses = await asyncio.gather(*(client.post(f"{PREFIX}/wages", headers=headers, json=WAGE) for _ in range(20)))
    first = responses[0].json()
    for response in responses:
        assert response.status_code == 200, response.text
        assert response.json() == first
        assert response.headers["X-Request-ID"] == first["request_id"]
    assert len((await client.get(f"{PREFIX}/wages", headers=headers)).json()["data"]) == 1
    assert first["data"]["amount_received_pkr"] == "800.00" and core.message_calls == 0
    mismatch = await client.post(f"{PREFIX}/wages", headers=headers, json={**WAGE, "amount_received_pkr": "801.00"})
    assert_error(mismatch, 409, "IDEMPOTENCY_CONFLICT")
    normalized = await client.post(f"{PREFIX}/wages", headers=headers, json={**WAGE, "amount_received_pkr": 800})
    assert normalized.json() == first
    await client.patch(f"{PREFIX}/profile/consents", headers=headers, json={"consents": {"store_wage_records": False}})
    assert (await client.post(f"{PREFIX}/wages", headers=headers, json=WAGE)).json() == first


async def test_confirmation_race_and_replay(client: httpx.AsyncClient, core: CoreStub) -> None:
    owner = bearer()
    await allow_wages(client, owner)
    confirmation = await prepare_confirmation(client, owner, await new_session(client, owner))
    responses = await asyncio.gather(
        *(
            client.post(f"{PREFIX}/agent/confirm", headers={**owner, "Idempotency-Key": key}, json=confirmation)
            for key in ("first", "second")
        )
    )
    assert sorted(reply.status_code for reply in responses) == [200, 409]
    winner = next(reply for reply in responses if reply.status_code == 200)
    winning_key = ("first", "second")[responses.index(winner)]
    assert winner.json()["data"]["status"] == "success", winner.text
    assert core.confirm_calls == 1
    assert len((await client.get(f"{PREFIX}/wages", headers=owner)).json()["data"]) == 1
    headers = {**owner, "Idempotency-Key": winning_key}
    replay = await client.post(f"{PREFIX}/agent/confirm", headers=headers, json=confirmation)
    assert replay.json() == winner.json()
    assert replay.headers["X-Request-ID"] == winner.headers["X-Request-ID"]
    changed = await client.post(f"{PREFIX}/agent/confirm", headers=headers, json={**confirmation, "approved": False})
    assert_error(changed, 409, "IDEMPOTENCY_CONFLICT")


async def test_expired_confirmation_and_decline(client: httpx.AsyncClient, core: CoreStub) -> None:
    await allow_wages(client, bearer())
    session = await new_session(client, bearer())
    expired = await prepare_confirmation(client, bearer(), session)
    pending = await core.repo.get_confirmation("worker-a", expired["confirmation_id"])
    assert pending
    await core.repo.save_confirmation(
        pending.model_copy(
            update={"confirmation_id": "expired", "expires_at": datetime.now(UTC) - timedelta(seconds=1)}
        )
    )
    response = await client.post(
        f"{PREFIX}/agent/confirm",
        headers={**bearer(), "Idempotency-Key": "expired"},
        json={**expired, "confirmation_id": "expired"},
    )
    assert_error(response, 410, "CONFIRMATION_EXPIRED")
    response = await client.post(
        f"{PREFIX}/agent/confirm",
        headers={**bearer(), "Idempotency-Key": "decline"},
        json={**expired, "approved": False},
    )
    assert response.json()["data"]["status"] == "success"
    assert await core.repo.list_wage_entries("worker-a") == []


async def test_envelopes_and_cors(client: httpx.AsyncClient) -> None:
    for path in ("/health", "/ready"):
        response = await client.get(path)
        assert response.json()["ok"] is True
        assert response.headers["X-Request-ID"] == response.json()["request_id"]
    invalid = await client.post(
        f"{PREFIX}/wages",
        headers=bearer(),
        json={**WAGE, "user_id": "forged-user"},
    )
    assert_error(invalid, 422, "VALIDATION_ERROR")
    assert "forged-user" not in invalid.text
    assert_error(await client.get(f"{PREFIX}/no-such-endpoint", headers=bearer()), 404, "NOT_FOUND")
    oversized = await client.post(
        f"{PREFIX}/sessions",
        headers={**bearer(), "Origin": "https://frontend.example"},
        content="x" * 1100,
    )
    assert_error(oversized, 413, "VALIDATION_ERROR")
    assert oversized.headers["Access-Control-Allow-Origin"] == "https://frontend.example"

    async def chunks():
        yield b"a" * 600
        yield b"b" * 600

    response = await client.post(f"{PREFIX}/sessions", headers=bearer(), content=chunks())
    assert_error(response, 413, "VALIDATION_ERROR")
    health = await client.get("/health", headers={"Origin": "https://untrusted.example"})
    assert "Access-Control-Allow-Origin" not in health.headers
    preflight = await client.options(
        f"{PREFIX}/wages",
        headers={
            "Origin": "https://frontend.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "Authorization,Content-Type,Idempotency-Key",
        },
    )
    assert preflight.status_code == 200


async def test_stream_and_developer_permissions(client: httpx.AsyncClient) -> None:
    owner = bearer()
    session = await new_session(client, owner)
    response = await client.post(
        f"{PREFIX}/agent/message/stream",
        headers=owner,
        json={"session_id": session, "text": "private input value"},
    )
    assert response.headers["Content-Type"].startswith("text/event-stream")
    assert [line.removeprefix("event: ") for line in response.text.splitlines() if line.startswith("event: ")] == [
        "received",
        "routed",
        "agent_started",
        "agent_finished",
        "completed",
    ]
    assert response.text.count("Final answer") == 1
    assert "private input value" not in response.text
    for path in ("dev/traces/recent", "dev/observability/summary"):
        assert_error(await client.get(f"{PREFIX}/{path}", headers=owner), 403, "FORBIDDEN")
        allowed = await client.get(f"{PREFIX}/{path}", headers=bearer(developer=True))
        assert allowed.json()["ok"] is True and allowed.json()["data"]
        assert "private input value" not in allowed.text and session not in allowed.text


async def test_profile_consent_and_version(client: httpx.AsyncClient) -> None:
    owner = bearer()
    denied = await client.patch(f"{PREFIX}/profile", headers=owner, json={"display_name": "Worker"})
    assert_error(denied, 403, "CONSENT_REQUIRED")
    result = await client.patch(
        f"{PREFIX}/profile/consents",
        headers=owner,
        json={"consents": {"store_profile_details": True}},
    )
    assert result.headers["ETag"] == '"1"'
    update = await client.patch(
        f"{PREFIX}/profile",
        headers={**owner, "If-Match": '"1"'},
        json={"display_name": "Worker", "preferred_language": "en"},
    )
    assert update.headers["ETag"] == '"2"'
    assert update.json()["data"]["ui"]["direction"] == "ltr"
    stale = await client.patch(f"{PREFIX}/profile", headers={**owner, "If-Match": '"1"'}, json={"display_name": None})
    assert_error(stale, 409, "CONFLICT")
    assert update.json()["data"]["display_name"] == "Worker"


async def test_wage_summary_stub(client: httpx.AsyncClient, calculator_stub: None) -> None:
    owner = bearer()
    await allow_wages(client, owner)
    await client.post(f"{PREFIX}/wages", headers={**owner, "Idempotency-Key": "summary"}, json=WAGE)
    summary = await client.get(f"{PREFIX}/wages/summary", headers=owner, params={"start": date(2026, 1, 1)})
    assert summary.json()["data"]["total_received_pkr"] == "800.00"
    assert summary.json()["data"]["user_id"] == "worker-a"


async def test_confirmation_same_key_replays_while_running(
    client: httpx.AsyncClient, core: CoreStub, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = bearer()
    await allow_wages(client, owner)
    body = await prepare_confirmation(client, owner, await new_session(client, owner))
    original = core.handle_confirm
    began = asyncio.Event()
    proceed = asyncio.Event()

    async def delay(*args):
        began.set()
        await proceed.wait()
        return await original(*args)

    monkeypatch.setattr(core, "handle_confirm", delay)
    async with asyncio.TaskGroup() as group:
        headers = {**owner, "Idempotency-Key": "concurrent-confirm"}
        first = group.create_task(client.post(f"{PREFIX}/agent/confirm", headers=headers, json=body))
        await began.wait()
        second = group.create_task(client.post(f"{PREFIX}/agent/confirm", headers=headers, json=body))
        proceed.set()
    assert first.result().status_code == second.result().status_code == 200
    assert first.result().json() == second.result().json() and core.confirm_calls == 1
