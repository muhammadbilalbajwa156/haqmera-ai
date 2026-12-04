"""Backend-authored `say` text for Live tool results (O01 layer 1: grounded speech).

Each consequential tool result carries a `say` string built deterministically from the verified facts in that
result, in the connection language. The system instruction tells the model to read it and add nothing about money,
law, cases or outcomes; the output gate (gate.py) then checks what was actually spoken.
New Punjabi copy is pending native-speaker review with the other Phase 7 lines.
"""

from decimal import Decimal, InvalidOperation

from haqmera.automation.copy3 import pick
from haqmera.core.localization import Locale, for_speech, money
from haqmera.rights_copy import rights_text
from haqmera.schemas.common import Language
from haqmera.voice.case_status import cases_readback

Copy = tuple[str, str, str, str]  # (ur, ur-roman, pa, en); Live speaks native scripts only

_PERIOD: Copy = (
    "{start} سے {end} تک ریکارڈ کے مطابق آپ کو {received} روپے ملے۔",
    "{start} se {end} tak record ke mutabiq aap ko {received} rupay mile.",
    "{start} توں {end} تک ریکارڈ دے حساب نال تہانوں {received} روپے ملے۔",
    "From {start} to {end}, your records show {received} rupees received.",
)
_EXPECTED: Copy = (
    "طے شدہ اجرت کے حساب سے {expected} روپے بنتے ہیں۔",
    "Tay shuda ujrat ke hisab se {expected} rupay bante hain.",
    "طے شدہ مزدوری دے حساب نال {expected} روپے بندے نیں۔",
    "By the agreed pay, {expected} rupees were due.",
)
_OUTSTANDING: Copy = (
    "{outstanding} روپے باقی ہیں۔",
    "{outstanding} rupay baqi hain.",
    "{outstanding} روپے باقی نیں۔",
    "{outstanding} rupees are outstanding.",
)
_NOTHING_OUTSTANDING: Copy = (
    "ریکارڈ کے مطابق کوئی رقم باقی نہیں۔",
    "Record ke mutabiq koi raqam baqi nahi.",
    "ریکارڈ دے حساب نال کوئی رقم باقی نئیں۔",
    "Your records show nothing outstanding.",
)
_DUPLICATES: Copy = (
    "{start} سے {end} تک درج رقم {received} روپے ہے، لیکن کچھ"
    " رسیدیں دہرائی ہوئی لگتی ہیں۔ ایپ میں ڈائری دیکھ کر چیک کریں۔",
    "{start} se {end} tak darj raqam {received} rupay hai, lekin kuch raseedein dohrayi hui lagti hain. "
    "App mein diary dekh kar check karein.",
    "{start} توں {end} تک درج رقم {received} روپے اے، پر کجھ"
    " رسیداں دوہرائیاں لگدیاں نیں۔ ایپ وچ ڈائری ویکھ کے چیک کرو۔",
    "From {start} to {end}, the recorded total is {received} rupees, but some receipts look repeated. "
    "Please check the diary in the app.",
)
_NO_RECORDS: Copy = (
    "اس مدت کی کوئی اجرت درج نہیں۔",
    "Is muddat ki koi ujrat darj nahi.",
    "ایس مدت دی کوئی مزدوری درج نئیں۔",
    "There are no pay records for this period.",
)
_PREPARED: Copy = (
    "{amount} روپے، کام کی تاریخ {work}{paid}۔ یہ ابھی محفوظ نہیں ہوا۔ ایپ میں دیکھ کر تصدیق کا بٹن دبائیں۔",
    "{amount} rupay, kaam ki tareekh {work}{paid}. Yeh abhi mehfooz"
    " nahi hua. App mein dekh kar tasdeeq ka button dabayein.",
    "{amount} روپے، کم دی تاریخ {work}{paid}۔ ایہہ حالے محفوظ نئیں ہویا۔ ایپ وچ ویکھ کے تصدیق والا بٹن دباؤ۔",
    "{amount} rupees, work date {work}{paid}. This is not saved yet. Please review it in the app and press confirm.",
)
_PAID_ON: Copy = (
    "، ادائیگی کی تاریخ {date}",
    ", adaigi ki tareekh {date}",
    "، ادائیگی دی تاریخ {date}",
    ", paid on {date}",
)
_NO_CASES: Copy = (
    "حق میرا میں کوئی کیس درج نہیں۔",
    "HaqMera mein koi case darj nahi.",
    "حق میرا وچ کوئی کیس درج نئیں۔",
    "No cases are recorded in HaqMera.",
)
_MORE_CASES: Copy = (
    "باقی کیس ایپ میں دیکھیں۔",
    "Baqi case app mein dekhein.",
    "باقی کیس ایپ وچ ویکھو۔",
    "See the other cases in the app.",
)
_NO_RIGHTS: Copy = (
    "اس سوال کا تصدیق شدہ جواب نہیں ملا۔ ایپ میں حقوق کا اسسٹنٹ کھولیں۔",
    "Is sawal ka tasdeeq shuda jawab nahi mila. App mein huqooq ka assistant kholein.",
    "ایس سوال دا تصدیق شدہ جواب نئیں ملیا۔ ایپ وچ حقاں دا اسسٹنٹ کھولو۔",
    "I couldn't find a verified answer to that. Please open the rights assistant in the app.",
)
_TODAY_TOTAL: Copy = (
    "آج آپ کو {amount} روپے ملے۔",
    "Aaj aap ko {amount} rupay mile.",
    "اج تہانوں {amount} روپے ملے۔",
    "Today you received {amount} rupees.",
)
_MONTH_TOTAL: Copy = (
    "اس مہینے آپ کو کل {amount} روپے ملے۔",
    "Is mahine aap ko kul {amount} rupay mile.",
    "ایس مہینے تہانوں کل {amount} روپے ملے۔",
    "This month you received {amount} rupees in total.",
)
_MONTH_OUTSTANDING: Copy = (
    "اس مہینے {amount} روپے باقی ہیں۔",
    "Is mahine {amount} rupay baqi hain.",
    "ایس مہینے {amount} روپے باقی نیں۔",
    "{amount} rupees are outstanding this month.",
)
_NEXT_PAYDAY: Copy = (
    "اگلی تنخواہ کی تاریخ {date} ہے۔",
    "Agli tankhwah ki tareekh {date} hai.",
    "اگلی تنخاہ دی تاریخ {date} اے۔",
    "Your next payday is {date}.",
)
_PENDING: Copy = (
    "ایپ میں {count} اندراج آپ کی تصدیق کے منتظر ہیں۔",
    "App mein {count} indraj aap ki tasdeeq ke muntazir hain.",
    "ایپ وچ {count} اندراج تہاڈی تصدیق دی اُڈیک وچ نیں۔",
    "{count} entries are waiting for your confirmation in the app.",
)
_REVIEW: Copy = (
    "کچھ رسیدیں دہرائی ہوئی لگتی ہیں، ایپ میں ڈائری چیک کریں۔",
    "Kuch raseedein dohrayi hui lagti hain, app mein diary check karein.",
    "کجھ رسیداں دوہرائیاں لگدیاں نیں، ایپ وچ ڈائری چیک کرو۔",
    "Some receipts look repeated; please check the diary in the app.",
)
_NOTHING_RECORDED: Copy = (
    "اس مہینے ابھی کوئی ادائیگی درج نہیں۔",
    "Is mahine abhi koi adaigi darj nahi.",
    "ایس مہینے حالے کوئی ادائیگی درج نئیں۔",
    "No payments are recorded this month yet.",
)

