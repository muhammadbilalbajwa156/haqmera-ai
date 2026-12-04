"""Offline regressions for audit findings 12, 14, 17 and 18."""

import asyncio
import json
import os
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from google.cloud.firestore_v1 import AsyncClient
from pydantic import BaseModel

from evaluations.phase2.greeting_checks import pending, wage
from evaluations.phase2.http import assert_error, settings_for, worker_for
from haqmera.assistant.employment import create_employment, patch_employment
from haqmera.assistant.preferences import get_preferences, patch_preferences
from haqmera.config import Settings
from haqmera.core.interfaces import Principal
from haqmera.main import create_app
from haqmera.memory.sessions import write_turn
from haqmera.models.genai_client import GenAIClient
from haqmera.observability.pricing import pricing_for
from haqmera.runtime.approval import approved_confirmation
from haqmera.runtime.context import RequestExecutionContext
from haqmera.runtime.errors import BudgetExceeded, Conflict, RateLimited, Unauthenticated
from haqmera.runtime.rate_limit import FirestoreWindowLimiter
from haqmera.runtime.state_changes import DefaultStateChangeApplier
from haqmera.runtime.writes import set_consents, store_profile_patch
from haqmera.schemas.assistant import EmploymentDetails, EmploymentPatch, PreferencesPatch
from haqmera.schemas.common import ExecutionStatus, pakistan_today
from haqmera.schemas.domain import ProfilePatch
from haqmera.schemas.envelope import ExecutionBudget, ProposedStateChange
from haqmera.schemas.registry import ModelTier
from haqmera.security import auth as firebase_auth
from haqmera.security.consent import Consent
from haqmera.storage.firestore import FirestoreRepository
from haqmera.storage.local import LocalDevRepository


@pytest.fixture
def firestore():
    endpoint = os.getenv("FIRESTORE_EMULATOR_HOST", "")
    if endpoint.rpartition(":")[0] not in {"127.0.0.1", "localhost", "[::1]"}:
        pytest.skip("Requires the local Firestore emulator")
    return AsyncClient(project="demo-haqmera")


@pytest.mark.parametrize("backend", ["local", "firestore"])
def test_prelaunch_legacy_wage_history_pages_same_day_and_scopes_detail(backend, request):
    repo = LocalDevRepository() if backend == "local" else FirestoreRepository(request.getfixturevalue("firestore"))
    settings = settings_for("mock")
    uid = f"wage-list-{uuid4().hex}"
    with TestClient(create_app(settings, repo=repo)) as client:
        actor = worker_for(client, uid, settings)
        other = worker_for(client, f"another-{uuid4().hex}", settings)
        today = pakistan_today()
        entries = [wage(uid, index, today, "800") for index in range(5)]
        for entry in entries:
            client.portal.call(repo.create_wage_entry, entry)
        params = {"start": today.isoformat(), "end": today.isoformat(), "limit": 2}
        found = []
        while True:
            response = actor.request("GET", "/wages", params=params)
            assert response.status_code == 200
            found.extend(row["entry_id"] for row in response.json()["data"])
            if "X-Next-Cursor" not in response.headers:
                break
            assert len(found) <= len(entries)
            params["cursor"] = response.headers["X-Next-Cursor"]
        assert len(found) == len(entries)
        assert set(found) == {entry.entry_id for entry in entries}
        assert actor.get(f"/wages/entries/{found[0]}")["entry_id"] == found[0]
        assert_error(other.request("GET", f"/wages/entries/{found[0]}"), 404, "NOT_FOUND")
        assert_error(actor.request("GET", "/wages", params={"cursor": "bogus"}), 422, "VALIDATION_ERROR")


def test_prelaunch_developer_api_accepts_explicit_pricing_table(tmp_path):
    model = "fixture-model"
    table = tmp_path / "fixture-rates.json"
    table.write_text(json.dumps({model: [{"input_usd_per_million": 1, "output_usd_per_million": 2}]}))
    settings = Settings(_env_file=None, ai_provider="gemini_api", gemini_api_key="fixture-api-key")
    assert pricing_for(settings)(model, 1, 2, 3) is None
    pricing = pricing_for(settings.model_copy(update={"pricing_table_path": str(table)}))
    assert pricing(model, 1, 2, 3) == 11 / 1_000_000
    assert pricing("unpriced", 1, 2, 3) is None


