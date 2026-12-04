"""Worker-facing copy in four locales. Native-speaker review pending."""

from haqmera.core.localization import Locale

_COPY = {
    "found": (
        "{name}۔ میں نقشے پر راستہ دکھا سکتا ہوں۔",
        "{name}. Main naqshe par rasta dikha sakta hoon.",
        "{name}۔ میں نقشے تے راہ وکھا سکدا آں۔",
        "{name}. I can open directions.",
    ),
    "no_match": (
        "یہاں کسی متعلقہ دفتر کا پتہ تصدیق شدہ نہیں ملا۔",
        "Yahan kisi mutaliqa daftar ka pata tasdeeq shuda nahin mila.",
        "ایتھے کسے متعلقہ دفتر دا تصدیق شدہ پتا نہیں لبھا۔",
        "I couldn't find a verified office for this search.",
    ),
    "needs_district": (
        "قریب دفتر ڈھونڈنے کے لیے اپنا ضلع بتائیں۔",
        "Qareeb madad dhoondne ke liye apna zila batayen.",
        "نیڑے مدد لبھن لئی اپنا ضلع دسو۔",
        "Tell me your district so I can look for an office.",
    ),
    "routes_unavailable": (
        "ابھی فاصلہ معلوم نہیں ہو سکا۔ دفتر ڈھونڈنے کے لیے اپنا ضلع بتائیں۔",
        "Abhi fasla maloom nahin ho saka. Daftar dhoondne ke liye apna zila batayen.",
        "ہن فاصلہ پتا نہیں لگ سکیا۔ دفتر لبھن لئی اپنا ضلع دسو۔",
        "I couldn't estimate distances. Tell me your district so I can look for an office.",
    ),
    "emergency": (
        "پنجاب میں ایمرجنسی ہو تو پولیس کے لیے {police} اور ریسکیو کے لیے {rescue} پر کال کریں۔",
        "Punjab mein emergency ho to police ke liye {police} aur rescue ke liye {rescue} par call karein.",
        "پنجاب وچ ایمرجنسی ہووے تے پولیس لئی {police} تے ریسکیو لئی {rescue} تے فون کرو۔",
        "In a Punjab emergency, call {police} for police or {rescue} for rescue.",
    ),
    "police": ("پولیس", "Police", "پولیس", "Police"),
    "rescue": ("ریسکیو", "Rescue", "ریسکیو", "Rescue"),
    "directions": ("راستہ دیکھیں", "Rasta dekhein", "راہ ویکھو", "Open directions"),
    "distance": (
        "گاڑی سے اندازاً {distance} کلومیٹر",
        "Gaari se taqreeban {distance} kilometer",
        "گڈی نال لگ بھگ {distance} کلومیٹر",
        "About {distance} km by car",
    ),
}


def say(locale: Locale, key: str, **values: str) -> str:
    return _COPY[key][("ur", "ur-roman", "pa", "en").index(locale.key)].format(**values)
