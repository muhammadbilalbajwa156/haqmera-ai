"""The typed assistant answers templated personal questions through the production repository wrapper."""

from evaluations.phase2.http import EMPLOYMENT_CONSENT, PROFILE_CONSENT

from .support import CONFIRM, reach_review


def test_templated_personal_answers_succeed_through_the_api(worker):
    reach_review(worker)
    worker.send(
        "POST",
        CONFIRM,
        {
            "approved": True,
            "consents": {EMPLOYMENT_CONSENT: True, PROFILE_CONSENT: True, "store_wage_records": True},
        },
    )
    session = worker.send("POST", "/voice/session", {"language": "en"})["session_id"]
    for question, expected in (
        ("What is my daily wage?", "1,200.50 rupees"),
        ("How much money is still owed to me this month?", "outstanding"),
        ("What city do I work in?", "Lahore"),
        ("میں کس شہر میں کام کرتا ہوں؟", "Lahore"),
    ):
        out = worker.send(
            "POST",
            "/assistant/message",
            {"session_id": session, "text": question, "source": "text", "client_language": "en"},
        )
        assert out["status"] == "success", question
        assert expected in out["message"], question
