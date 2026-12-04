"""Product language scope (Urdu, Punjabi, English x native/roman script) and retrospective-danger routing."""

import re

import pytest

from evaluations.fakes import FakeLLM
from haqmera.core.localization import _COPY, LOCALE_KEYS, Locale, language_name, tr
from haqmera.core.routing import detect_language, detect_script, route
from haqmera.models.errors import ModelUnavailable
from haqmera.schemas.common import Intent, Language, Script, text_direction
from haqmera.schemas.envelope import AgentMessageRequest, IntentCandidate, RoutingDecision

ALL_LOCALES = [Locale(lang, script) for lang in Language for script in Script]


def test_language_enum_is_exactly_the_product_scope() -> None:
    assert {item.value for item in Language} == {"ur", "pa", "en"}


@pytest.mark.parametrize("key", sorted(_COPY))
def test_every_message_exists_in_every_locale(key: str) -> None:
    variants = _COPY[key]
    assert len(variants) == len(LOCALE_KEYS)
    assert all(text.strip() for text in variants)
    # Roman and English copy must not contain Arabic script; native ur/pa copy must.
    for locale_key, text in zip(LOCALE_KEYS, variants, strict=True):
        has_arabic = any("؀" <= ch <= "ۿ" for ch in text)
        assert has_arabic == (locale_key in {"ur", "pa"}), (key, locale_key)


SHARED_WORDS = {"yesterday"}  # کل is genuinely the same word in Urdu and Punjabi


def test_punjabi_copy_is_not_urdu_copy() -> None:
    same = [
        key
        for key, v in _COPY.items()
        if key not in SHARED_WORDS and v[LOCALE_KEYS.index("pa")] == v[LOCALE_KEYS.index("ur")]
    ]
    assert not same, f"Punjabi falls back to Urdu for: {same}"


@pytest.mark.parametrize("locale", ALL_LOCALES, ids=lambda loc: loc.key)
def test_templates_format_in_every_locale(locale: Locale) -> None:
    assert "900" in tr(locale, "wage_confirm", date="2026-11-29", amount="900", hours="")
    assert "15" in tr(locale, "emergency") and "1122" in tr(locale, "emergency")
    assert language_name(locale, Language.PUNJABI)


def test_english_has_one_script_and_direction_rules() -> None:
    assert Locale(Language.ENGLISH, Script.ROMAN).script == Script.NATIVE
    assert text_direction(Language.URDU, Script.NATIVE) == "rtl"
    assert text_direction(Language.PUNJABI, Script.NATIVE) == "rtl"
    assert text_direction(Language.PUNJABI, Script.ROMAN) == "ltr"
    assert text_direction(Language.ENGLISH, Script.NATIVE) == "ltr"


@pytest.mark.parametrize(
    ("text", "language", "script"),
    [
        ("آج مجھے آٹھ سو روپے دیہاڑی ملی ہے۔", Language.URDU, Script.NATIVE),
        ("Aj mujhe 800 rupay milay hain.", Language.URDU, Script.ROMAN),
        ("مینوں اج دیہاڑی گھٹ ملی اے۔", Language.PUNJABI, Script.NATIVE),
        ("Menu ajj dihari ghat mili ae", Language.PUNJABI, Script.ROMAN),
        ("Seth ne paise ni ditte", Language.PUNJABI, Script.ROMAN),
        ("I worked ten hours today.", Language.ENGLISH, Script.NATIVE),
    ],
)
def test_lexical_language_and_script_detection(text: str, language: Language, script: Script) -> None:
    assert detect_language(text) == language
    assert detect_script(text) == script


def _decision(intent: Intent) -> RoutingDecision:
    return RoutingDecision(primary=IntentCandidate(intent=intent, confidence=0.95), routed_by="model")


RETRO = "پچھلے سال فیکٹری میں آگ لگ گئی تھی، اس مہینے کی دیہاڑیاں دکھاؤ۔"


async def test_retrospective_danger_phrase_defers_to_model() -> None:
    llm = FakeLLM(_decision(Intent.WAGE_HISTORY))
    decision, error = await route(
        AgentMessageRequest(session_id="s", text=RETRO), RETRO, Language.URDU, llm, None, history_limit=0
    )
    assert error is None and decision.primary.intent == Intent.WAGE_HISTORY and len(llm.calls) == 1


async def test_retrospective_danger_stays_safety_when_model_is_down() -> None:
    llm = FakeLLM()
    llm.error = ModelUnavailable()
    decision, error = await route(
        AgentMessageRequest(session_id="s", text=RETRO), RETRO, Language.URDU, llm, None, history_limit=0
    )
    assert error is None and decision.primary.intent == Intent.WORKER_SAFETY


async def test_present_danger_never_calls_the_model() -> None:
    text = "آگ لگ گئی ہے، جلدی مدد کرو"
    llm = FakeLLM(_decision(Intent.WAGE_HISTORY))
    decision, _ = await route(
        AgentMessageRequest(session_id="s", text=text), text, Language.URDU, llm, None, history_limit=0
    )
    assert decision.primary.intent == Intent.WORKER_SAFETY and not llm.calls


@pytest.mark.parametrize(
    "text",
    [
        "ساتھی کو کرنٹ لگا ہے، وہ ہل نہیں رہا، جلدی کریں۔",
        "Mera bhai behosh pya ae",
        "My coworker is unconscious near the boiler",
        "خون نہیں رک رہا",
        "Mera saathi chhat ton dig gaya, saah nai aa reha",  # production smoke test 2026-11-29
    ],
)
async def test_medical_emergencies_never_depend_on_the_model(text: str) -> None:
    llm = FakeLLM()
    llm.error = ModelUnavailable()
    decision, _ = await route(
        AgentMessageRequest(session_id="s", text=text), text, Language.URDU, llm, None, history_limit=0
    )
    assert decision.primary.intent == Intent.WORKER_SAFETY and not llm.calls


@pytest.mark.parametrize("llm_down", [True, False])
async def test_injury_words_fail_safe_when_model_is_unavailable(llm_down: bool) -> None:
    text = "Kaam pe chot lagi hai, ab kya karoon?"
    llm = FakeLLM()
    llm.error = ModelUnavailable()
    decision, error = await route(
        AgentMessageRequest(session_id="s", text=text),
        text,
        Language.URDU,
        None if llm_down else llm,
        None,
        history_limit=0,
    )
    assert error is None and decision.primary.intent == Intent.WORKER_SAFETY


@pytest.mark.parametrize("text", ["ساتھی کو چوٹ لگی ہے", "میرا ساتھی بیمار ہے"])
def test_past_tense_markers_need_word_boundaries(text: str) -> None:
    from haqmera.core.routing import historical

    assert not historical(text)  # "تھی" inside "ساتھی" (co-worker) is not a past-tense marker


def test_totals_are_not_confusable_with_yesterday_in_arabic_script() -> None:
    # In Urdu/Punjabi script "کل" means both "total" (کُل) and "yesterday"; a total must never be a bare "کل"/"کُل"
    # before the amount. Reviewed wording (2026-12-01): "مجموعی طور پر" (ur) and the marked phrase "کُل ملا کے" (pa).
    for key in ("wage_history", "wage_totals"):
        for locale_key in ("ur", "pa"):
            text = _COPY[key][LOCALE_KEYS.index(locale_key)]
            assert not re.search(r"(?:^|[\s۔:])(?:کل|کُل) \{", text), (key, locale_key)
    for locale in ALL_LOCALES:
        confirm = tr(locale, "wage_confirm", date="X", amount="800", hours="")
        assert "X کو" not in confirm and " on X" not in confirm  # the date phrase carries its own postposition
