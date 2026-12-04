# ruff: noqa: E501 - keep reviewed sentences intact
"""Short, deterministic answers to common questions about the worker's own records."""

import re
from dataclasses import replace

from haqmera.assistant.knowledge import LANGS, Entry
from haqmera.tools.number_parser import normalize_text

Copy = tuple[str, str, str]

TODAY_PAY = "today_pay"
TODAY_RECEIVED = "today_received"
MONTH_RECEIVED = "month_received"
MONTH_OUTSTANDING = "month_outstanding"
MONTH_ATTENDANCE = "month_attendance"
LAST_PAYMENT = "last_payment"
NEXT_PAYDAY = "next_payday"


def _wage(field: str, asks: tuple[str, ...], say: Copy, missing: Copy, action: str) -> Entry:
    return Entry(
        id=f"mine.{field}",
        topic=field,
        asks=asks,
        say=dict(zip(LANGS, say, strict=True)),
        field=field,
        missing=dict(zip(LANGS, missing, strict=True)),
        missing_action=action,
    )


LIVE_ENTRIES = [
    _wage(
        TODAY_PAY,
        (
            "میری آج کی دیہاڑی کتنی ہے؟",
            "آج کی درج شدہ دیہاڑی کتنی ہے؟",
            "اج میری دیہاڑی کنی اے؟",
            "aaj meri dihari kitni hai",
            "what is my recorded wage today",
            "what did i earn today",
            "what is my wage today",
        ),
        (
            "{name}آج کے کام کی ادائیگی {value} روپے درج ہے۔",
            "{name}اج دے کم دی ادائیگی {value} روپے درج اے۔",
            "{name}your recorded pay for today’s work is {value} rupees.",
        ),
        (
            "آج کی دیہاڑی ابھی درج نہیں۔ ڈائری میں ادائیگی شامل کریں۔",
            "اج دی دیہاڑی حالے درج نئیں۔ ڈائری وچ ادائیگی درج کرو۔",
            "There’s no pay recorded for today yet. Add a payment in your Diary.",
        ),
        "record_wage",
    ),
    _wage(
        TODAY_RECEIVED,
        (
            "آج مجھے کتنے پیسے ملے؟",
            "آج مجھے کتنی اجرت ملی؟",
            "اج مینوں کنے پیسے ملے؟",
            "اج مینوں کنی مزدوری ملی اے؟",
            "aaj mujhe kitne paise milay",
            "ajj mainu kinne paise mile",
            "how much did i get paid today",
            "how much pay did I receive today",
            "what payments did I get today",
        ),
        (
            "{name}ریکارڈ کے مطابق آج آپ کو {value} روپے ملے ہیں۔",
            "{name}ریکارڈ دے حساب نال اج تہانوں {value} روپے ملے نیں۔",
            "{name}your records show {value} rupees received today.",
        ),
        (
            "آج وصول ہونے والی کوئی ادائیگی درج نہیں۔ ڈائری میں ادائیگی شامل کریں۔",
            "اج ملن والی کوئی ادائیگی درج نئیں۔ ڈائری وچ ادائیگی درج کرو۔",
            "There’s no pay recorded for today yet. Add a payment in your Diary.",
        ),
        "record_wage",
    ),
    _wage(
        MONTH_RECEIVED,
        (
            "اس مہینے مجھے کل کتنے پیسے ملے؟",
            "اس ماہ مجھے کتنی اجرت ملی؟",
            "میری اس مہینے کی کل وصولی کتنی ہے؟",
            "ایس مہینے مینوں کل کنے پیسے ملے؟",
            "ایس مہینے مینوں کنی مزدوری ملی اے؟",
            "is mahine mujhe kul kitne paise mile",
            "how much have i been paid this month",
            "how much did i receive this month",
            "what is my total pay received this month",
            "how much money did I get this month",
        ),
        (
            "{name}ریکارڈ کے مطابق اس مہینے آپ کو کل {value} روپے ملے ہیں۔",
            "{name}ریکارڈ دے حساب نال ایس مہینے تہانوں کل {value} روپے ملے نیں۔",
            "{name}your records show {value} rupees received this month.",
        ),
        (
            "اس مہینے کی کوئی ادائیگی ابھی درج نہیں۔ ڈائری میں ادائیگی شامل کریں۔",
            "ایس مہینے دی کوئی ادائیگی حالے درج نئیں۔ ڈائری وچ ادائیگی درج کرو۔",
            "There are no payments recorded for this month yet. Add a payment in your Diary.",
        ),
        "record_wage",
    ),
    _wage(
        MONTH_OUTSTANDING,
        (
            "اس مہینے میرے کتنے پیسے باقی ہیں؟",
            "اس مہینے میری کتنی اجرت باقی ہے؟",
            "اس ماہ کتنی رقم ابھی ادا نہیں ہوئی؟",
            "ایس مہینے میرے کنے پیسے باقی نیں؟",
            "ایس مہینے میری کنی مزدوری باقی اے؟",
            "is mahine mere kitne paise baqi hain",
            "how much of my pay is outstanding this month",
            "how much am i owed this month",
            "how much is still unpaid this month",
            "how much of my monthly pay is still due",
        ),
        (
            "{name}ڈائری کے حساب سے اس مہینے کے {value} روپے باقی ہیں۔",
            "{name}ڈائری دے حساب نال ایس مہینے دے {value} روپے باقی نیں۔",
            "{name}your Diary shows {value} rupees still unpaid for this month.",
        ),
        (
            "اس مہینے کی بقایا رقم ابھی معلوم نہیں۔ ڈائری میں حاضری، ادائیگی اور طے شدہ اجرت دیکھیں۔",
            "ایس مہینے دی بقایا رقم دا حالے پتا نئیں۔ ڈائری وچ حاضری، ادائیگی تے طے شدہ مزدوری ویکھو۔",
            "I can’t work out what’s outstanding this month yet. Check attendance, payments and agreed pay in your Diary.",
        ),
        "open_diary",
    ),
    _wage(
        MONTH_ATTENDANCE,
        (
            "اس مہینے میں نے کتنے دن کام کیا؟",
            "اس ماہ میری حاضری کتنے دن کی ہے؟",
            "اس مہینے میرے کام کے کتنے دن درج ہیں؟",
            "ایس مہینے میں کنے دن کم کیتا؟",
            "ایس مہینے میری حاضری کنے دن دی اے؟",
            "is mahine maine kitne din kaam kiya",
            "how many days did i work this month",
            "how many days have i worked this month",
            "what is my attendance this month",
            "how many work days are recorded this month",
        ),
        (
            "{name}اس مہینے آپ کے کام کے دنوں کی درج تعداد {value} ہے۔",
            "{name}ایس مہینے تہاڈے کم دے دناں دی درج گنتی {value} اے۔",
            "{name}your recorded workdays this month total {value}.",
        ),
        (
            "اس مہینے کی حاضری ابھی درج نہیں۔ ڈائری میں حاضری شامل کریں۔",
            "ایس مہینے دی حاضری حالے درج نئیں۔ ڈائری وچ حاضری درج کرو۔",
            "There’s no attendance recorded for this month yet. Add attendance in your Diary.",
        ),
        "open_diary",
    ),
    _wage(
        LAST_PAYMENT,
        (
            "میری آخری ادائیگی کتنی اور کب تھی؟",
            "مجھے آخری بار کب اور کتنے پیسے ملے؟",
            "میری پچھلی دیہاڑی کتنی تھی؟",
            "مینوں آخری واری کدوں تے کنے پیسے ملے؟",
            "میری پچھلی ادائیگی کنی سی؟",
            "mujhe akhri baar kab aur kitne paise mile",
            "what was my last payment",
            "when was my last payday",
            "when was i last paid",
            "how much was i last paid",
            "when did i last get paid and how much",
        ),
        (
            "{name}آپ کی آخری درج ادائیگی {value} روپے تھی۔ یہ {date} ملی تھی۔",
            "{name}تہاڈی آخری درج ادائیگی {value} روپے سی۔ ایہہ {date} ملی سی۔",
            "{name}your last recorded payment was {value} rupees. You received it {date}.",
        ),
        (
            "ابھی کوئی ادائیگی درج نہیں۔ ڈائری میں اپنی ادائیگی شامل کریں۔",
            "حالے کوئی ادائیگی درج نئیں۔ ڈائری وچ اپنی ادائیگی درج کرو۔",
            "There’s no payment recorded yet. Add a payment in your Diary.",
        ),
        "record_wage",
    ),
    _wage(
        NEXT_PAYDAY,
        (
            "میری اگلی ادائیگی کی تاریخ کیا ہے؟",
            "میری اگلی تنخواہ کب ہے؟",
            "مجھے اگلے پیسے کب ملیں گے؟",
            "میری اگلی ادائیگی کدوں اے؟",
            "مینوں اگلے پیسے کدوں ملن گے؟",
            "agli tankhwah kab milegi",
            "when is my next payday",
            "when do i next get paid",
            "when is my next payment due",
            "what day is my next paycheck",
            "when is my next pay day",
        ),
        (
            "{name}آپ کی طے شدہ اگلی ادائیگی {value} ہے۔",
            "{name}تہاڈی طے شدہ اگلی ادائیگی {value} اے۔",
            "{name}your next scheduled payday is {value}.",
        ),
        (
            "اگلی ادائیگی کی تاریخ ابھی درج نہیں۔ ڈائری میں اپنی ادائیگی کا دن شامل کریں۔",
            "اگلی ادائیگی دی تاریخ حالے درج نئیں۔ ڈائری وچ اپنے پیسے ملن دا دن درج کرو۔",
            "There’s no next payday on record yet. Set your pay day in your Diary.",
        ),
        "open_diary",
    ),
]

