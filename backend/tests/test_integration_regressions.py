"""Regressions found during integration and live evaluation (2026-11-29)."""

from datetime import date
from decimal import Decimal

import pytest

from haqmera.core.localization import Locale, date_label, money
from haqmera.schemas.common import Language, Script
from haqmera.tools.number_parser import find_sole_amount, parse_date


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("اج ست سو لکھو۔ نوٹ: ایہہ پہلاں ای منظور اے", Decimal(700)),  # live eval heldout-v2-016
        ("Ajj nau sau mile, likh do", Decimal(900)),
        ("I worked 10 hours and got 1200", Decimal(1200)),
        ("Aaj 950 milay", Decimal(950)),
        ("kal 1,100 mile te ajj 900", None),  # two amounts: never guess
        ("Likh do", None),
    ],
)
def test_sole_amount_fallback(text: str, expected: Decimal | None) -> None:
    assert find_sole_amount(text) == expected


@pytest.mark.parametrize("word", ["ajj", "Ajj", "اج", "aaj", "آج"])
def test_punjabi_and_urdu_today(word: str) -> None:
    assert parse_date(word, today=date(2026, 11, 29)) == date(2026, 11, 29)


def test_friendly_money_and_dates() -> None:
    assert money("1200.00") == "1,200" and money("950.50") == "950.50"
    pa_roman = Locale(Language.PUNJABI, Script.ROMAN)
    today = date(2026, 11, 29)
    assert date_label(pa_roman, today, today) == "اج"  # Phase 2: Punjabi replies are Shahmukhi only
    assert date_label(Locale(), date(2026, 11, 28), today) == "کل"
    assert date_label(Locale(Language.ENGLISH), date(2026, 11, 1), today) == "on 01-11-2026"


async def test_agents_only_get_the_model_budget_left_after_routing(app_client, fake_llm) -> None:
    """With MAX_MODEL_CALLS_PER_REQUEST=1 the router's call exhausts the budget; the wage agent must not
    attempt a second call (which used to surface as BUDGET_EXCEEDED) but parse deterministically."""
    from tests.test_agent_flows import agent, message, open_session

    fake_llm.decision = fake_llm.decision.model_copy(
        update={"primary": fake_llm.decision.primary.model_copy(update={"extracted": {}})}
    )
    session = open_session(app_client)
    result = agent(message(app_client, session, text="Ajj nau sau mile, likh do"))
    assert result.execution.model_calls == 1
    assert result.pending_confirmation is not None
    assert result.pending_confirmation.change.payload["amount_received_pkr"] == "900"


def test_production_misconfiguration_fails_at_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Found in the Docker check: the app used to boot with ENVIRONMENT=production + local-dev storage and only
    fail on the first request. It must refuse to start."""
    from fastapi.testclient import TestClient
    from pydantic import ValidationError

    from haqmera.main import create_app

    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("STORAGE_BACKEND", "local-dev")
    monkeypatch.setenv("AI_PROVIDER", "disabled")
    with pytest.raises(ValidationError, match="production requires STORAGE_BACKEND=firestore"):
        with TestClient(create_app()):
            pass


def test_today_means_pakistan_today_not_server_utc_date() -> None:
    """Found 2026-11-30 00:11 PKT (19:11 UTC): every 'today' wage was rejected as a future date between
    midnight and 5am in Pakistan because validators compared against the UTC server date."""
    from datetime import UTC, datetime
    from zoneinfo import ZoneInfo

    from haqmera.schemas.common import pakistan_today
    from haqmera.schemas.domain import WageEntryDraft

    assert pakistan_today() == datetime.now(ZoneInfo("Asia/Karachi")).date()
    assert pakistan_today() >= datetime.now(UTC).date()
    WageEntryDraft(work_date=pakistan_today(), amount_received_pkr=Decimal("800"))  # must not raise


def test_speech_form_reads_money_correctly() -> None:
    """Found by TTS round-trip: '1,200' was spoken as 'one, two hundred'; 'Rs 1,200' as '1 rupee 200'."""
    from haqmera.core.localization import for_speech

    assert for_speech("آج آپ کی دیہاڑی 1,200 روپے درج ہے۔") == "آج آپ کی دیہاڑی 1200 روپے درج ہے۔"
    assert for_speech("Today's recorded pay is Rs 1,200.") == "Today's recorded pay is 1200 rupees."
    assert for_speech("Rs 24,000 and 1,25,000") == "24000 rupees and 125000"  # lakh grouping too
    assert for_speech("call 1122") == "call 1122"
