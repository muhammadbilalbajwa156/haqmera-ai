"""Shared synthetic inputs and Phase 2 workflow helpers."""

from evaluations.phase2.http import EMPLOYMENT_CONSENT, PROFILE_CONSENT

START = "/onboarding/start"
ANSWER = "/onboarding/respond"
STATUS = "/onboarding/status"
CONFIRM = "/onboarding/confirm"

# Language choice is outside the question count. All other steps, including skipped optional ones, count.
STRUCTURED = [
    ("name", {"value": "Amna Noor"}),
    ("occupation", {"value": "factory_worker"}),
    ("province", {"value": "punjab"}),
    ("district", {"text": "Lahore"}),
    ("employment_type", {"value": "daily_wage"}),
    ("start_date", {"value": "2025-01-15"}),
    ("wage", {"value": {"amount": "1200.50", "period": "daily"}}),
    ("hours", {"value": 8}),
    ("payment_schedule", {"value": "weekly"}),
    ("weekly_holidays", {"skip": True}),
    ("employer", {"skip": True}),
]


def reach_review(worker):
    turn = worker.send("POST", START, {"language": "en"})
    for step, body in STRUCTURED:
        assert turn["step"] == step
        turn = worker.send("POST", ANSWER, body)
        assert turn["error"] is None
    assert turn["step"] == "review"
    return turn


JOB = {
    "occupation": "mason",
    "province": "punjab",
    "district": "Lahore",
    "employment_type": "daily_wage",
    "wage_amount_pkr": "1200.50",
    "wage_period": "daily",
    "hours_per_day": 8,
}


def grant_employment_consent(worker):
    worker.send("PATCH", "/profile/consents", {"consents": {EMPLOYMENT_CONSENT: True, PROFILE_CONSENT: True}})
