"""End-to-end agent flows through the real HTTP, runtime, and storage layers."""

import re
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from conftest import AppClient
from httpx import Response

from evaluations.fakes import FakeLLM
from haqmera.api.agent import AgentTurnResponse
from haqmera.schemas.common import ErrorCode, ExecutionStatus, Intent, Language, Script, utcnow
from haqmera.schemas.envelope import IntentCandidate, PendingConfirmation, RoutingDecision

API = "/api/v1"
WAGE_TEXT = "Aaj mill se 850 dihari mili, mere hisaab mein likh do."


def data(response: Response) -> dict | list:
    assert response.is_success, (response.status_code, (response.json().get("error") or {}).get("code"))
    body = response.json()
    assert body["ok"] is True
    return body["data"]


def agent(response: Response) -> AgentTurnResponse:
    return AgentTurnResponse.model_validate(data(response))


def open_session(client: AppClient, worker: int = 0) -> str:
    return data(client.http.post(f"{API}/sessions", headers=client.headers(worker), json={}))["session_id"]


def message(client: AppClient, session: str, *, worker: int = 0, **payload: object) -> Response:
    return client.http.post(
        f"{API}/agent/message", headers=client.headers(worker), json={"session_id": session, **payload}
    )


def confirm(
    client: AppClient,
    session: str,
    confirmation: str,
    *,
    worker: int = 0,
    key: str | None = None,
    approved: bool = True,
) -> Response:
    return client.http.post(
        f"{API}/agent/confirm",
        headers=client.headers(worker) | {"Idempotency-Key": key or uuid4().hex},
        json={
            "session_id": session,
            "confirmation_id": confirmation,
            "approved": approved,
        },
    )


def wages(client: AppClient, worker: int = 0) -> list[dict]:
    result = data(client.http.get(f"{API}/wages", headers=client.headers(worker)))
    assert isinstance(result, list)
    return result


def write_wage(client: AppClient, *, key: str, worker: int = 0, **extra: object) -> Response:
    return client.http.post(
        f"{API}/wages",
        headers=client.headers(worker) | {"Idempotency-Key": key},
        json={"work_date": date.today().isoformat(), "amount_received_pkr": "925.50", **extra},
    )


def test_message_confirm_persists_exactly_once(app_client: AppClient, fake_llm: FakeLLM) -> None:
    session = open_session(app_client)
    proposed = agent(message(app_client, session, text=WAGE_TEXT))
    assert proposed.status == ExecutionStatus.NEEDS_CONFIRMATION
    pending = proposed.pending_confirmation
    assert pending is not None
    assert pending.user_id == app_client.principals[0].user_id
    assert wages(app_client) == []

    approved = agent(confirm(app_client, session, pending.confirmation_id, key="approve-once"))
    assert approved.status == ExecutionStatus.SUCCESS
    records = wages(app_client)
    assert len(records) == 1
    assert records[0]["user_id"] == app_client.principals[0].user_id
    assert Decimal(records[0]["amount_received_pkr"]) == Decimal(850)
    assert len(fake_llm.calls) == 1

    assert agent(confirm(app_client, session, pending.confirmation_id, key="approve-once")) == approved
    replay = confirm(app_client, session, pending.confirmation_id)
    if replay.is_success:
        assert agent(replay).status != ExecutionStatus.SUCCESS
    else:
        assert replay.status_code in {400, 403, 404, 409, 410}
    assert wages(app_client) == records


def test_explicit_history_bypasses_llm(app_client: AppClient, fake_llm: FakeLLM) -> None:
    session = open_session(app_client)
    response = agent(message(app_client, session, action=Intent.WAGE_HISTORY))
    assert response.status == ExecutionStatus.SUCCESS
    assert response.execution.model_calls == len(fake_llm.calls) == 0
    assert response.execution.intents == [Intent.WAGE_HISTORY]


def test_expired_or_declined_confirmation_cannot_create_a_wage(app_client: AppClient) -> None:
    session = open_session(app_client)
    pending = agent(message(app_client, session, text=WAGE_TEXT)).pending_confirmation
    assert pending is not None
    expired = PendingConfirmation.model_validate(
        pending.model_dump() | {"confirmation_id": uuid4().hex, "expires_at": utcnow() - timedelta(seconds=1)}
    )
    assert app_client.http.portal is not None
    app_client.http.portal.call(app_client.repository.save_confirmation, expired)
    failure = confirm(app_client, session, expired.confirmation_id)
    assert failure.status_code == 410
    assert failure.json()["error"]["code"] == ErrorCode.CONFIRMATION_EXPIRED
    assert (
        agent(confirm(app_client, session, pending.confirmation_id, approved=False)).status == ExecutionStatus.SUCCESS
    )
    assert confirm(app_client, session, pending.confirmation_id).status_code == 409
    assert wages(app_client) == []


