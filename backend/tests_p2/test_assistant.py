import pytest

from evaluations.phase2.http import EMPLOYMENT_CONSENT, PROFILE_CONSENT, WAGE_CONSENT, assert_error, data
from haqmera.schemas.common import pakistan_today

from .support import JOB, grant_employment_consent

TOUR = "/assistant/tour"
PROGRESS = f"{TOUR}/progress"
JOBS = "/employment"
KNOWN_FEATURES = {"record_wage", "wage_history", "wage_check", "rights", "complaint", "help_centres", "records", "tour"}


@pytest.mark.parametrize(
    ("language", "script", "effective_script", "direction"),
    [
        ("ur", "native", "native", "rtl"),
        ("ur", "roman", "roman", "ltr"),
        ("pa", "roman", "native", "rtl"),
        ("en", "roman", "native", "ltr"),
    ],
)
def test_preferences_and_seven_localised_tour_steps(worker, fake_llm, language, script, effective_script, direction):
    saved = worker.send("PATCH", "/preferences", {"language": language, "script": script, "text_size": "extra_large"})
    assert worker.get("/preferences") == saved
    assert saved["preferences"]["script"] == effective_script
    assert saved["preferences"]["text_size"] == "extra_large"
    assert saved["preferences"]["language_confirmed"] is True
    assert saved["localisation"]["direction"] == direction
    assert saved["preferences"]["recommended_features"]
    assert set(saved["preferences"]["recommended_features"]) <= KNOWN_FEATURES
    tour = worker.get(TOUR)
    assert tour["state"] == "not_started" and tour["current_index"] == 0
    assert tour["localisation"] == saved["localisation"]
    steps = tour["steps"]
    assert [step["index"] for step in steps] == list(range(7))
    assert len({step["key"] for step in steps}) == 7
    for step in steps:
        assert step["title"] and step["text"] == step["speak_text"]
        assert any("\u0600" <= char <= "\u06ff" for char in step["text"]) == (direction == "rtl")
    assert not fake_llm.calls


def test_preferences_reject_unapproved_feature_lists(worker):
    assert_error(
        worker.request("PATCH", "/preferences", json={"recommended_features": ["arbitrary_action"]}),
        422,
        "VALIDATION_ERROR",
    )
    assert "arbitrary_action" not in worker.get("/preferences")["preferences"]["recommended_features"]


def test_tour_transitions_and_persistence(worker):
    for action, index, state, current in [
        ("play", None, "playing", 0),
        ("previous", None, "playing", 0),
        ("next", None, "playing", 1),
        ("pause", None, "paused", 1),
        ("next", None, "playing", 2),
        ("previous", None, "playing", 1),
        ("replay", 0, "playing", 0),
        ("skip", None, "skipped", 0),
        ("play", 6, "playing", 6),
        ("next", None, "completed", 6),
        ("replay", 2, "playing", 2),
        ("complete", None, "completed", 6),
    ]:
        body = {"action": action, **({"index": index} if index is not None else {})}
        progress = worker.send("POST", PROGRESS, body)
        assert (progress["state"], progress["current_index"]) == (state, current)
        assert worker.get(TOUR) == progress


@pytest.mark.parametrize("index", [-1, 7, 21])
def test_tour_rejects_invalid_index_without_moving(worker, index):
    assert_error(worker.request("POST", PROGRESS, json={"action": "play", "index": index}), 422, "VALIDATION_ERROR")
    assert worker.get(TOUR)["current_index"] == 0


def test_employment_create_list_update_end_and_primary_mirroring(worker):
    assert_error(worker.request("POST", JOBS, json=JOB), 403, "CONSENT_REQUIRED")
    grant_employment_consent(worker)
    primary = worker.send("POST", JOBS, JOB, status=201)
    assert primary["user_id"] == worker.uid and primary["is_primary"] is True
    assert worker.get("/profile")["employment"]["agreed_rate_pkr"] == "1200.50"
    assert worker.get("/profile")["employment"]["city"] == "Lahore"
    secondary = worker.send("POST", JOBS, {**JOB, "district": "Kasur", "wage_amount_pkr": "1500"}, status=201)
    assert secondary["is_primary"] is False
    path = f"{JOBS}/{secondary['employment_id']}"
    updated = worker.request(
        "PATCH", path, headers={"If-Match": f'"{secondary["version"]}"'}, json={"is_primary": True}
    )
    promoted = data(updated)
    assert updated.headers["etag"] == f'"{promoted["version"]}"'
    assert promoted["version"] == secondary["version"] + 1
    assert [job["is_primary"] for job in worker.get(JOBS)] == [True, False]
    assert worker.get("/profile")["employment"]["city"] == "Kasur"
    assert worker.get("/profile")["employment"]["agreed_rate_pkr"] == "1500"
    assert_error(
        worker.request("PATCH", path, headers={"If-Match": str(secondary["version"])}, json={"district": "Okara"}),
        409,
        "CONFLICT",
    )
    assert worker.get(JOBS)[0] == promoted
    old_path = f"{JOBS}/{primary['employment_id']}"
    assert worker.send("PATCH", old_path, {"status": "ended"})["status"] == "ended"
    worker.send("PATCH", "/profile/consents", {"consents": {EMPLOYMENT_CONSENT: False}})
    assert_error(worker.request("PATCH", path, json={"district": "Okara"}), 403, "CONSENT_REQUIRED")


