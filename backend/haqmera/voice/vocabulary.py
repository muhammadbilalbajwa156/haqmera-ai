"""Public wage vocabulary for per-request Chirp 2 adaptation."""

from haqmera.schemas.common import Language

WAGE_PHRASES: dict[Language, tuple[str, ...]] = {
    Language.URDU: (
        "پندرہ سو",
        "بارہ سو",
        "ساڑھے بارہ سو",
        "دیہاڑی",
        "ٹھیکیدار",
        "تنخواہ",
        "اوور ٹائم",
        "مزدوری",
        "بقایا اجرت",
        "آجر",
        "مستری",
        "درزی",
    ),
    Language.PUNJABI: (
        "پندراں سو",
        "باراں سو",
        "ساڈھے باراں سو",
        "دیہاڑی",
        "ٹھیکیدار",
        "تنخواہ",
        "اوور ٹائم",
        "سوموار",
        "چھنچھر",
        "ایتوار",
        "مزدوری",
        "راج مستری",
        "درزی",
        "کارخانہ",
    ),
    Language.ENGLISH: (
        "barah sau",
        "pandrah sau",
        "sarhe barah sau",
        "daily wage",
        "overtime",
        "contractor",
        "thekedar",
        "salary",
        "mason",
        "tailor",
        "factory worker",
    ),
}


def wage_adaptation(language: Language) -> dict:
    return {
        "phraseSets": [
            {"inlinePhraseSet": {"phrases": [{"value": term, "boost": 5.0} for term in WAGE_PHRASES[language]]}}
        ]
    }
