from datetime import UTC, datetime, time, timedelta
from decimal import Decimal

from evaluations.phase2.greeting_checks import (
    SHORTFALL_RATE,
    Case,
    check_briefing,
    greeting,
    pending,
    seed,
    wage,
)
from haqmera.schemas.common import Language, pakistan_today


def seed_for(app_client, worker, case):
    client, repo, _ = app_client
    client.portal.call(seed, repo, worker.uid, case)


def test_new_worker_gets_urdu_welcome_and_onboarding_action(worker, fake_llm):
    result = greeting(worker)
    assert result["reason"] == "onboarding_required" and result["speak"] is True
    assert result["text"].startswith("السلام علیکم! میں حق میرا ہوں۔")
    assert result["localisation"]["language"] == "ur" and result["localisation"]["direction"] == "rtl"
    assert result["facts"] == []
    assert [action["action"] for action in result["recommendations"]] == ["open_onboarding"]
    assert not fake_llm.calls


def test_returning_worker_facts_and_visible_numbers_match_sources(app_client, workers):
    worker, other = workers
    today = pakistan_today()
    previous_month = today.replace(day=1) - timedelta(days=1)
    case = Case(
        today,
        (
            wage(worker.uid, 1, today, "900.25"),
            wage(worker.uid, 2, today, "950", hours=10),
            wage(worker.uid, 3, previous_month, "1300"),
        ),
        (pending(worker.uid, 1), pending(worker.uid, 2, resolved=True), pending(worker.uid, 3, expired=True)),
        SHORTFALL_RATE,
    )
    seed_for(app_client, worker, case)
    seed_for(app_client, other, Case(today, (wage(other.uid, 4, today, "9999"),), (), SHORTFALL_RATE))
    result = greeting(worker, client_platform="web")
    facts = {fact["key"]: Decimal(fact["value"]) for fact in result["facts"]}
    assert facts["today_total"] == facts["month_total"] == Decimal("1850.25")
    assert "month_shortfall" not in facts
    assert "Rs 1,850.25" in result["text"]
    assert next(f for f in result["facts"] if f["key"] == "month_total")["source_record_ids"] == ["wage-1", "wage-2"]
    assert facts["pending_confirmations"] == 1
    assert result["requires_user_gesture"] is True


def test_missing_wages_are_stated_without_inventing_numbers(app_client, worker):
    case = Case(pakistan_today(), (), (), None)
    seed_for(app_client, worker, case)
    result = greeting(worker)
    check_briefing(result, case)
    assert result["facts"] == []
    assert "No payments have been recorded for today yet." in result["text"]
    assert not any(character.isnumeric() for character in result["text"])


def test_once_per_day_manual_replay_quiet_mode_and_listening(app_client, worker):
    seed_for(app_client, worker, Case(pakistan_today(), (), (), None))
    worker.send("PATCH", "/preferences", {"greeting_frequency": "once_per_day", "listening_timeout_seconds": 19})
    first = greeting(worker, client_platform="web")
    assert first["speak"] and first["reason"] == "ok" and first["requires_user_gesture"]
    assert first["listen"]["enabled"] and first["listen"]["timeout_seconds"] == 19
    repeated = greeting(worker, event="foreground")
    assert repeated["reason"] == "frequency" and not repeated["speak"] and not repeated["listen"]["enabled"]
    manual = greeting(worker, event="manual_replay")
    assert manual["speak"] and manual["reason"] == "ok" and not manual["requires_user_gesture"]
    worker.send("PATCH", "/preferences", {"quiet_mode": True})
    quiet = greeting(worker, event="manual_replay")
    assert quiet["reason"] == "quiet_mode" and quiet["speak"] is False and quiet["text"] == manual["text"]
    assert quiet["speak_segments"] == [] and not quiet["listen"]["enabled"]
    worker.send("PATCH", "/preferences", {"auto_greeting": False})
    disabled = greeting(worker)
    assert disabled["reason"] == "disabled" and not disabled["speak"]


def test_identical_every_open_briefing_is_duplicate_only_within_window(app_client, worker, monkeypatch):
    today = pakistan_today()
    clock = datetime.combine(today, time(7), tzinfo=UTC)
    monkeypatch.setattr("haqmera.assistant.greeting.utcnow", lambda: clock)
    seed_for(app_client, worker, Case(today, (), (), None))
    worker.send("PATCH", "/preferences", {"greeting_frequency": "every_open"})
    assert greeting(worker)["reason"] == "ok"
    clock += timedelta(minutes=9)
    duplicate = greeting(worker)
    assert duplicate["reason"] == "duplicate" and not duplicate["speak"]
    clock += timedelta(minutes=10)
    assert greeting(worker)["reason"] == "ok"


def test_greeting_today_uses_pakistan_date_even_when_device_date_differs(app_client, worker):
    today = pakistan_today()
    seed_for(app_client, worker, Case(today, (wage(worker.uid, 1, today, "900"),), (), None))
    result = greeting(worker, local_date=(today - timedelta(days=1)).isoformat())
    assert {fact["key"]: fact["value"] for fact in result["facts"]}.get("today_total") == "900"