LEDGER_FIELDS = frozenset(entry.field for entry in LIVE_ENTRIES)

_TODAY = re.compile(r"\b(?:today|aaj|aj|ajj)\b|آج|(?<!\w)اج(?!\w)")
_RECEIVED = re.compile(r"\b(?:paid|receiv\w*|got|get|milay|mila|mili|mile)\b|ملے|ملی|ملا|موصول|وصول")
_MONTH = re.compile(
    r"\b(?:(?:this|current) month|month to date|(?:is|iss|es|eh) (?:mahine|maah))\b|اس مہین|اس ماہ|ایس مہین|رواں ماہ"
)
_LAST_PAYMENT = re.compile(
    r"\b(?:(?:last|latest|previous) (?:pay\w*|receipt|got paid)|last (?:get |was )?paid|"
    r"akh(?:i)?ri (?:baar|da(?:fa)?|payment)|pichl[ei] (?:dihari|adaigi))\b|"
    r"آخری|پچھلی (?:ادائیگی|دیہاڑی)"
)
_NEXT_PAYDAY = re.compile(r"\b(?:next|agla|agli|aglay|agle)\b|اگل[یےا]")
_OTHER_PERIOD = re.compile(
    r"\b(?:yesterday|tomorrow|(?:past|last|next|this) week|(?:past|last|next) month|"
    r"(?:pichl[ei]|aglay|agle) (?:mahine|maah|hafte)|kal)\b|"
    r"(?<!\w)کل(?!\w)(?!\s+(?:کتن|کن[یے]|رقم|وصول))|گزشتہ|پچھل[ےی]\s+(?:ہفت|مہین|ماہ)|(?:اس|ایس) ہفت"
)


