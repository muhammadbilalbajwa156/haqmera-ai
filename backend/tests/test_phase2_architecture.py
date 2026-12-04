"""Phase 2 architecture rules from the product brief, enforced as tests."""

from haqmera.agents.registry import default_registry
from haqmera.assistant import copy
from haqmera.core.localization import LOCALE_KEYS, Locale
from haqmera.schemas.assistant import Preferences
from haqmera.schemas.common import Intent, Language, Script

ROUTER_ONLY = {Intent.CLARIFICATION_REQUIRED, Intent.UNSUPPORTED_REQUEST}


def test_exactly_three_runtime_ai_agents() -> None:
    """HaqMeraCore (root, not a registered specialist) + PersonalAssistantAgent + RightsResolutionAgent."""
    names = sorted(r.name for r in default_registry().registrations())
    assert names == ["PersonalAssistantAgent", "RightsResolutionAgent"]


def test_every_actionable_intent_has_exactly_one_owner() -> None:
    registry = default_registry()
    owners = {i: registry.for_intent(i) for i in Intent if i not in ROUTER_ONLY}
    assert all(owner is not None for owner in owners.values()), [i for i, o in owners.items() if o is None]


def test_rights_resolution_is_implemented_with_one_specialist_model_call() -> None:
    reg = next(r for r in default_registry().registrations() if r.name == "RightsResolutionAgent")
    assert reg.implemented and reg.policy == "model_assisted"
    assert reg.max_model_calls == 1


def test_launch_languages_and_punjabi_shahmukhi_only() -> None:
    assert {lang.value for lang in Language} == {"ur", "en", "pa"}
    assert Locale(Language.PUNJABI, Script.ROMAN).script == Script.NATIVE
    assert Preferences(language="pa", script="roman").script == Script.NATIVE
    assert "pa-roman" not in LOCALE_KEYS


def test_assistant_copy_complete_in_every_locale() -> None:
    tables = [copy.QUESTIONS, copy.ERRORS, copy.GREETING, copy.ACTION_LABELS, copy.FIELD_LABELS]
    for table in tables:
        for key, variants in table.items():
            assert len(variants) == len(LOCALE_KEYS) and all(v.strip() for v in variants), key
    for group, options in copy.OPTIONS.items():
        for value, labels in options.items():
            assert len(labels) == len(LOCALE_KEYS), (group, value)
    for _key, _action, title, text in copy.TOUR:
        assert len(title) == len(text) == len(LOCALE_KEYS)


def test_default_welcome_is_urdu() -> None:
    assert copy.pick(copy.QUESTIONS, "language", Locale()).startswith("السلام علیکم! میں حق میرا ہوں")
