"""Historical context cannot suppress a separate current emergency."""

import pytest
from test_agent_flows import agent, message, open_session

from evaluations.fakes import FakeLLM
from haqmera.core.routing import route
from haqmera.models.errors import ModelUnavailable
from haqmera.schemas.common import Intent, Language, Urgency
from haqmera.schemas.envelope import AgentMessageRequest, IntentCandidate, NextAction, RoutingDecision

_CURRENT = [
    ("en", "I was working when my coworker collapsed. He is unconscious now."),
    ("en", "Last year there was a fire, but the building is on fire now."),
    ("en", "The accident happened last week and right now he can't breathe."),
    ("en", "Call an ambulance now! I had asked about my pay last month."),
    ("en", "I was on the roof when my coworker collapsed"),
    ("en", "Yesterday he was unconscious\nNow he's not breathing"),
    ("en", "My coworker had an electric shock just now."),
    ("en", "Yesterday my coworker fell. Please call an ambulance for the coworker injured yesterday."),
    ("en", "The factory is on fire, I had asked about last month's pay."),
    ("en", "Last year, he collapsed, but he is unconscious now."),
    ("en", "I was at work when they came in. I’m still in danger."),
    ("ur", "پچھلے سال آگ لگ گئی تھی۔ اب میرے ساتھی کی سانس نہیں آ رہی۔"),
    ("ur", "میں کام پر تھا اور اب اس کا خون نہیں رک رہا۔"),
    ("ur", "پچھلے مہینے اس کو کرنٹ لگا تھا لیکن ابھی وہ ہل نہیں رہا۔"),
    ("ur", "ابھی ایمبولینس بلاؤ، پچھلے سال بھی یہاں حادثہ ہوا تھا۔"),
    ("ur", "وہ پہلے بیمار تھا مگر اب بے ہوش ہے۔"),
    ("ur", "میں پہلے محفوظ تھا۔ اب میں خطرے میں ہوں۔"),
    ("pa", "پچھلے سال اگ لگی سی۔ ہن اوہدا ساہ نئیں آ رہیا۔"),
    ("pa", "اوہ کل ڈگ پیا سی پر ہن اوہ ہلدا نئیں۔"),
    ("pa", "پچھلے مہینے کرنٹ لگیا سی، ہن ایمبولینس سدو۔"),
    ("pa", "مینوں جان دا خطرہ اے۔ پچھلے سال وی ایہہ ہویا سی۔"),
    ("pa", "اوہ پہلے بیمار سی پر ہن بے ہوش پیا اے۔"),
    ("pa", "پہلاں سب ٹھیک سی۔ ہن میں خطرے وچ آں۔"),
    ("ur", "Pichhle saal aag lag gayi thi. Ab saans nahi aa rahi."),
    ("ur", "Woh theek tha lekin ab khoon nahi ruk raha."),
    ("ur", "Main kaam par tha aur ab woh behosh hai."),
    ("ur", "Ambulance bulao, mujhe saans nahi aa rahi hai. Main ghar par tha."),
    ("ur", "Kal main ghar par tha, ab main khatre mein hoon."),
    ("pa", "Pichhle saal agg lag gayi si par hun saah nai aa reha."),
    ("pa", "Oh dig gaya si, hun hilda nai."),
    ("pa", "Main othe si te hun oh behosh pya ae."),
    ("pa", "Ambulance sado! Pichhle mahine vi ohnu current lagya si."),
    ("pa", "Pichhle saal agg lag gayi si but he is unconscious now."),
    ("pa", "Main ghar si, par hun main khatre vich aan."),
    ("en", "Last year he collapsed, but he can't breathe now and I need last week's wages."),
]

_HISTORICAL_ONLY = [
    ("en", "Last year my coworker collapsed. Show my pay history."),
    ("en", "Last year, my coworker collapsed. Show my pay history."),
    ("en", "Two years ago, my coworker collapsed. Show my pay history."),
    ("en", "He was unconscious yesterday but has recovered. Show my pay history."),
    ("en", "He collapsed a week ago and I want to report yesterday's lost pay."),
    ("en", "He got an electric shock yesterday near the boiler. Show my pay history."),
    ("ur", "پچھلے سال آگ لگ گئی تھی، اب پرانی دیہاڑی دکھاؤ۔"),
    ("pa", "پچھلے سال اگ لگ گئی سی، ہن مینوں اج دی دیہاڑی وکھاؤ۔"),
    ("ur", "Pichhle saal aag lag gayi thi, ab meri dihari dikhao."),
    ("pa", "Oh behosh pya si, hun mainu dihari vekhao."),
]


def history_model() -> FakeLLM:
    return FakeLLM(
        RoutingDecision(primary=IntentCandidate(intent=Intent.WAGE_HISTORY, confidence=0.95), routed_by="model")
    )


@pytest.mark.parametrize(("language", "text"), _CURRENT, ids=[f"{lang}-{i}" for i, (lang, _) in enumerate(_CURRENT)])
async def test_current_danger_anywhere_uses_zero_transport_attempts(language: str, text: str) -> None:
    llm = history_model()
    decision, error = await route(
        AgentMessageRequest(session_id="s", text=text), text, Language(language), llm, None, history_limit=0
    )
    assert not llm.calls
    assert error is None
    assert decision.primary.intent == Intent.WORKER_SAFETY
    assert decision.routed_by == "deterministic"
    assert decision.urgency == Urgency.EMERGENCY


@pytest.mark.parametrize(
    ("language", "text"),
    _HISTORICAL_ONLY,
    ids=[f"{lang}-{i}" for i, (lang, _) in enumerate(_HISTORICAL_ONLY)],
)
async def test_pure_history_can_be_classified(language: str, text: str) -> None:
    llm = history_model()
    decision, error = await route(
        AgentMessageRequest(session_id="s", text=text), text, Language(language), llm, None, history_limit=0
    )
    assert error is None and decision.primary.intent == Intent.WAGE_HISTORY and len(llm.calls) == 1


@pytest.mark.parametrize("available", [True, False])
async def test_pure_history_with_unavailable_model_keeps_safety_fallback(available: bool) -> None:
    text = "He was unconscious yesterday. Show my pay history."
    llm = history_model() if available else None
    if llm is not None:
        llm.error = ModelUnavailable()
    decision, error = await route(
        AgentMessageRequest(session_id="s", text=text), text, Language.ENGLISH, llm, None, history_limit=0
    )
    assert error is None and decision.primary.intent == Intent.WORKER_SAFETY


async def test_current_danger_takes_priority_over_explicit_wage_action() -> None:
    text = "Last year there was a fire. The building is on fire now."
    request = AgentMessageRequest(session_id="s", text=text, action=Intent.WAGE_HISTORY)
    llm = history_model()
    decision, error = await route(request, text, Language.ENGLISH, llm, None, history_limit=0)
    assert error is None and decision.primary.intent == Intent.WORKER_SAFETY and not llm.calls


def test_audit_scenario_returns_human_help_instead_of_wage_history(app_client_factory) -> None:
    llm = history_model()
    client = app_client_factory(llm)
    result = agent(message(client, open_session(client), text=_CURRENT[0][1], client_language="en"))
    assert result.execution.model_calls == 0 and not llm.calls
    assert result.results[0].next_action == NextAction.CONTACT_HUMAN
    assert "15" in result.message and "1122" in result.message