def test_employment_delete_removes_non_primary_job(worker):
    grant_employment_consent(worker)
    primary = worker.send("POST", JOBS, JOB, status=201)
    secondary = worker.send("POST", JOBS, {**JOB, "district": "Kasur"}, status=201)
    response = worker.request("DELETE", f"{JOBS}/{secondary['employment_id']}")
    assert response.status_code in {200, 204}, f"employment DELETE returned HTTP {response.status_code}"
    assert worker.get(JOBS) == [primary]
    assert worker.get("/profile")["employment"]["city"] == "Lahore"


def test_assistant_message_routes_explicit_actions_to_the_registered_agents(worker):
    capabilities = worker.get("/agent/capabilities")
    assert {item["name"]: item["implemented"] for item in capabilities} == {
        "PersonalAssistantAgent": True,
        "RightsResolutionAgent": True,
    }
    session = worker.send("POST", "/sessions", {}, status=201)
    for action, agent in [
        ("ONBOARDING", "PersonalAssistantAgent"),
        ("APP_TOUR", "PersonalAssistantAgent"),
        ("GENERAL_HELP", "PersonalAssistantAgent"),
        ("WORKER_SAFETY", "PersonalAssistantAgent"),
        ("LABOUR_RIGHTS", "RightsResolutionAgent"),
    ]:
        answer = worker.send("POST", "/assistant/message", {"session_id": session["session_id"], "action": action})
        assert answer["execution"]["model_calls"] == 0
        (result,) = answer["results"]
        assert result["agent"] == agent
        assert result["status"] in {"success", "needs_clarification"}, result
        assert result["error_code"] is None


@pytest.mark.parametrize(
    ("language", "script", "opening", "wage_readback", "hours_readback"),
    [
        ("ur", "native", "جی،", "1,200 روپے", "8 گھنٹے کام کیا"),
        ("ur", "roman", "Ji,", "1,200 rupay", "8 ghantay kaam kiya"),
        ("pa", "native", "جی،", "1,200 روپے", "8 گھنٹے کم کیتا"),
        ("en", "native", "Sure,", "Rs 1,200", "worked 8 hours"),
    ],
)
def test_profile_and_wage_proposals_read_back_details_before_approval(
    worker, language, script, opening, wage_readback, hours_readback
):
    worker.send("PATCH", "/profile/consents", {"consents": {PROFILE_CONSENT: True, WAGE_CONSENT: True}})
    worker.send("PATCH", "/preferences", {"language": language, "script": script})
    session_id = worker.send("POST", "/sessions", {}, status=201)["session_id"]
    name = "Amna Noor"
    cases = [
        ("PROFILE_UPDATE", {"display_name": name}, [name]),
        (
            "DAILY_WAGE_RECORD",
            {"work_date": pakistan_today().isoformat(), "amount_received_pkr": "1200", "hours_worked": "8"},
            [wage_readback, hours_readback],
        ),
    ]
    for action, payload, details in cases:
        path = "/profile" if action == "PROFILE_UPDATE" else "/wages"
        before = worker.get(path)
        proposed = worker.send(
            "POST", "/assistant/message", {"session_id": session_id, "action": action, "action_payload": payload}
        )
        assert proposed["status"] == "needs_confirmation" and proposed["execution"]["model_calls"] == 0
        pending = proposed["pending_confirmation"]
        readback = pending["change"]["summary_for_user"]
        assert readback == proposed["results"][0]["user_message"]
        assert readback.startswith(opening) and readback.endswith(("?", "؟"))
        assert all(detail in readback for detail in details)
        assert pending["change"]["requires_confirmation"] is True
        assert worker.get(path) == before
        approved = worker.send(
            "POST",
            "/agent/confirm",
            {"session_id": session_id, "confirmation_id": pending["confirmation_id"], "approved": True},
            headers={"Idempotency-Key": f"approve-{action.lower()}"},
        )
        assert approved["status"] == "success"
    assert worker.get("/profile")["display_name"] == name
    (record,) = worker.get("/wages")
    assert record["amount_received_pkr"] == "1200"