async def test_prelaunch_in_flight_firebase_verification_cannot_outlast_revocation(monkeypatch):
    verifier = firebase_auth.FirebaseVerifier(Settings(_env_file=None, ai_provider="disabled"))
    verifier.app = object()
    started = Event()
    return_claims = Event()

    def verify(*args, **kwargs):
        started.set()
        assert return_claims.wait(3)
        return {"uid": "audit-worker", "exp": 4_000_000_000}

    monkeypatch.delenv("FIREBASE_AUTH_EMULATOR_HOST", raising=False)
    monkeypatch.setattr(firebase_auth.auth, "verify_id_token", verify)
    monkeypatch.setattr(firebase_auth.auth, "revoke_refresh_tokens", lambda *_, **__: None)
    attempt = asyncio.create_task(verifier.verify("synthetic-token"))
    assert await asyncio.to_thread(started.wait, 3)
    await verifier.revoke_sessions("audit-worker")
    return_claims.set()
    with pytest.raises(Unauthenticated):
        await attempt


async def test_prelaunch_expired_confirmations_do_not_hide_a_live_item(firestore):
    repo = FirestoreRepository(firestore)
    uid = f"pending-{uuid4().hex}"
    await set_consents(repo, uid, {Consent.WAGE_RECORDS: True})
    for index in range(21):
        await repo.save_confirmation(pending(uid, index, expired=True))
    current = pending(uid, 99)
    await repo.save_confirmation(current)
    assert [item.confirmation_id for item in await repo.list_pending_confirmations(uid)] == [current.confirmation_id]


async def test_prelaunch_firestore_recovers_profile_approval_without_repeat_mutation(firestore):
    repo = FirestoreRepository(firestore)
    uid = f"profile-approval-{uuid4().hex}"
    profile = await set_consents(repo, uid, {Consent.PROFILE_DETAILS: True})
    change = ProposedStateChange(
        kind="profile_update",
        change_id=f"{profile.version}-reviewed-change",
        summary_for_user="Update the name?",
        payload={"display_name": "First fixture"},
    )
    confirmation = pending(uid, 2).model_copy(update={"change": change, "confirmation_id": change.change_id})
    await repo.save_confirmation(confirmation)
    applier = DefaultStateChangeApplier(repo)
    with approved_confirmation(confirmation, "first", replay_key="journal-fixture"):
        assert await repo.resolve_confirmation(uid, confirmation.confirmation_id)
        applied = await applier.apply(Principal(uid, "dev"), change, request_id="first")
    assert applied.status == ExecutionStatus.SUCCESS
    newer = await store_profile_patch(repo, uid, ProfilePatch(display_name="Second fixture"))
    stored = await repo.get_confirmation(uid, confirmation.confirmation_id)
    assert stored.resolved
    with approved_confirmation(stored, "retry", replay_key="journal-fixture"):
        assert await repo.resolve_confirmation(uid, confirmation.confirmation_id)
        replayed = await applier.apply(Principal(uid, "dev"), change, request_id="retry")
    assert replayed.data == applied.data
    assert await repo.get_profile(uid) == newer


@pytest.mark.parametrize("backend", ["local", "firestore"])
async def test_prelaunch_concurrent_preferences_patches_preserve_both_updates(backend, request):
    repo = LocalDevRepository() if backend == "local" else FirestoreRepository(request.getfixturevalue("firestore"))
    uid = f"prefs-{uuid4().hex}"
    await asyncio.gather(
        patch_preferences(repo, uid, PreferencesPatch(language="pa")),
        patch_preferences(repo, uid, PreferencesPatch(quiet_mode=True)),
    )
    prefs = await get_preferences(repo, uid)
    assert prefs.language == "pa" and prefs.quiet_mode
    assert (await repo.get_profile(uid)).preferred_language == "pa"


@pytest.mark.parametrize("backend", ["local", "firestore"])
async def test_prelaunch_conversation_update_checks_consent_at_commit(backend, request, monkeypatch):
    repo = LocalDevRepository() if backend == "local" else FirestoreRepository(request.getfixturevalue("firestore"))
    uid = f"conversation-{uuid4().hex}"
    await set_consents(repo, uid, {Consent.CONVERSATION_HISTORY: True})
    await repo.save_session(uid, "session", {"rights_contract_draft": {"fields": {"name": "Fixture worker"}}})
    original = repo.update_session

    async def revoke_before_update(*args, **kwargs):
        await set_consents(repo, uid, {Consent.CONVERSATION_HISTORY: False})
        return await original(*args, **kwargs)

    monkeypatch.setattr(repo, "update_session", revoke_before_update)
    await write_turn(
        repo,
        uid,
        "session",
        user_text="Private fixture",
        answer="Assistant",
        intents=[],
        pending_id=None,
        max_messages=6,
    )
    data = await repo.get_session(uid, "session")
    assert set(data) == {"updated_at"}