def matches_period(field: str, text: str) -> bool:
    if field not in LEDGER_FIELDS:
        return True
    text = normalize_text(text)
    if field == NEXT_PAYDAY:
        return bool(_NEXT_PAYDAY.search(text))
    if field == LAST_PAYMENT:
        return bool(_LAST_PAYMENT.search(text)) and not _OTHER_PERIOD.search(text)
    today, month = bool(_TODAY.search(text)), bool(_MONTH.search(text))
    if (today and month) or _OTHER_PERIOD.search(text):
        return False
    received = bool(_RECEIVED.search(text))
    if field == TODAY_PAY:
        return today and not received
    if field == TODAY_RECEIVED:
        return today and received
    return month and (received or field != MONTH_RECEIVED)


def spoken_profile_entry(entry: Entry) -> Entry:
    """Keep the existing profile questions and IDs, with shorter speech for names and agreed pay."""
    if entry.id == "mine.name":
        return replace(
            entry,
            say={
                "ur": "آپ کا محفوظ نام {value} ہے۔",
                "pa": "تہاڈا محفوظ ناں {value} اے۔",
                "en": "Your saved name is {value}.",
            },
        )
    if entry.id == "mine.wage":
        return replace(
            entry,
            say={
                "ur": "{name}آپ کی طے شدہ اجرت {value} درج ہے۔",
                "pa": "{name}تہاڈی طے شدہ مزدوری {value} درج اے۔",
                "en": "{name}your saved agreed pay is {value}.",
            },
            missing={
                "ur": "آپ کی طے شدہ اجرت ابھی محفوظ نہیں۔ ڈائری میں اپنی طے شدہ اجرت شامل کریں۔",
                "pa": "تہاڈی طے شدہ مزدوری حالے محفوظ نئیں۔ ڈائری وچ اپنی طے شدہ مزدوری درج کرو۔",
                "en": "Your agreed pay isn’t saved yet. Add your agreed pay in your Diary.",
            },
            missing_action="open_diary",
        )
    return entry