def test_shortfall_cites_all_receipts_for_underpaid_job_day(app_client, worker):
    today = pakistan_today()
    case = Case(today, (wage(worker.uid, 1, today, "500"), wage(worker.uid, 2, today, "600")), (), SHORTFALL_RATE)
    seed_for(app_client, worker, case)
    facts = {fact["key"]: fact for fact in greeting(worker)["facts"]}
    assert Decimal(facts["month_shortfall"]["value"]) == Decimal("100.50")
    assert facts["month_shortfall"]["source_record_ids"] == ["wage-1", "wage-2"]


def test_audit_greeting_reconciles_split_receipts_before_claiming_shortfall(app_client, worker):
    today = pakistan_today()
    case = Case(today, (wage(worker.uid, 1, today, "700"), wage(worker.uid, 2, today, "500")), (), Decimal("1200"))
    seed_for(app_client, worker, case)
    facts = {fact["key"]: fact for fact in greeting(worker)["facts"]}
    assert Decimal(facts["month_total"]["value"]) == Decimal("1200")
    assert set(facts["month_total"]["source_record_ids"]) == {"wage-1", "wage-2"}
    assert "month_shortfall" not in facts


def test_audit_greeting_http_facts_match_published_schema(app_client, worker):
    from jsonschema import Draft202012Validator

    from haqmera.schemas.assistant import EmploymentProfile
    from haqmera.schemas.diary import Alert, EmploymentTerms
    from haqmera.storage.diary import build_diary_store

    client, repo, _ = app_client
    today = pakistan_today()
    seed_for(
        app_client,
        worker,
        Case(
            today,
            (wage(worker.uid, 1, today, "700").model_copy(update={"employment_id": "test-job-one"}),),
            (),
            Decimal("1200"),
        ),
    )
    job = EmploymentProfile(employment_id="test-job-one", user_id=worker.uid, is_primary=True)
    diary = build_diary_store(repo)

    async def setup():
        profile = await repo.get_profile(worker.uid)
        await repo.upsert_profile(
            profile.model_copy(update={"consents": {"store_wage_records": True}}), expected_version=None
        )
        await repo.put_doc(worker.uid, "employment", job.employment_id, job.model_dump(mode="json"))
        await diary.add_terms(
            EmploymentTerms(
                terms_id="test-terms",
                user_id=worker.uid,
                employment_id=job.employment_id,
                arrangement="monthly",
                effective_from=today.replace(day=1),
                rate_pkr=1200,
                working_days_per_month=1,
                payday_day_of_month=today.day,
            )
        )
        await diary.upsert_alert(
            Alert(
                alert_id="test-alert",
                user_id=worker.uid,
                employment_id=job.employment_id,
                kind="repeated_partial",
                severity="info",
                dedupe_key="test-alert",
                message_key="repeated_partial",
                record_ids=[f"record-{i:03}" for i in range(70)],
            )
        )

    client.portal.call(setup)
    response = worker.request("POST", "/assistant/greeting", json={"event": "app_open"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["data"]["model_calls"] == 0
    facts = {fact["key"]: fact for fact in payload["data"]["facts"]}
    assert {"month_outstanding", "next_payday", "active_alert"} <= set(facts)
    assert len(facts["active_alert"]["source_record_ids"]) == 70
    openapi = client.get("/openapi.json").json()
    schema = openapi["paths"]["/api/v1/assistant/greeting"]["post"]["responses"]["200"]["content"]["application/json"][
        "schema"
    ]
    Draft202012Validator({**schema, "components": openapi["components"]}).validate(payload)


def test_pending_review_copy_follows_saved_language_without_rewriting_the_proposal(app_client, worker):
    today = pakistan_today()
    seed_for(app_client, worker, Case(today, (), (), None))
    worker.send("PATCH", "/profile/consents", {"consents": {"store_profile_details": True}})
    item = pending(worker.uid, 1)
    item.reply_language = Language.URDU
    item.change.payload = {"display_name": "Fictional Worker"}
    client, repo, _ = app_client
    client.portal.call(repo.save_confirmation, item)
    memory = {"categories": ["pending_actions"]}
    worker.send("PATCH", "/preferences", {"language": "pa", "script": "native"})
    (view,) = worker.get("/assistant/memory", params=memory)["pending_actions"]
    assert view["confirmation_id"] == item.confirmation_id
    assert view["change"]["payload"] == item.change.payload
    assert view["change"]["summary_for_user"] != item.change.summary_for_user
    assert "Fictional Worker" in view["change"]["summary_for_user"]
    assert "اپنا ناں" in view["change"]["summary_for_user"]
    worker.send("PATCH", "/preferences", {"language": "en", "script": "native"})
    (view,) = worker.get("/assistant/memory", params=memory)["pending_actions"]
    assert "Fictional Worker" in view["change"]["summary_for_user"]
    assert "the name you gave me" in view["change"]["summary_for_user"]
