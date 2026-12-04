"""Worker-facing templates for deterministic outcomes, in every supported (language, script) locale.

Replies use native Urdu, Roman Urdu, Shahmukhi Punjabi or English. Roman Punjabi is supported for input.
Copy is short, concrete and low-literacy friendly. Punjabi copy needs native-speaker review before launch. Every key exists in all four reply locales.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

from haqmera.schemas.common import (
    DEFAULT_LANGUAGE,
    DEFAULT_SCRIPT,
    ErrorCode,
    Language,
    Script,
    pakistan_today,
    text_direction,
)


@dataclass(frozen=True, slots=True)
class Locale:
    language: Language = DEFAULT_LANGUAGE
    script: Script = DEFAULT_SCRIPT

    def __post_init__(self) -> None:
        if self.language in {Language.ENGLISH, Language.PUNJABI} and self.script != Script.NATIVE:
            # English has one script; Punjabi replies are Shahmukhi only (Roman Punjabi is understood as input).
            object.__setattr__(self, "script", Script.NATIVE)

    @property
    def key(self) -> str:
        return self.language.value if self.script == Script.NATIVE else f"{self.language.value}-roman"

    @property
    def direction(self) -> str:
        return text_direction(self.language, self.script)


LOCALE_KEYS = ("ur", "ur-roman", "pa", "en")

# key -> (ur, ur-roman, pa, en). Punjabi output is Shahmukhi only (Phase 2 scope).
_COPY: dict[str, tuple[str, str, str, str]] = {
    "help": (
        "اپنی دیہاڑی درج کریں، پچھلی ادائیگیاں دیکھیں یا اپنا پروفائل بدلیں۔",
        "Apni dihari darj karein, pichli adaigiyan dekhein, ya profile badlein.",
        "اپنی دیہاڑی لکھواؤ، پچھلے پیسے ویکھو یا اپنا پروفائل بدلو۔",
        "You can record pay, check past payments, or update your profile.",
    ),
    "onboarding_open": (
        "آئیں، آپ کا تعارف مکمل کرتے ہیں۔ میں ایک ایک کر کے چند آسان سوال پوچھوں گا۔",
        "Aayein, aap ka taaruf mukammal karte hain. Main ek ek kar ke chand aasan sawal poochunga.",
        "آؤ، تہاڈا تعارف پورا کریے۔ میں اک اک کر کے کجھ سوکھے سوال پچھاں گا۔",
        "Let's set up your profile. I'll ask a few short questions, one at a time.",
    ),
    "tour_open": (
        "میں آپ کو ایپ کا مختصر تعارف سناتا ہوں۔ آپ کسی بھی وقت روک یا چھوڑ سکتے ہیں۔",
        "Main aap ko app ka mukhtasar taaruf sunata hoon. Aap kisi bhi waqt rok ya chhor sakte hain.",
        "میں تہانوں ایپ دا نکا جیہا تعارف سناندا آں۔ تسی کدے وی روک یا چھڈ سکدے او۔",
        "I'll give you a short tour of the app. You can pause or skip at any time.",
    ),
    "clarify": (
        "آپ کیا کرنا چاہتے ہیں؟",
        "Aap kya karna chahte hain?",
        "تسی کی کرنا چاہندے او؟",
        "What would you like to do?",
    ),
    "unsupported": (
        "معاف کیجیے، میں اس کام میں مدد نہیں کر سکتا۔ آپ اپنی دیہاڑی، حاضری، پروفائل یا اپنے حقوق کے بارے میں پوچھ سکتے ہیں۔",
        "Maaf kijiye, main is kaam mein madad nahi kar sakta. Aap apni dihari, hazri, profile ya apne huqooq ke baare mein pooch sakte hain.",
        "معاف کرنا، میں ایس کم وچ مدد نئیں کر سکدا۔ تسی اپنی دیہاڑی، حاضری، پروفائل یا اپنے حقاں بارے پچھ سکدے او۔",
        "Sorry, I can't help with that. You can ask me about your pay, attendance, profile or your rights.",
    ),
    "unimplemented": (
        "یہ سہولت ابھی دستیاب نہیں ہے۔",
        "Yeh sahulat abhi dastiyab nahi hai.",
        "ایہہ سہولت حالے موجود نئیں۔",
        "This feature is still being built.",
    ),
    "emergency": (
        "محفوظ ہو تو خطرے سے دور جائیں۔ پولیس کے لیے 15، طبی مدد یا آگ کے لیے 1122 پر کال کریں۔ کسی قریبی قابلِ اعتماد شخص سے مدد لیں۔",
        "Agar mehfooz ho to khatre se door jayen. Police ke liye 15, medical ya aag ki madad ke liye 1122 par call karein. Qareeb kisi se madad lein.",
        "جے محفوظ اے تے خطرے توں دور ہو جاؤ۔ پولیس لئی 15، ڈاکٹری مدد یا اگ لئی 1122 تے فون کرو۔ نیڑے کسے بھروسے والے بندے توں مدد لوو۔",
        "Move away from danger if you can do so safely. Call 15 for police or 1122 for medical or fire rescue. Ask someone nearby for help.",
    ),
    "wage_confirm": (
        "جی، آپ کو {date} {amount} روپے ملے{hours}۔ کیا یہ ادائیگی درج کر دوں؟",
        "Ji, aap ko {date} {amount} rupay milay{hours}. Kya yeh adaigi darj kar doon?",
        "جی، تہانوں {date} {amount} روپے ملے{hours}۔ کی ایہہ ادائیگی لکھ دیاں؟",
        "Sure, you received Rs {amount} {date}{hours}. Shall I record this payment?",
    ),
    "wage_hours": (
        "، اور آپ نے {hours} گھنٹے کام کیا",
        ", aur aap ne {hours} ghantay kaam kiya",
        "، تے تسی {hours} گھنٹے کم کیتا",
        " and worked {hours} hours",
    ),
    "wage_details": (
        "کتنے روپے ملے اور کس دن؟ اگر چاہیں تو کام کے گھنٹے بھی بتائیں۔",
        "Kitne rupay milay aur kis din? Chahein to kaam ke ghantay bhi batayein.",
        "کنے روپے ملے تے کیہڑے دن؟ چاہو تے کم دے گھنٹے وی دسو۔",
        "How many rupees did you get, and on which day? You can also tell me the hours worked.",
    ),
    "wage_saved": (
        "جی، آپ کی ادائیگی درج ہو گئی ہے۔",
        "Ji, aap ki adaigi darj ho gayi hai.",
        "جی، تہاڈی ادائیگی لکھی گئی اے۔",
        "Your payment has been recorded.",
    ),
    "wage_none": (
        "اس مدت میں کوئی تصدیق شدہ ادائیگی درج نہیں ہے۔",
        "Is arsay mein koi tasdeeq shuda adaigi darj nahi hai.",
        "ایس مدت وچ کوئی تصدیق شدہ ادائیگی درج نئیں ہوئی۔",
        "There are no confirmed payments for this period.",
    ),
    # New copy (Phase 1-7 audit): pending native-speaker review.
    "wage_diary_received": (
        "اس مدت میں آپ کو {received} روپے ملے۔ کتنے پیسے باقی ہیں، یہ جاننے کے لیے ڈائری میں اپنے کام کے دن درج کریں۔",
        "Is arsay mein aap ko {received} rupay milay. Kitne paise baqi hain, yeh jaanne ke liye diary mein apne kaam ke"
        " din darj karein.",
        "ایس مدت وچ تہانوں {received} روپے ملے۔ کنے پیسے رہندے نیں، ایہہ جانن لئی ڈائری وچ اپنے کم دے دن لکھو۔",
        "You received Rs {received} in this period. To see what is still owed, record your work days in the diary.",
    ),
    "wage_history": (
        "ادائیگیوں کی تعداد: {count}۔ مجموعی طور پر {received} روپے ملے۔",
        "Adaigiyon ki tadaad: {count}. Kul mila kar {received} rupay milay.",
        "ادائیگیاں دی گنتی: {count}۔ کُل ملا کے {received} روپے ملے نیں۔",
        "Payments: {count}. Total received: Rs {received}.",
    ),
    "wage_totals": (
        "مجموعی طور پر {received} روپے ملے۔ معاہدے کے مطابق {expected} روپے بنتے ہیں۔",
        "Kul mila kar {received} rupay milay. Moahiday ke mutabiq {expected} rupay bantay hain.",
        "کُل ملا کے {received} روپے ملے۔ طے کیتی مزدوری دے حساب نال {expected} روپے بندے نیں۔",
        "You received Rs {received}. Your agreed pay is Rs {expected}.",
    ),
    "wage_short": (
        "آپ کو طے شدہ اجرت سے {short} روپے کم ملے۔",
        "Aap ko tay shuda ujrat se {short} rupay kam milay.",
        "تہانوں طے کیتی مزدوری توں {short} روپے گھٹ ملے نیں۔",
        "You were paid Rs {short} less than agreed.",
    ),
    "wage_full": (
        "آپ کو طے شدہ رقم پوری مل گئی ہے۔",
        "Aap ko tay shuda raqam poori mil gayi hai.",
        "تہانوں طے کیتی ہوئی ساری رقم مل گئی اے۔",
        "You were paid the full agreed amount.",
    ),
    "wage_missing_contract": (
        "معاہدے کے مطابق رقم نکالنے کے لیے یہ معلومات چاہییں: {fields}۔",
        "Moahiday ke mutabiq raqam nikalne ke liye yeh maloomat chahiye: {fields}.",
        "طے شدہ رقم کڈھن لئی ایہہ معلومات چاہیدیاں نیں: {fields}۔",
        "To calculate your agreed pay, I need these details: {fields}.",
    ),
    "wage_piece": (
        "فی پیس اجرت کے حساب کی سہولت ابھی تیار ہو رہی ہے۔",
        "Fi piece ujrat ke hisaab ki sahulat abhi tayyar ho rahi hai.",
        "فی پیس مزدوری دے حساب دی سہولت ہجے تیار ہو رہی اے۔",
        "We’re still working on the piece-rate pay calculator.",
    ),
    "overtime_hours": (
        "طے شدہ اوقات سے زائد کام: {hours} گھنٹے۔",
        "Tay shuda auqat se zyada kaam: {hours} ghantay.",
        "طے شدہ ویلے توں ودھ کم: {hours} گھنٹے۔",
        "Hours worked beyond your agreed schedule: {hours}.",
    ),
    "onboarding": (
        "اپنا کام، طے شدہ اجرت اور کام کے گھنٹے بتائیں۔",
        "Apna kaam, tay shuda ujrat aur kaam ke ghantay batayein.",
        "اپنا کم، طے شدہ مزدوری تے کم دے گھنٹے دسو۔",
        "Tell me your job, agreed pay, and working hours.",
    ),
    "profile_show": (
        "یہ آپ کے پروفائل کی معلومات ہیں۔",
        "Yeh aap ke profile ki maloomat hain.",
        "ایہہ تہاڈے پروفائل دی معلومات نیں۔",
        "Here are your profile details.",
    ),
    "profile_invalid": (
        "پروفائل میں کیا بدلنا ہے؟ نئی معلومات بتائیں۔",
        "Profile mein kya badalna hai? Nayi maloomat batayen.",
        "پروفائل وچ کی بدلنا اے؟ نویں معلومات دسو۔",
        "What should I update in your profile? Tell me the new details.",
    ),
    "profile_confirm": (
        "جی، میں آپ کی پروفائل میں تبدیلی کر سکتا ہوں۔ کیا یہ تبدیلیاں محفوظ کر دوں؟",
        "Ji, main aap ki profile mein tabdeeli kar sakta hoon. Kya yeh tabdeeliyan mehfooz kar doon?",
        "جی، میں تہاڈا پروفائل بدل سکدا آں۔ کی ایہہ تبدیلیاں سانبھ دیاں؟",
        "Sure, I can update your profile. Shall I save these changes?",
    ),
    "profile_confirm_name": (
        "جی، آپ نے اپنا نام {name} بتایا ہے۔ کیا پروفائل میں یہ تبدیلیاں محفوظ کر دوں؟",
        "Ji, aap ne apna naam {name} bataya hai. Kya profile mein yeh tabdeeliyan mehfooz kar doon?",
        "جی، تسی اپنا ناں {name} دسیا اے۔ کی پروفائل وچ ایہہ تبدیلیاں سانبھ دیاں؟",
        "Sure, the name you gave me is {name}. Shall I save the changes to your profile?",
    ),
    "profile_saved": (
        "جی، آپ کی پروفائل میں تبدیلیاں محفوظ ہو گئی ہیں۔",
        "Ji, aap ki profile mein tabdeeliyan mehfooz ho gayi hain.",
        "جی، تہاڈے پروفائل وچ تبدیلیاں سانبھ لئیاں نیں۔",
        "Your profile has been updated.",
    ),
    "language_confirm": (
        "کیا آئندہ {language} میں جواب دیں؟",
        "Kya aainda {language} mein jawab dein?",
        "کی اگے توں جواب {language} وچ دیئیے؟",
        "Use {language} for future replies?",
    ),
    "language_saved": (
        "زبان محفوظ ہو گئی۔",
        "Zaban mehfooz ho gayi.",
        "بولی سانبھ لئی گئی۔",
        "Language preference saved.",
    ),
    "language_pick": (
        "آپ کون سی زبان چاہتے ہیں؟ اردو، پنجابی یا انگریزی؟",
        "Aap kaun si zaban chahte hain? Urdu, Punjabi ya English?",
        "تسی کیہڑی بولی چاہندے او؟ اردو، پنجابی یا انگریزی؟",
        "Which language would you like: Urdu, Punjabi or English?",
    ),
    "cancelled": (
        "تبدیلی منسوخ کر دی گئی۔",
        "Tabdeeli mansookh kar di gayi.",
        "تبدیلی رد کر دتی گئی۔",
        "Change cancelled.",
    ),
    "next_change": (
        "جب آپ تیار ہوں تو دوسری تبدیلی کی درخواست دوبارہ بھیجیں۔",
        "Jab aap tayyar hon to doosri tabdeeli ki darkhwast dobara bhejein.",
        "جدوں تسی تیار ہوؤ، دوجی تبدیلی دی درخواست فیر بھیجو۔",
        "Send the other change again when you're ready.",
    ),
    "forbidden": (
        "اس کام کی اجازت نہیں ہے۔",
        "Is kaam ki ijazat nahi hai.",
        "ایس کم دی اجازت نئیں۔",
        "This action is not allowed.",
    ),
    "consent": (
        "آپ کی اجرت کا ریکارڈ محفوظ کرنے کے لیے آپ کی اجازت چاہیے۔ اجازت دیں، پھر یہ درخواست دوبارہ بھیجیں۔",
        "Aap ki ujrat ka record mehfooz karne ke liye aap ki ijazat chahiye. Ijazat dein, phir yeh darkhwast dobara bhejein.",
        "تہاڈی مزدوری دا ریکارڈ سانبھن لئی تہاڈی اجازت چاہیدی اے۔ اجازت دیو، فیر ایہہ درخواست بھیجو۔",
        "I need your permission to save your pay records. Allow it, then send this again.",
    ),
    "today": (
        "آج",
        "Aaj",
        "اج",
        "today",
    ),
    "yesterday": (
        "کل",
        "Kal",
        "کل",
        "yesterday",
    ),
    "on_date": (
        "{date} کو",
        "{date} ko",
        "{date} نوں",
        "on {date}",
    ),
    "not_found": (
        "یہ تصدیق نہیں ملی۔",
        "Yeh tasdeeq nahi mili.",
        "ایہہ تصدیق نئیں لبھی۔",
        "This confirmation was not found.",
    ),
    "expired": (
        "تصدیق کا وقت ختم ہو گیا۔ دوبارہ درخواست بھیجیں۔",
        "Tasdeeq ka waqt khatam ho gaya. Dobara darkhwast bhejein.",
        "ایس تصدیق دا ویلا مک گیا اے۔ درخواست فیر بھیجو۔",
        "This confirmation expired. Send the request again.",
    ),
    "resolved": (
        "اس تصدیق پر پہلے ہی کارروائی ہو چکی ہے۔",
        "Is tasdeeq par pehle hi karwai ho chuki hai.",
        "ایس تصدیق تے پہلاں ای کارروائی ہو چکی اے۔",
        "This confirmation has already been used.",
    ),
    "budget": (
        "یہ درخواست اپنی حد تک پہنچ گئی ہے۔ ایک وقت میں ایک ہی کام بھیجیں۔",
        "Yeh darkhwast apni had tak pohanch gayi hai. Ek waqt mein ek hi kaam bhejein.",
        "ایہہ درخواست اپنی حد تے پہنچ گئی اے۔ اک ویلے اک ای کم بھیجو۔",
        "This request reached its limit. Try one task at a time.",
    ),
    "timeout": (
        "درخواست کا وقت ختم ہو گیا۔ دوبارہ کوشش کریں۔",
        "Darkhwast ka waqt khatam ho gaya. Dobara koshish karein.",
        "درخواست دا ویلا مک گیا اے۔ فیر کوشش کرو۔",
        "The request timed out. Try again.",
    ),
    "model_retry": (
        "میں ابھی آپ کی مدد نہیں کر سکا۔ تھوڑی دیر بعد پھر کوشش کریں۔",
        "Main abhi aap ki madad nahi kar saka. Thori dair baad phir koshish karein.",
        "میں حالے تہاڈی مدد نئیں کر سکیا۔ تھوڑی دیر بعد فیر کوشش کرو۔",
        "I couldn't help just now. Please try again in a moment.",
    ),
    "model": (
        "ابھی پیغام سمجھنے کی سہولت دستیاب نہیں ہے۔ آپ ایپ کے بٹن استعمال کر سکتے ہیں۔",
        "Abhi paigham samajhne ki sahulat dastiyab nahi hai. Aap app ke button istemal kar sakte hain.",
        "حالے سنیہا سمجھن دی سہولت موجود نئیں۔ تسی ایپ دے بٹن ورت سکدے او۔",
        "Message interpretation is unavailable right now. You can use the app buttons.",
    ),
    "quota": (
        "پیغام سمجھنے کی سہولت کے استعمال کی حد پوری ہو گئی ہے۔ آپ ایپ کے بٹن استعمال کر سکتے ہیں۔",
        "Paigham samajhne ki sahulat ke istemal ki had poori ho gayi hai. Aap app ke button istemal kar sakte hain.",
        "سنیہا سمجھن دی سہولت ورتن دی حد پوری ہو گئی اے۔ تسی ایپ دے بٹن ورت سکدے او۔",
        "Message interpretation has reached its usage limit. You can use the app buttons.",
    ),
    "billing": (
        "بلنگ کی وجہ سے پیغام سمجھنے کی سہولت عارضی طور پر بند ہے۔ آپ ایپ کے بٹن استعمال کر سکتے ہیں۔",
        "Billing ki wajah se paigham samajhne ki sahulat aarzi taur par band hai. Aap app ke button istemal kar sakte hain.",
        "بلنگ کرکے سنیہا سمجھن دی سہولت حالے بند اے۔ تسی ایپ دے بٹن ورت سکدے او۔",
        "Message interpretation is paused because of a billing issue. You can use the app buttons.",
    ),
    "auth": (
        "پیغام سمجھنے کی سروس سے رابطہ نہیں ہو سکا۔ آپ ایپ کے بٹن استعمال کر سکتے ہیں۔",
        "Paigham samajhne ki service se rabta nahi ho saka. Aap app ke button istemal kar sakte hain.",
        "سنیہا سمجھن والی سروس نال رابطہ نئیں ہو سکیا۔ تسی ایپ دے بٹن ورت سکدے او۔",
        "We couldn’t connect to the message interpretation service. You can use the app buttons.",
    ),
    "storage": (
        "ریکارڈ ابھی دستیاب نہیں ہیں۔ بعد میں کوشش کریں۔",
        "Record abhi dastiyab nahi hain. Baad mein koshish karein.",
        "ریکارڈ حالے دستیاب نئیں۔ بعد وچ کوشش کرو۔",
        "Records are unavailable right now. Try again later.",
    ),
    "error": (
        "درخواست پوری نہیں ہو سکی۔ دوبارہ کوشش کریں۔",
        "Darkhwast poori nahi ho saki. Dobara koshish karein.",
        "درخواست پوری نئیں ہو سکی۔ فیر کوشش کرو۔",
        "We couldn't complete the request. Try again.",
    ),
}

LANGUAGE_NAMES: dict[str, dict[Language, str]] = {
    "ur": {Language.URDU: "اردو", Language.PUNJABI: "پنجابی", Language.ENGLISH: "انگریزی"},
    "ur-roman": {Language.URDU: "Urdu", Language.PUNJABI: "Punjabi", Language.ENGLISH: "English"},
    "pa": {Language.URDU: "اردو", Language.PUNJABI: "پنجابی", Language.ENGLISH: "انگریزی"},
    "en": {Language.URDU: "Urdu", Language.PUNJABI: "Punjabi", Language.ENGLISH: "English"},
}

_ERROR_KEYS = {
    ErrorCode.FORBIDDEN: "forbidden",
    ErrorCode.CONSENT_REQUIRED: "consent",
    ErrorCode.NOT_FOUND: "not_found",
    ErrorCode.CONFIRMATION_EXPIRED: "expired",
    ErrorCode.CONFLICT: "resolved",
    ErrorCode.BUDGET_EXCEEDED: "budget",
    ErrorCode.TIMEOUT: "timeout",
    ErrorCode.MODEL_UNAVAILABLE: "model",
    ErrorCode.MODEL_QUOTA_EXHAUSTED: "quota",
    ErrorCode.BILLING_UNAVAILABLE: "billing",
    ErrorCode.MODEL_AUTH_FAILED: "auth",
    ErrorCode.INVALID_MODEL_OUTPUT: "clarify",
    ErrorCode.STORAGE_UNAVAILABLE: "storage",
}


def money(amount: object) -> str:
    """'1200.00' -> '1,200'; keeps paisa only when present ('950.50'). Digits stay Western for clarity."""
    from decimal import Decimal

    value = Decimal(str(amount))
    return f"{value:,.0f}" if value == value.to_integral_value() else f"{value:,.2f}"


def date_label(locale: Locale, day: date, today: date | None = None) -> str:
    """Low-literacy friendly: 'today'/'yesterday' words, otherwise DD-MM-YYYY (Pakistani order)."""
    today = today or pakistan_today()
    if day == today:
        return tr(locale, "today")
    if day == today - timedelta(days=1):
        return tr(locale, "yesterday")
    return tr(locale, "on_date", date=day.strftime("%d-%m-%Y"))


def tr(locale: Locale, key: str, **values: object) -> str:
    return _COPY[key][LOCALE_KEYS.index(locale.key)].format(**values)


def language_name(locale: Locale, language: Language) -> str:
    return LANGUAGE_NAMES[locale.key][language]


def error_message(locale: Locale, code: ErrorCode) -> str:
    return tr(locale, _ERROR_KEYS.get(code, "error"))


def locale_of(task: object) -> Locale:
    """Reply locale for a TaskEnvelope (preferred language + response script)."""
    return Locale(task.preferred_language, task.response_script)  # type: ignore[attr-defined]


_DIGIT_COMMA = re.compile(r"(?<=\d),(?=\d)")  # 1,200 and lakh-style 1,25,000
_RS_PREFIX = re.compile(r"\bRs\.?\s*(\d+(?:\.\d+)?)")


_DMY = re.compile(r"(?<![\d-])(\d{1,2})-(\d{1,2})-(\d{4})(?![\d-])")
_YMD = re.compile(r"(?<![\d-])(\d{4})-(\d{1,2})-(\d{1,2})(?![\d-])")
_ARABIC_SCRIPT = re.compile(r"[\u0600-\u06FF]")
_MONTHS = {
    "arabic": ("جنوری", "فروری", "مارچ", "اپریل", "مئی", "جون", "جولائی", "اگست", "ستمبر", "اکتوبر", "نومبر", "دسمبر"),
    "latin": (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ),
}


def month_label(locale: Locale, day: date) -> str:
    months = _MONTHS["arabic" if locale.direction == "rtl" else "latin"]
    return f"{months[day.month - 1]} {day.year}"


def _spoken_dates(text: str) -> str:
    months = _MONTHS["arabic" if _ARABIC_SCRIPT.search(text) else "latin"]

    def say(day: str, month: str, year: str, original: str) -> str:
        d, m = int(day), int(month)
        return f"{d} {months[m - 1]} {year}" if 1 <= m <= 12 and 1 <= d <= 31 else original

    text = _DMY.sub(lambda x: say(x[1], x[2], x[3], x[0]), text)
    return _YMD.sub(lambda x: say(x[3], x[2], x[1], x[0]), text)


def for_speech(text: str) -> str:
    """Remove digit grouping, say dates with month names and spell out the rupee prefix for speech synthesis."""
    text = _spoken_dates(_DIGIT_COMMA.sub("", text))
    return _RS_PREFIX.sub(r"\1 rupees", text)