# Tools whose results the model must voice through `say` (everything except pure guidance tools).
GROUNDED_TOOLS = frozenset(
    {
        "get_briefing",
        "get_wage_summary",
        "prepare_wage_record",
        "get_case_status",
        "ask_rights",
        "search_legal_library",
        "find_help_nearby",
        "start_complaint_review",
    }
)


def _amount(value: object) -> str | None:
    try:
        return money(Decimal(str(value))) if value is not None else None
    except (InvalidOperation, ValueError):
        return None


def _wage_summary(result: dict, locale: Locale) -> str:
    if result.get("status") == "no_records":
        return pick(_NO_RECORDS, locale)
    summary = result.get("summary") or {}
    values = {
        "start": summary.get("period_start", ""),
        "end": summary.get("period_end", ""),
        "received": _amount(summary.get("received_pkr")) or "0",
    }
    if result.get("status") == "needs_review":
        return pick(_DUPLICATES, locale).format(**values)
    parts = [pick(_PERIOD, locale).format(**values)]
    if (expected := _amount(summary.get("expected_pkr"))) is not None:
        parts.append(pick(_EXPECTED, locale).format(expected=expected))
    outstanding = summary.get("outstanding_pkr")
    if outstanding is not None:
        if Decimal(str(outstanding)) > 0:
            parts.append(pick(_OUTSTANDING, locale).format(outstanding=_amount(outstanding)))
        else:
            parts.append(pick(_NOTHING_OUTSTANDING, locale))
    return " ".join(parts)