@pytest.mark.parametrize("backend", ["local", "firestore"])
async def test_12_concurrent_job_updates_with_same_etag_have_one_winner(backend, request, monkeypatch):
    repo = LocalDevRepository() if backend == "local" else FirestoreRepository(request.getfixturevalue("firestore"))
    principal = Principal(f"audit-{uuid4().hex}", "dev")
    await set_consents(repo, principal.user_id, {Consent.EMPLOYMENT_DETAILS: True})
    job = await create_employment(repo, principal, EmploymentDetails(occupation="Cook"))
    original = repo.get_doc
    both_read = asyncio.Event()
    readers = 0

    async def barrier(*args, **kwargs):
        nonlocal readers
        item = await original(*args, **kwargs)
        if args[1] == "employment" and readers < 2:
            readers += 1
            if readers == 2:
                both_read.set()
            await asyncio.wait_for(both_read.wait(), 3)
        return item

    monkeypatch.setattr(repo, "get_doc", barrier)
    answers = await asyncio.gather(
        *(
            patch_employment(
                repo, principal, job.employment_id, EmploymentPatch(occupation=value), expected_version=job.version
            )
            for value in ("Driver", "Painter")
        ),
        return_exceptions=True,
    )
    assert sum(isinstance(item, Conflict) for item in answers) == 1, answers
    winner = next(item for item in answers if not isinstance(item, Exception))
    assert (await repo.get_profile(principal.user_id)).employment.occupation == winner.occupation


async def test_14_logout_invalidates_cached_token_and_checks_revocation(monkeypatch):
    verifier = firebase_auth.FirebaseVerifier(Settings(_env_file=None, ai_provider="disabled"))
    verifier.app = object()
    revoked = False
    calls = []

    def verify(token, **options):
        calls.append(options["check_revoked"])
        if revoked and options["check_revoked"]:
            raise firebase_auth.auth.RevokedIdTokenError("revoked")
        return {"uid": "audit-worker", "exp": 4_000_000_000}

    def revoke(uid, **options):
        nonlocal revoked
        revoked = True

    monkeypatch.setattr(firebase_auth.auth, "verify_id_token", verify)
    monkeypatch.setattr(firebase_auth.auth, "revoke_refresh_tokens", revoke)
    assert (await verifier.verify("synthetic-token")).user_id == "audit-worker"
    assert (await verifier.verify("synthetic-token")).user_id == "audit-worker"
    assert calls == [True]
    await verifier.revoke_sessions("audit-worker")
    with pytest.raises(Unauthenticated):
        await verifier.verify("synthetic-token")


@pytest.mark.parametrize("estimate", [0.01, None])
async def test_17_over_budget_and_unpriced_generation_never_dispatch(estimate):
    settings = Settings(_env_file=None, ai_provider="disabled")
    model = GenAIClient(settings.model_copy(update={"ai_provider": "vertex"}), lambda *args: estimate)
    attempts = 0

    async def generate(**params):
        nonlocal attempts
        attempts += 1
        return SimpleNamespace(text='{"amount": 1}', model_version=None, usage_metadata=None)

    model._sdk = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate)))

    class Payment(BaseModel):
        amount: int

    ctx = RequestExecutionContext(
        "audit",
        Principal("worker", "dev"),
        budget=ExecutionBudget(max_model_calls=2, max_tool_calls=0, timeout_seconds=5, cost_limit_usd=0.001),
    )
    with pytest.raises(BudgetExceeded):
        await model.generate_structured(
            tier=ModelTier.ROUTER,
            system_instruction="Choose",
            untrusted_input="worker input",
            response_model=Payment,
            ctx=ctx,
        )
    assert attempts == ctx.snapshot()["model_calls"] == 0


async def test_18_simultaneous_instances_share_one_atomic_permit(firestore):
    uid = f"audit-{uuid4().hex}"
    results = await asyncio.gather(
        *(FirestoreWindowLimiter(firestore, 1, clock=lambda: 0).check(uid) for _ in range(4)),
        return_exceptions=True,
    )
    assert results.count(None) == 1
    assert sum(isinstance(item, RateLimited) for item in results) == 3
    assert {item.retry_after_seconds for item in results if isinstance(item, RateLimited)} == {60}


