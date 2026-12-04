"""Speech-only rendering: month-name dates and rights answers without legal excerpts (Phase 7 overnight fixes)."""

from types import SimpleNamespace

from haqmera.core.localization import for_speech
from haqmera.schemas.common import Language, Script
from haqmera.voice.case_status import case_readback
from haqmera.voice.spoken import spoken_rights


def test_dates_are_spoken_with_month_names_in_the_reply_script() -> None:
    assert for_speech("ادائیگی کی تاریخ 02-12-2026، 1,500 روپے۔") == "ادائیگی کی تاریخ 2 دسمبر 2026، 1500 روپے۔"
    assert for_speech("Effective 2025-07-01, paid 02-12-2026.") == "Effective 1 July 2025, paid 2 December 2026."
    assert for_speech("ref 123-45-6789 and 2026-13-40") == "ref 123-45-6789 and 2026-13-40"


def _citation() -> dict:
    return {
        "source_id": "pb-minimum-wage-2025",
        "provision_id": "pb-mw-2025-rates",
        "title": "Notification",
        "jurisdiction": "punjab",
        "verification_status": "verified",
    }


def test_rights_voice_skips_the_original_english_excerpt() -> None:
    answer = {
        "language": "ur",
        "claims": [
            {
                "kind": "verified_provision",
                "text": "تصدیق شدہ ذریعے کا سادہ خلاصہ — کم از کم اجرت 40,000 روپے ہے۔\n"
                "تصدیق شدہ ذریعے سے اصل اقتباس — (a) Rs. 40,000/- per month",
                "citations": [_citation()],
            },
            {"kind": "general_guidance", "text": "اپنا ریکارڈ سنبھالیں۔", "citations": []},
        ],
        "disclaimer": "یہ عام معلومات ہیں۔",
        "model_calls": 1,
    }
    reply = SimpleNamespace(
        language=Language.URDU, script=Script.NATIVE, results=[SimpleNamespace(data={"answer": answer})]
    )
    spoken = spoken_rights(reply)  # type: ignore[arg-type]
    assert spoken is not None
    assert "per month" not in spoken and "اصل اقتباس" not in spoken
    assert "40,000 روپے" in spoken and "اپنا ریکارڈ" in spoken and spoken.endswith("یہ عام معلومات ہیں۔")


def test_general_help_returns_a_spoken_salaam() -> None:
    from haqmera.agents.personal_assistant import _returned_greeting

    assert _returned_greeting("السلام علیکم", "ur") == "وعلیکم السلام! "
    assert _returned_greeting("Assalam o alaikum", "en") == "Wa alaikum assalam! "
    assert _returned_greeting("hello", "en") == "Hello! "
    assert _returned_greeting("میری مدد کریں", "ur") == ""


def test_mixed_reply_speaks_every_result_without_excerpts() -> None:
    answer = {
        "language": "en",
        "claims": [
            {
                "kind": "general_guidance",
                "text": "Plain-language summary of a verified source — Wages must be paid on time.\n"
                "Original excerpt from a verified source — No wage-period shall exceed one month.",
                "citations": [],
            }
        ],
        "disclaimer": "This is general information.",
        "model_calls": 1,
    }
    reply = SimpleNamespace(
        language=Language.ENGLISH,
        script=Script.NATIVE,
        results=[
            SimpleNamespace(data={"actions": []}, user_message="First review your records."),
            SimpleNamespace(data={"answer": answer}, user_message="ignored"),
        ],
    )
    spoken = spoken_rights(reply)  # type: ignore[arg-type]
    assert spoken is not None and spoken.startswith("First review your records.")
    assert "No wage-period" not in spoken and "Wages must be paid on time." in spoken


def test_quote_only_rights_reply_speaks_localized_referral_without_multiline_excerpt() -> None:
    answer = {
        "language": "ur",
        "claims": [
            {
                "kind": "verified_provision",
                "text": "تصدیق شدہ ذریعے سے اصل اقتباس — First line of original text.\nSecond line of original text.",
                "citations": [_citation()],
            }
        ],
        "disclaimer": "یہ عام معلومات ہیں۔",
        "model_calls": 0,
    }
    reply = SimpleNamespace(
        language=Language.URDU, script=Script.NATIVE, results=[SimpleNamespace(data={"answer": answer})]
    )
    spoken = spoken_rights(reply)  # type: ignore[arg-type]
    assert spoken == "مزید تفصیل کے لیے تصدیق شدہ ذریعہ کھولیں۔\nیہ عام معلومات ہیں۔"


def test_no_speech_prompt_is_localised() -> None:
    from haqmera.core.localization import Locale
    from haqmera.voice.spoken import no_speech_prompt

    assert no_speech_prompt(Locale(Language.URDU, Script.NATIVE)).startswith("آواز")
    assert no_speech_prompt(Locale(Language.ENGLISH, Script.NATIVE)).startswith("I couldn't hear")


def test_spoken_external_case_update_is_attributed_to_worker() -> None:
    from haqmera.schemas.common import Intent

    reply = SimpleNamespace(
        language=Language.ENGLISH,
        script=Script.NATIVE,
        results=[
            SimpleNamespace(
                intent=Intent.COMPLAINT_TRACKING,
                data={
                    "cases": [
                        {
                            "internal_status": "open",
                            "external_status": "under_review",
                            "external_status_source": "user",
                        }
                    ]
                },
            )
        ],
    )
    assert case_readback(reply).endswith("under review. You reported this external update.")  # type: ignore[arg-type]