def _briefing(facts: dict, locale: Locale) -> str:
    parts = []
    if amount := _amount(facts.get("today_total_pkr")):
        parts.append(pick(_TODAY_TOTAL, locale).format(amount=amount))
    if amount := _amount(facts.get("month_total_pkr")):
        parts.append(pick(_MONTH_TOTAL, locale).format(amount=amount))
    if facts.get("receipts_need_review"):
        parts.append(pick(_REVIEW, locale))
    if (amount := _amount(facts.get("month_outstanding_pkr"))) and Decimal(str(facts["month_outstanding_pkr"])) > 0:
        parts.append(pick(_MONTH_OUTSTANDING, locale).format(amount=amount))
    if payday := facts.get("next_payday"):
        parts.append(pick(_NEXT_PAYDAY, locale).format(date=payday))
    if count := facts.get("pending_confirmations"):
        parts.append(pick(_PENDING, locale).format(count=count))
    return " ".join(parts) or pick(_NOTHING_RECORDED, locale)


def _prepared(result: dict, locale: Locale) -> str:
    work, paid = result.get("work_date"), result.get("payment_date")
    paid_text = pick(_PAID_ON, locale).format(date=paid) if paid and paid != work else ""
    return pick(_PREPARED, locale).format(amount=_amount(result.get("amount_pkr")), work=work, paid=paid_text)


def _statements(result: dict) -> list[str]:
    return [text for item in result.get("verified_statements") or [] if (text := str(item.get("text") or "").strip())]


def say_for(name: str, result: dict, language: Language) -> str | None:
    """Deterministic speech for a tool result, or None when the tool has nothing consequential to say."""
    if name not in GROUNDED_TOOLS:
        return None
    locale = Locale(language)
    status = result.get("status")
    guidance = result.get("guidance")
    text: str | None = None
    if name == "get_wage_summary" and status in {"success", "needs_review", "no_records"}:
        text = _wage_summary(result, locale)
    elif name == "get_briefing" and status == "success":
        text = _briefing(result.get("facts") or {}, locale)
    elif name == "prepare_wage_record" and status == "needs_confirmation" and _amount(result.get("amount_pkr")):
        text = _prepared(result, locale)
    elif name == "get_case_status" and status == "success":
        text = cases_readback(result.get("cases") or [], locale) or pick(_NO_CASES, locale)
        if result.get("more_available"):
            text = f"{text} {pick(_MORE_CASES, locale)}"
    elif name == "ask_rights" and status == "success":
        parts = _statements(result)
        text = " ".join([*parts, rights_text(locale, "source_open")]) if parts else guidance
    elif name == "ask_rights" and status == "no_verified_answer":
        text = pick(_NO_RIGHTS, locale)
    elif name == "search_legal_library" and status != "error":
        text = " ".join(part for part in [guidance, *_statements(result)] if part) or None
    elif name == "find_help_nearby":
        text = result.get("message")
    elif isinstance(guidance, str) and guidance:
        text = guidance  # Core's localized guidance (complaint review, wage validation)
    return for_speech(text) if text else None


def with_say(name: str, result: dict, language: Language) -> dict:
    say = say_for(name, result, language)
    return {**result, "say": say} if say else result
