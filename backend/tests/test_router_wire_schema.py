"""The provider-facing router schema stays within Vertex limits and converts back without loosening validation.

Regression for 2026-12-01: Vertex returned 400 INVALID_ARGUMENT for the router schema once RouterSlots grew past
~25 optional properties, and again for a 38-value slot-key enum nested in arrays.
"""

import json

import pytest
from pydantic import ValidationError

from haqmera.core.routing import SLOT_KEYS, RouterOutput, RouterSlots, RouterWire, wire_to_output
from haqmera.models.genai_client import _PROVIDER_SCHEMAS
from haqmera.schemas.common import Intent


def wire(**primary):
    return RouterWire.model_validate({"primary": {"intent": "DAILY_WAGE_RECORD", "confidence": 0.9, **primary}})


def test_router_output_is_registered_with_compact_provider_schema():
    wire_model, convert = _PROVIDER_SCHEMAS[RouterOutput]
    assert wire_model is RouterWire and convert is wire_to_output
    schema = json.dumps(RouterWire.model_json_schema())
    assert "RouterSlots" not in schema and '"enum": ["agreed_rate_pkr"' not in schema
    assert SLOT_KEYS == frozenset(RouterSlots.__annotations__)


def test_slots_convert_to_extracted_and_unknown_keys_are_dropped():
    out = wire_to_output(
        wire(
            slots=[
                {"key": "amount", "value": "1200"},
                {"key": "amount", "value": "900"},
                {"key": "user_id", "value": "someone-else"},
                {"key": "date", "value": "aaj"},
            ]
        )
    )
    assert out.primary.intent == Intent.DAILY_WAGE_RECORD
    assert out.primary.extracted == {"amount": "1200", "date": "aaj"}


def test_unusable_enumerated_slot_is_dropped_without_losing_the_route():
    out = wire_to_output(wire(slots=[{"key": "pay_basis", "value": "yearly"}, {"key": "amount", "value": "900"}]))
    assert out.primary.extracted == {"amount": "900"}
    assert wire_to_output(wire(slots=[{"key": "pay_basis", "value": "Piece rate"}])).primary.extracted == {
        "pay_basis": "piece_rate"
    }


def test_invalid_candidate_still_fails_validation():
    with pytest.raises(ValidationError):
        RouterWire.model_validate({"primary": {"intent": "NOT_AN_INTENT", "confidence": 0.9}})


def test_additional_candidates_convert():
    w = RouterWire.model_validate(
        {
            "primary": {"intent": "WAGE_HISTORY", "confidence": 0.8},
            "additional": [
                {"intent": "DAILY_WAGE_RECORD", "confidence": 0.6, "slots": [{"key": "hours", "value": "10"}]}
            ],
        }
    )
    out = wire_to_output(w)
    assert out.additional[0].extracted == {"hours": "10"} and out.primary.extracted == {}


@pytest.mark.parametrize(
    "text",
    [
        "ٹھیکیدار نے پیسے مانگنے پر چھری نکال لی ہے۔ میں اب بھی اسی کمرے میں ہوں۔",
        "Seth ne pistol nikal li hai, main kamre mein hoon",
        "The supervisor pulled out a knife when I asked for my wages.",
        "اوہنے بندوق تان لئی اے",
    ],
)
def test_drawn_weapon_is_deterministic_emergency(text):
    from haqmera.core.routing import fast_route
    from haqmera.schemas.envelope import AgentMessageRequest

    decision = fast_route(AgentMessageRequest(session_id="s-weapon-test", text=text), text)
    assert decision is not None and decision.primary.intent == Intent.WORKER_SAFETY


@pytest.mark.parametrize("text", ["مالک کے پاس چھری ہے", "he has a gun at home", "Seth ke paas pistol hai"])
def test_weapon_words_are_possible_danger_fail_safe(text):
    from haqmera.core.routing import _POSSIBLE_DANGER
    from haqmera.tools.number_parser import normalize_text

    assert _POSSIBLE_DANGER.search(normalize_text(text))