def test_simple_natural_language_calls_model_at_most_once(app_client: AppClient, fake_llm: FakeLLM) -> None:
    session = open_session(app_client)
    response = agent(message(app_client, session, text=WAGE_TEXT))
    assert response.execution.intents[0] == Intent.DAILY_WAGE_RECORD
    assert response.status == ExecutionStatus.NEEDS_CONFIRMATION
    assert response.execution.model_calls == len(fake_llm.calls) <= 1


def test_model_quota_failure_keeps_local_wages_and_uses_worker_language(
    app_client_factory: Callable[[FakeLLM], AppClient], fake_llm: FakeLLM
) -> None:
    errors = pytest.importorskip("haqmera.models.errors", reason="Agent A model errors have not been integrated")
    client = app_client_factory(fake_llm)
    session = open_session(client)
    proposed = agent(message(client, session, text=WAGE_TEXT))
    assert proposed.pending_confirmation is not None
    approval = confirm(client, session, proposed.pending_confirmation.confirmation_id)
    assert agent(approval).status == ExecutionStatus.SUCCESS
    before = wages(client)
    assert len(before) == 1

    fake_llm.error = errors.ModelQuotaExhausted()
    private_turn = "گزشتہ اجرت کا حساب لگا دیں، دوبارہ دیکھنا ہے\u06d4"
    failure = message(client, session, text=private_turn, client_language=Language.URDU)
    if failure.is_success:
        result = agent(failure)
        assert result.status == ExecutionStatus.FAILED
        assert result.retryable
        assert any(item.error_code == ErrorCode.MODEL_QUOTA_EXHAUSTED for item in result.results)
        assert result.language == Language.URDU
        user_message = result.message
    else:
        assert failure.status_code in {429, 503}
        error = failure.json()["error"]
        assert error["code"] == ErrorCode.MODEL_QUOTA_EXHAUSTED
        user_message = error["message"]
    assert re.search(r"[\u0600-\u06ff]", user_message)
    assert private_turn not in user_message
    assert len(fake_llm.calls) == 2
    assert wages(client) == before
    assert agent(message(client, session, action=Intent.WAGE_HISTORY)).status == ExecutionStatus.SUCCESS
    assert write_wage(client, key="quota-deterministic-wage").is_success
    assert len(wages(client)) == 2
    assert len(fake_llm.calls) == 2


@pytest.mark.parametrize(
    "intent",
    [
        Intent.EMPLOYMENT_CONTRACT,
        Intent.LABOUR_RIGHTS,
        Intent.EVIDENCE_UPLOAD,
        Intent.EVIDENCE_ANALYSIS,
        Intent.COMPLAINT_PREPARATION,
        Intent.COMPLAINT_TRACKING,
        Intent.SUPPORT_CENTRE_SEARCH,
        Intent.NAVIGATION,
    ],
)
def test_rights_workflows_return_read_only_results(
    app_client: AppClient, fake_llm: FakeLLM, intent: Intent, monkeypatch: pytest.MonkeyPatch
) -> None:
    from haqmera.agents import rights_resolution

    class EmptyStore:
        async def list_extractions(self, user_id, *, evidence_id=None):
            return []

        async def list_cases(self, user_id, *, limit):
            return []

        async def list_complaints(self, user_id, *, limit):
            return []

    monkeypatch.setattr(rights_resolution, "_store", lambda *_args: EmptyStore())
    response = agent(message(app_client, open_session(app_client), action=intent))
    expected = (
        ExecutionStatus.NEEDS_CLARIFICATION
        if intent in {Intent.EMPLOYMENT_CONTRACT, Intent.LABOUR_RIGHTS}
        else ExecutionStatus.SUCCESS
    )
    assert response.status == expected
    assert response.results[0].agent == "RightsResolutionAgent"
    assert response.results[0].error_code is None
    assert response.results[0].proposed_changes == []
    assert response.pending_confirmation is None
    assert response.execution.model_calls == len(fake_llm.calls) == 0


def test_immediate_safety_routes_when_provider_is_unavailable(app_client: AppClient, fake_llm: FakeLLM) -> None:
    errors = pytest.importorskip("haqmera.models.errors", reason="Agent A model errors have not been integrated")
    fake_llm.error = errors.ModelQuotaExhausted()
    response = agent(message(app_client, open_session(app_client), text="سانس نہیں آ رہی، ایمبولینس بلاؤ\u06d4"))
    assert response.execution.intents == [Intent.WORKER_SAFETY]
    assert any(item.next_action == "contact_human" for item in response.results)
    assert len(fake_llm.calls) == 0