async def test_suspected_01_firestore_tombstone_outlives_recursive_delete(firestore):
    from haqmera.runtime.errors import NotFound
    from haqmera.schemas.diary import Alert, AlertKind, AlertSeverity, Notification
    from haqmera.storage.diary import DiaryRepository

    uid = f"audit-{uuid4().hex}"
    foreground = FirestoreRepository(firestore)
    background = DiaryRepository(FirestoreRepository(AsyncClient(project=firestore.project)))
    alert = Alert(
        user_id=uid,
        alert_id="delayed-alert",
        dedupe_key="delayed-alert",
        employment_id="primary-job",
        kind=AlertKind.UNDERPAYMENT,
        severity=AlertSeverity.INFO,
        message_key="underpayment",
    )
    notice = Notification(
        user_id=uid,
        notification_id="delayed-note",
        source="alert",
        source_id=alert.alert_id,
        delivery_key="delayed-note",
        message_key="underpayment",
    )
    await foreground.put_doc(uid, "sessions", "active-session", {"started": True})
    await foreground.delete_user(uid)
    with pytest.raises(NotFound):
        await background.upsert_alert(alert)
    with pytest.raises(NotFound):
        await background.add_notification(notice)
    with pytest.raises(NotFound):
        await background.repo.save_session(uid, "delayed-session", {})
    assert await foreground.list_docs(uid, "sessions") == []
    assert await background.list_alerts(uid) == []


async def test_17_unknown_usage_keeps_reserved_spend_for_next_call():
    settings = Settings(_env_file=None, ai_provider="vertex", google_cloud_project="demo-haqmera")
    client = GenAIClient(settings, lambda *args: 0.0006)
    calls = 0

    async def generate(**params):
        nonlocal calls
        calls += 1
        return SimpleNamespace(text='{"amount": 1}', model_version=None, usage_metadata=None)

    client._sdk = SimpleNamespace(aio=SimpleNamespace(models=SimpleNamespace(generate_content=generate)))

    class Payment(BaseModel):
        amount: int

    ctx = RequestExecutionContext(
        "audit",
        Principal("worker", "dev"),
        budget=ExecutionBudget(max_model_calls=3, max_tool_calls=0, timeout_seconds=5, cost_limit_usd=0.001),
    )
    params = {
        "tier": ModelTier.ROUTER,
        "system_instruction": "Choose",
        "untrusted_input": "input",
        "response_model": Payment,
        "ctx": ctx,
    }
    assert (await client.generate_structured(**params)).value.amount == 1
    assert ctx.snapshot()["est_cost_usd"] is None
    with pytest.raises(BudgetExceeded):
        await client.generate_structured(**params)
    assert calls == 1


async def test_suspected_02_firestore_migration_and_claim_are_durable(firestore):
    from datetime import UTC, datetime, timedelta

    from haqmera.schemas.assistant import EmploymentProfile
    from haqmera.storage.diary import DiaryRepository
    from haqmera.storage.monitoring_schedule import backfill_monitoring_deadlines

    project = f"demo-schedule-{uuid4().hex[:12]}"
    uid = "schedule-worker"
    first = DiaryRepository(FirestoreRepository(AsyncClient(project=project)))
    second = DiaryRepository(FirestoreRepository(AsyncClient(project=project)))
    for job in ("seed-job-one", "seed-job-two"):
        record = EmploymentProfile(employment_id=job, user_id=uid)
        await first.repo.put_doc(uid, "employment", job, record.model_dump(mode="json"))
    now = datetime.now(UTC)
    await backfill_monitoring_deadlines(first, now, limit=1)
    await backfill_monitoring_deadlines(second, now, limit=1)
    assert set(await second.list_due_monitoring(now, limit=10)) == {(uid, "seed-job-one"), (uid, "seed-job-two")}
    claims = await asyncio.gather(
        first.claim_monitoring(uid, "seed-job-one", now), second.claim_monitoring(uid, "seed-job-one", now)
    )
    assert claims.count(None) == 1
    retry_at = now + timedelta(minutes=6)
    lease = await second.claim_monitoring(uid, "seed-job-one", retry_at)
    assert lease and lease not in claims
    await first.finish_monitoring(uid, "seed-job-one", lease, retry_at)
    assert await second.list_due_monitoring(retry_at, limit=10) == [(uid, "seed-job-two")]
