"""Storage round trips. Firestore coverage runs only against a local emulator."""

import asyncio
import os
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from google.cloud.firestore_v1 import AsyncClient

from haqmera.runtime.errors import Conflict
from haqmera.schemas.domain import EmploymentInfo, ProfilePatch, WageEntry
from haqmera.schemas.envelope import PendingConfirmation, ProposedStateChange, StateChangeKind
from haqmera.storage.firestore import FirestoreRepository
from haqmera.storage.local import LocalDevRepository


def _wage(user_id: str) -> WageEntry:
    return WageEntry(
        user_id=user_id,
        entry_id=uuid4().hex,
        idempotency_key="wage-key",
        source_request_id="test-request",
        work_date=date(2026, 1, 1),
        amount_received_pkr=Decimal("800.50"),
        hours_worked=Decimal("9.125"),
    )


async def test_local_json_round_trip(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    repo = LocalDevRepository(".local_data/test.local.json")
    entry = _wage("worker")
    await repo.create_wage_entry(entry)
    await repo.save_session("worker", "session", {"history": ["a test session"]})
    recovered = LocalDevRepository(".local_data/test.local.json")
    assert await recovered.get_wage_by_key("worker", entry.idempotency_key) == entry
    assert await recovered.get_session("worker", "session") == {"history": ["a test session"]}
    assert await recovered.get_session("other", "session") is None
    with pytest.raises(ValueError, match="LOCAL_DATA_FILE"):
        LocalDevRepository("outside.local.json")


async def test_firestore_emulator_round_trip_and_atomicity() -> None:
    endpoint = os.getenv("FIRESTORE_EMULATOR_HOST")
    if not endpoint:
        pytest.skip("FIRESTORE_EMULATOR_HOST is unset. Production Firestore is never used.")
    host, sep, port = endpoint.rpartition(":")
    if not sep or host not in {"localhost", "127.0.0.1", "[::1]"} or not port.isdecimal():
        pytest.skip("Firestore tests require a loopback emulator endpoint.")
    try:
        async with asyncio.timeout(1):
            _, writer = await asyncio.open_connection(host.strip("[]"), int(port))
            writer.close()
            await writer.wait_closed()
    except (OSError, ValueError, TimeoutError):
        pytest.skip("Configured Firestore emulator is unreachable on loopback.")
    repo = FirestoreRepository(AsyncClient(project="demo-haqmera-tests"))
    user_id = f"test-{uuid4().hex}"
    wage = _wage(user_id)
    writes = await asyncio.gather(*(repo.create_wage_entry(wage) for _ in range(20)))
    assert sum(created for entry, created in writes if entry == wage) == 1
    assert await repo.get_wage_by_key(user_id, wage.idempotency_key) == wage
    assert await repo.list_wage_entries(user_id, start=wage.work_date, end=wage.work_date) == [
        wage.model_copy(update={"employment_id": "primary-job"})
    ]
    assert await repo.list_wage_entries(user_id + "-other") == []
    profile = await repo.patch_profile(
        user_id, ProfilePatch(employment=EmploymentInfo(agreed_rate_pkr=Decimal("1000.01")))
    )
    assert (await repo.get_profile(user_id)) == profile
    with pytest.raises(Conflict):
        await repo.upsert_profile(profile, expected_version=0)
    pending = PendingConfirmation(
        user_id=user_id,
        session_id="session",
        request_id="test-request",
        confirmation_id="confirmation",
        change=ProposedStateChange(
            change_id="proposal",
            kind=StateChangeKind.LANGUAGE_SET,
            payload={"preferred_language": "en"},
            summary_for_user="English",
        ),
        expires_at=datetime.now(UTC) + timedelta(minutes=5),
    )
    await repo.save_confirmation(pending)
    winners = await asyncio.gather(*(repo.resolve_confirmation(user_id, pending.confirmation_id) for _ in range(4)))
    assert winners.count(True) == 1 and winners.count(False) == 3
    assert await repo.get_confirmation(user_id + "-other", pending.confirmation_id) is None


@pytest.mark.skipif(not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="FIRESTORE_EMULATOR_HOST is unset.")
async def test_shared_rate_limit_spans_instances_on_firestore_emulator() -> None:
    from google.cloud.firestore_v1 import AsyncClient

    from haqmera.runtime.errors import RateLimited
    from haqmera.runtime.rate_limit import FirestoreWindowLimiter

    client = AsyncClient(project="demo-haqmera-ratelimit")
    frozen = lambda: 1_800_000_000.0  # noqa: E731 - same minute window for both "instances"
    instance_a = FirestoreWindowLimiter(client, 5, clock=frozen)
    instance_b = FirestoreWindowLimiter(client, 5, clock=frozen)
    user = f"user-{uuid4().hex}"
    for limiter in (instance_a, instance_b, instance_a, instance_b, instance_a):
        await limiter.check(user)
    with pytest.raises(RateLimited):
        await instance_b.check(user)  # 6th request in the window, on another instance
    await instance_a.check(f"other-{uuid4().hex}")  # other users are unaffected


@pytest.mark.skipif(not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="FIRESTORE_EMULATOR_HOST is unset.")
async def test_shared_rate_limit_under_concurrency_never_errors() -> None:
    """Production load test found 40 concurrent requests for one user produced 500s (transaction contention);
    a flaky-test investigation then found the replacement could lock a user out. Both are covered here."""
    from google.cloud.firestore_v1 import AsyncClient

    from haqmera.runtime.errors import RateLimited
    from haqmera.runtime.rate_limit import FirestoreWindowLimiter

    limiter = FirestoreWindowLimiter(AsyncClient(project="demo-haqmera-ratelimit"), 30, clock=lambda: 1_900_000_000.0)
    user = f"user-{uuid4().hex}"
    results = await asyncio.gather(*(limiter.check(user) for _ in range(40)), return_exceptions=True)
    assert all(r is None or isinstance(r, RateLimited) for r in results), results
    # Guarantees under a burst: no errors and never a full lock-out (an earlier increment-then-read design
    # rejected all 40 in ~1 of 25 runs). A burst may exceed the limit; the per-instance bucket bounds that.
    assert sum(r is None for r in results) >= 30

    # Sequential requests — how a real worker uses the app — are exact.
    sequential = f"user-{uuid4().hex}"
    for _ in range(30):
        await limiter.check(sequential)
    with pytest.raises(RateLimited):
        await limiter.check(sequential)


@pytest.mark.skipif(not os.environ.get("FIRESTORE_EMULATOR_HOST"), reason="FIRESTORE_EMULATOR_HOST is unset.")
async def test_phase2_documents_export_and_recursive_deletion_on_firestore_emulator() -> None:
    from google.cloud.firestore_v1 import AsyncClient

    from haqmera.storage.firestore import FirestoreRepository

    repo = FirestoreRepository(AsyncClient(project="demo-haqmera-phase2"))
    user, other = f"user-{uuid4().hex}", f"user-{uuid4().hex}"
    assert await repo.put_doc(user, "preferences", "current", {"language": "pa"})
    assert await repo.put_doc(user, "employment", "job-1", {"occupation": "mason"}, create_only=True)
    assert not await repo.put_doc(user, "employment", "job-1", {"occupation": "x"}, create_only=True)  # idempotent
    await repo.put_doc(other, "preferences", "current", {"language": "en"})
    assert (await repo.get_doc(user, "employment", "job-1")) == {"occupation": "mason"}
    assert [d["occupation"] for d in await repo.list_docs(user, "employment")] == ["mason"]
    with pytest.raises(ValueError):
        await repo.put_doc(user, "anything_else", "x", {})  # closed collection set
    exported = await repo.export_user(user)
    assert exported["employment"] == [{"occupation": "mason"}] and exported["preferences"] == [{"language": "pa"}]
    removed = await repo.delete_user(user)
    assert {"employment", "preferences"} <= set(removed)
    assert await repo.get_doc(user, "preferences", "current") is None
    assert await repo.list_docs(user, "employment") == []
    assert (await repo.get_doc(other, "preferences", "current")) == {"language": "en"}  # other users untouched