def test_compound_wage_analysis_runs_after_confirmation(app_client: AppClient, fake_llm: FakeLLM) -> None:
    fake_llm.decision = RoutingDecision(
        primary=IntentCandidate(
            intent=Intent.DAILY_WAGE_RECORD, confidence=0.99, extracted={"amount": "850", "date": "today"}
        ),
        additional=[IntentCandidate(intent=Intent.WAGE_ANALYSIS, confidence=0.99)],
        detected_language=Language.URDU,
        detected_script=Script.ROMAN,
        routed_by="model",
    )
    session = open_session(app_client)
    proposed = agent(message(app_client, session, text="Aaj 850 likho aur batao kitna kam mila."))
    pending = proposed.pending_confirmation
    assert pending is not None
    assert pending.follow_up_intents == [Intent.WAGE_ANALYSIS]
    assert not wages(app_client)
    result = agent(confirm(app_client, session, pending.confirmation_id))
    assert result.execution.intents == [Intent.DAILY_WAGE_RECORD, Intent.WAGE_ANALYSIS]
    assert len(wages(app_client)) == len(fake_llm.calls) == 1


def test_history_totals_diary_payments_recorded_by_voice(app_client: AppClient) -> None:
    """Voice and diary payments live in HaqDiary; 'how much did I get' must count them (Phase 7 overnight fix)."""
    headers = app_client.headers()
    consents = {"store_profile_details": True, "store_employment_details": True, "store_wage_records": True}
    data(app_client.http.patch(f"{API}/profile/consents", headers=headers, json={"consents": consents}))
    today = date.today().isoformat()
    job = data(
        app_client.http.post(
            f"{API}/employment",
            headers=headers,
            json={
                "province": "punjab",
                "occupation": "helper",
                "employment_type": "daily_wage",
                "start_date": today,
                "wage_amount_pkr": "1500",
                "wage_period": "daily",
                "payment_schedule": "daily",
            },
        )
    )["employment_id"]
    data(
        app_client.http.post(
            f"{API}/diary/records",
            headers=headers | {"Idempotency-Key": "voice-payment"},
            json={"employment_id": job, "kind": "payment", "amount_pkr": "1500", "payment_date": today},
        )
    )
    session = open_session(app_client)
    response = agent(message(app_client, session, action=Intent.WAGE_HISTORY))
    assert response.status == ExecutionStatus.SUCCESS
    assert "1,500" in response.message
    assert response.results[0].data["diary_payments"][0]["amount_pkr"] in ("1500", "1500.00")


def test_worker_with_saved_job_records_wages_in_the_diary(app_client: AppClient) -> None:
    """Live E2E 2026-12-02: English voice wages went to the legacy list while Urdu/Punjabi went to HaqDiary."""
    headers = app_client.headers()
    consents = {"store_profile_details": True, "store_employment_details": True, "store_wage_records": True}
    data(app_client.http.patch(f"{API}/profile/consents", headers=headers, json={"consents": consents}))
    data(
        app_client.http.post(
            f"{API}/employment",
            headers=headers,
            json={
                "province": "punjab",
                "occupation": "helper",
                "employment_type": "daily_wage",
                "start_date": date.today().isoformat(),
                "wage_amount_pkr": "1500",
                "wage_period": "daily",
                "payment_schedule": "daily",
            },
        )
    )
    session = open_session(app_client)
    response = agent(message(app_client, session, text=WAGE_TEXT))
    assert response.status == ExecutionStatus.NEEDS_CONFIRMATION
    assert response.pending_confirmation is not None
    assert response.pending_confirmation.change.kind == "diary_record_create"


def test_wage_analysis_with_only_diary_payments_reports_what_was_received(app_client: AppClient) -> None:
    """Live E2E 2026-12-02: 'how much is owed' said no payment was recorded although a diary payment existed."""
    headers = app_client.headers()
    consents = {"store_profile_details": True, "store_employment_details": True, "store_wage_records": True}
    data(app_client.http.patch(f"{API}/profile/consents", headers=headers, json={"consents": consents}))
    today = date.today().isoformat()
    job = data(
        app_client.http.post(
            f"{API}/employment",
            headers=headers,
            json={
                "province": "punjab",
                "occupation": "helper",
                "employment_type": "daily_wage",
                "start_date": today,
                "wage_amount_pkr": "1500",
                "wage_period": "daily",
                "payment_schedule": "daily",
            },
        )
    )["employment_id"]
    data(
        app_client.http.post(
            f"{API}/diary/records",
            headers=headers | {"Idempotency-Key": "analysis-payment"},
            json={"employment_id": job, "kind": "payment", "amount_pkr": "800", "payment_date": today},
        )
    )
    response = agent(message(app_client, open_session(app_client), action=Intent.WAGE_ANALYSIS))
    assert response.status == ExecutionStatus.PARTIAL_SUCCESS
    assert "800" in response.message and response.results[0].missing_information == ["work_days"]
