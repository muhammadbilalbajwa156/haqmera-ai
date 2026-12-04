import pytest

from evaluations.phase3.run_diary_nl_eval import evaluate, scenarios
from haqmera.config import Settings
from haqmera.schemas.common import Intent

SETTINGS = Settings(_env_file=None, ai_provider="disabled", environment="test", max_model_calls_per_request=1)
CASES = {case.id: case for case in scenarios()}


@pytest.mark.parametrize(
    ("case_id", "slots"),
    [
        ("diary-nl-006", {"diary_kind": "work_day_payment", "date": "yesterday", "hours": "8", "amount": "1100"}),
        (
            "diary-nl-006",
            {"diary_kind": "work_day_payment", "work_date": "today", "payment_date": "yesterday", "amount": "1100"},
        ),
        ("diary-nl-014", {"diary_kind": "absence", "date": "آج"}),
        ("diary-nl-015", {"diary_kind": "holiday", "date": "اج"}),
        ("diary-nl-019", {"diary_kind": "overtime", "date": "اج", "overtime_hours": "تن گھنٹے"}),
        ("diary-nl-019", {"diary_kind": "overtime", "date": "اج", "overtime_hours": "3"}),
        ("diary-nl-037", {"diary_kind": "work_day", "date": "today"}),
        ("diary-nl-038", {"diary_kind": "work_day", "date": "Aaj", "hours": "8", "job": "Workshop par"}),
        (
            "diary-nl-050",
            {"diary_kind": "work_day_payment", "work_date": "yesterday", "date": "yesterday", "amount": "1200"},
        ),
        (
            "diary-nl-050",
            {"diary_kind": "work_day_payment", "work_date": "yesterday", "payment_date": "yesterday", "amount": "1200"},
        ),
        ("diary-nl-050", {"diary_kind": "work_day_payment", "amount": "1200"}),
    ],
)
async def test_diary_edge_cases_with_model_like_slots(case_id, slots):
    case = CASES[case_id]
    compound = slots["diary_kind"] == "work_day_payment"
    case = case.model_copy(
        update={
            "mock_intent": Intent.DAILY_WAGE_RECORD if compound else case.mock_intent,
            "mock_slots": slots,
            "jobs": [name.swapcase() for name in case.jobs],
            "retry": case_id == "diary-nl-006",
        }
    )
    result = await evaluate(case, SETTINGS, None)
    assert result["passed"], result


async def test_diary_matching_duplicate_job_names_still_requires_selection():
    case = CASES["diary-nl-036"].model_copy(
        update={
            "text": "Log my attendance at the bakery today.",
            "locale": "en",
            "mock_slots": {"diary_kind": "work_day", "date": "today"},
            "jobs": ["Bakery", "BAKERY"],
        }
    )
    result = await evaluate(case, SETTINGS, None)
    assert result["passed"], result


async def test_diary_does_not_use_the_requested_logging_date_for_the_payment():
    case = CASES["diary-nl-050"].model_copy(
        update={
            "text": "I worked 8 hours yesterday and got 1200 rupees. Log both today.",
            "mock_slots": CASES["diary-nl-050"].mock_slots | {"payment_date": "today"},
        }
    )
    result = await evaluate(case, SETTINGS, None)
    assert result["passed"], result


async def test_diary_does_not_treat_a_clock_time_as_hours_worked():
    case = CASES["diary-nl-009"].model_copy(
        update={
            "text": "I started work at 8 today. Record that I worked.",
            "mock_slots": {"diary_kind": "work_day", "date": "today", "hours": "8"},
            "status": "needs_clarification",
            "missing": ["hours_worked"],
            "records": [],
        }
    )
    result = await evaluate(case, SETTINGS, None)
    assert result["passed"], result
