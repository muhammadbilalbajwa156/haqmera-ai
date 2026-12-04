"""Deterministic onboarding answer parsers (Urdu, Roman Urdu, Punjabi Shahmukhi/Roman, English).

Each parser returns (value, error_key). value is JSON-safe and is re-validated by EmploymentDetails before it is
ever stored. Gemini is used only when these return nothing for free text (see onboarding.py).
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import Any

from haqmera.core.routing import parse_language
from haqmera.schemas.assistant import EmploymentType, PaySchedule, Province, WagePeriod, Weekday
from haqmera.tools.number_parser import find_sole_amount, normalize_text, parse_amount, parse_number

Parsed = tuple[Any, str | None]

_PHONE_OR_ID = re.compile(r"(?:\d[\s-]?){10,}")  # phone (03xx...) or CNIC (13 digits)


def _plain(number: Decimal) -> str:
    """Decimal -> '1200' / '1250.5' (never '1.2E+3')."""
    text = f"{number.normalize():f}"
    return text


def _norm(text: str) -> str:
    return " ".join(normalize_text(text).replace("۔", " ").replace("،", " ").split()).strip(" .!?؟")


def _match(table: dict[str, tuple[str, ...]], text: str) -> str | None:
    t = f" {_norm(text)} "
    hits = [key for key, aliases in table.items() if any(f" {a} " in t for a in aliases)]
    return hits[0] if len(set(hits)) == 1 else None


# ------------------------------------------------------------------ name


_NAME_WRAPPERS = re.compile(
    r"^(?:mera naam|mera nam|my name is|i am|i'm|naam|میرا نام|میرا ناں|نام|ناں|main|میں)\s+|"
    r"\s+(?:hai|hain|he|ae|ay|hoon|hun|ہے|اے|ہوں|آں)$",
    re.IGNORECASE,
)

_NAME_FILLERS = re.compile(
    r"^(?:(?:ji|jee|haan|han|yes|okay|ok|sir|جی|جِی|ہاں|ہاں جی|جی ہاں|اچھا|ٹھیک|سر)[\s,،.!۔]+)+", re.IGNORECASE
)

_LANGUAGE_WORDS = frozenset("urdu punjabi panjabi english angrezi angraizi اردو اُردو پنجابی انگریزی انگلش".split())


def parse_name(text: str) -> Parsed:
    raw = " ".join(text.split()).strip(" .!?؟۔")
    if _PHONE_OR_ID.search(raw):
        return None, "no_phone_or_id"
    if any(ch.isdigit() for ch in raw):
        return None, "no_numbers_in_name"
    # A polite opener ("جی، میرا نام ...", "yes, my name is ...") is not part of the name.
    name = _NAME_FILLERS.sub("", raw).strip()
    for _ in range(2):
        name = _NAME_WRAPPERS.sub("", name.strip(), count=1).strip()
    if not 2 <= len(name) <= 40 or len(name.split()) > 4:
        return None, "not_understood"
    if name.casefold() in _LANGUAGE_WORDS:
        # "اردو" said at the name question is the worker choosing a language, not their name.
        return None, "not_understood"
    return name, None


# ------------------------------------------------------------------ occupation

OCCUPATIONS: dict[str, tuple[str, ...]] = {
    "construction_mason": ("mason", "raj mistri", "mistri", "راج مستری", "مستری", "مستریاں"),
    "construction_labourer": ("labourer", "laborer", "construction", "mazdoor", "مزدور", "مزدوری", "tameer", "تعمیرات"),
    "domestic_worker": (
        "domestic",
        "maid",
        "gharelu",
        "ghar ka kaam",
        "گھریلو",
        "گھر کا کام",
        "گھر دا کم",
        "masi",
        "ماسی",
    ),
    "factory_worker": ("factory", "فیکٹری", "mill", "مل"),
    "brick_kiln_worker": ("brick kiln", "bhatta", "bhatti", "بھٹہ", "بھٹے", "بھٹی"),
    "farm_worker": ("farm", "khet", "kheti", "کھیت", "کھیتی", "زمیندار"),
    "driver": ("driver", "ڈرائیور", "rickshaw", "رکشہ"),
    "tailor": ("tailor", "darzi", "درزی", "silai", "سلائی"),
    "security_guard": ("guard", "security", "chowkidar", "چوکیدار", "گارڈ"),
    "cleaner": ("cleaner", "sweeper", "safai", "صفائی", "خاکروب"),
    "shop_helper": ("shop", "dukaan", "dukan", "دکان", "helper", "ہیلپر"),
}
_OCCUPATION_WRAPPERS = re.compile(
    r"^(?:main|mein|i am an?|i am|i work as an?|i work as|i work in|میں|مَیں)\s+|"
    r"\s+(?:hoon|hun|hai|ka kaam karta hoon|ka kaam karti hoon|karta hoon|karti hoon|ہوں|ہاں|آں|کا کام کرتا ہوں|"
    r"کا کام کرتی ہوں|دا کم کردا آں|دا کم کردی آں)$",
    re.IGNORECASE,
)


def parse_occupation(text: str) -> Parsed:
    key = _match(OCCUPATIONS, text)
    if key:
        return key, None
    value = _OCCUPATION_WRAPPERS.sub("", " ".join(text.split()).strip(" .!?؟۔"))
    value = _OCCUPATION_WRAPPERS.sub("", value).strip()
    if _PHONE_OR_ID.search(value):
        return None, "no_phone_or_id"
    if 2 <= len(value) <= 80 and len(value.split()) <= 6:
        return value, None
    return None, "not_understood"


# ------------------------------------------------------------------ location

PROVINCES: dict[str, tuple[str, ...]] = {
    Province.PUNJAB: ("punjab", "panjab", "پنجاب"),
    Province.SINDH: ("sindh", "sind", "سندھ"),
    Province.KHYBER_PAKHTUNKHWA: (
        "kpk",
        "kp",
        "khyber",
        "pakhtunkhwa",
        "khyber pakhtunkhwa",
        "sarhad",
        "خیبر پختونخوا",
        "خیبر",
        "سرحد",
    ),
    Province.BALOCHISTAN: ("balochistan", "baluchistan", "بلوچستان"),
    Province.ISLAMABAD: ("islamabad", "ict", "اسلام آباد"),
    Province.GILGIT_BALTISTAN: ("gilgit", "baltistan", "gilgit baltistan", "گلگت", "گلگت بلتستان"),
    Province.AZAD_JAMMU_KASHMIR: ("ajk", "azad kashmir", "kashmir", "آزاد کشمیر", "کشمیر"),
}
# Major districts/cities -> province (for "Lahore" answered to the province question, or filling it in).
DISTRICTS: dict[str, tuple[Province, tuple[str, ...]]] = {
    "Lahore": (Province.PUNJAB, ("lahore", "لاہور")),
    "Faisalabad": (Province.PUNJAB, ("faisalabad", "فیصل آباد")),
    "Rawalpindi": (Province.PUNJAB, ("rawalpindi", "pindi", "راولپنڈی", "پنڈی")),
    "Gujranwala": (Province.PUNJAB, ("gujranwala", "گوجرانوالہ")),
    "Multan": (Province.PUNJAB, ("multan", "ملتان")),
    "Sialkot": (Province.PUNJAB, ("sialkot", "سیالکوٹ")),
    "Bahawalpur": (Province.PUNJAB, ("bahawalpur", "بہاولپور")),
    "Sargodha": (Province.PUNJAB, ("sargodha", "سرگودھا")),
    "Sheikhupura": (Province.PUNJAB, ("sheikhupura", "شیخوپورہ")),
    "Kasur": (Province.PUNJAB, ("kasur", "قصور")),
    "Okara": (Province.PUNJAB, ("okara", "اوکاڑہ")),
    "Sahiwal": (Province.PUNJAB, ("sahiwal", "ساہیوال")),
    "Gujrat": (Province.PUNJAB, ("gujrat", "گجرات")),
    "Jhang": (Province.PUNJAB, ("jhang", "جھنگ")),
    "Rahim Yar Khan": (Province.PUNJAB, ("rahim yar khan", "رحیم یار خان")),
    "Dera Ghazi Khan": (Province.PUNJAB, ("dera ghazi khan", "dg khan", "ڈیرہ غازی خان")),
    "Karachi": (Province.SINDH, ("karachi", "کراچی")),
    "Hyderabad": (Province.SINDH, ("hyderabad", "حیدرآباد", "حیدر آباد")),
    "Sukkur": (Province.SINDH, ("sukkur", "سکھر")),
    "Larkana": (Province.SINDH, ("larkana", "لاڑکانہ")),
    "Mirpur Khas": (Province.SINDH, ("mirpur khas", "میرپور خاص")),
    "Peshawar": (Province.KHYBER_PAKHTUNKHWA, ("peshawar", "پشاور")),
    "Mardan": (Province.KHYBER_PAKHTUNKHWA, ("mardan", "مردان")),
    "Abbottabad": (Province.KHYBER_PAKHTUNKHWA, ("abbottabad", "ایبٹ آباد")),
    "Swat": (Province.KHYBER_PAKHTUNKHWA, ("swat", "سوات")),
    "Kohat": (Province.KHYBER_PAKHTUNKHWA, ("kohat", "کوہاٹ")),
    "Quetta": (Province.BALOCHISTAN, ("quetta", "کوئٹہ")),
    "Gwadar": (Province.BALOCHISTAN, ("gwadar", "گوادر")),
    "Islamabad": (Province.ISLAMABAD, ("islamabad", "اسلام آباد")),
    "Gilgit": (Province.GILGIT_BALTISTAN, ("gilgit", "گلگت")),
    "Muzaffarabad": (Province.AZAD_JAMMU_KASHMIR, ("muzaffarabad", "مظفرآباد", "مظفر آباد")),
    "Mirpur": (Province.AZAD_JAMMU_KASHMIR, ("mirpur", "میرپور")),
}


def _district(text: str) -> tuple[str, Province] | None:
    t = f" {_norm(text)} "
    hits = [(name, prov) for name, (prov, aliases) in DISTRICTS.items() if any(f" {a} " in t for a in aliases)]
    return hits[0] if len(hits) == 1 else None


def find_known_district(text: str) -> tuple[str, str] | None:
    """(district, province) when exactly one known city/district is named anywhere in free text."""
    found = _district(text)
    return (found[0], found[1].value) if found else None


def parse_province(text: str) -> Parsed:
    if text in {p.value for p in Province}:
        return text, None
    key = _match({p.value: a for p, a in PROVINCES.items()}, text)
    if key:
        return key, None
    found = _district(text)
    # "Lahore" answers the province question AND the district question.
    return ({"province": found[1].value, "district": found[0]}, None) if found else (None, "not_understood")


def parse_district(text: str) -> Parsed:
    found = _district(text)
    if not found:
        # Speech-to-text often adds a demonym ending ("ملتانی", "Lahori"); try the place name without it.
        stem = re.sub(r"(?:ی|ے|i)$", "", " ".join(text.split()).strip(" .!?؟۔"))
        found = _district(stem) if stem else None
    if found:
        return {"district": found[0], "province": found[1].value}, None
    if _match(EMPLOYMENT_TYPES, text) or _match(OCCUPATIONS, text) or _match(WEEKDAYS, text):
        return None, "not_understood"  # an answer to another question, not a place
    value = re.sub(
        r"\s+(?:mein|men|میں|وچ|vich|district|ضلع|zila|shehar|شہر)$", "", " ".join(text.split()).strip(" .!?؟۔")
    )
    if _PHONE_OR_ID.search(value) or any(ch.isdigit() for ch in value):
        return None, "not_understood"
    if 2 <= len(value) <= 60 and len(value.split()) <= 4:
        return {"district": value}, None
    return None, "not_understood"


# ------------------------------------------------------------------ employment type / schedule / period

EMPLOYMENT_TYPES: dict[str, tuple[str, ...]] = {
    EmploymentType.DAILY_WAGE: (
        "daily",
        "daily wage",
        "dihari",
        "dehari",
        "dihaari",
        "دیہاڑی",
        "دہاڑی",
        "روزانہ",
        "rozana",
        "roz",
        "ڈیلی",
        "ڈیلی ویج",
        "ڈیلی ویجر",
        "ڈیلی ویجز",
        "یومیہ",
        "dehari daar",
        "dihari daar",
        "daily wager",
    ),
    EmploymentType.WEEKLY_WAGE: ("weekly", "hafta war", "haftawar", "hafta-war", "ہفتہ وار", "ہفتے", "ویکلی"),
    EmploymentType.MONTHLY_SALARY: (
        "monthly",
        "salary",
        "tankhwah",
        "tankhwa",
        "تنخواہ",
        "ماہانہ",
        "mahana",
        "mahina",
        "مہینہ",
        "مہینے",
        "منتھلی",
        "ماہوار",
    ),
    EmploymentType.CONTRACT: ("contract", "contractor", "thekedar", "thekay", "ٹھیکیدار", "ٹھیکے", "ٹھیکہ"),
    EmploymentType.PIECE_RATE: ("piece", "per piece", "fi nag", "nag", "فی نگ", "نگ", "فی پیس", "piece rate"),
    EmploymentType.DOMESTIC_WORK: ("domestic", "gharelu", "ghar ka kaam", "گھریلو", "گھر کا کام", "گھر دا کم"),
}
PAY_SCHEDULES: dict[str, tuple[str, ...]] = {
    PaySchedule.DAILY: ("daily", "rozana", "roz", "har roz", "روزانہ", "روز", "ہر روز"),
    PaySchedule.WEEKLY: ("weekly", "hafta", "haftay", "hafte", "every week", "ہفتے", "ہفتہ", "ہفتہ وار"),
    PaySchedule.FORTNIGHTLY: ("fortnightly", "15 din", "pandrah din", "every 15 days", "پندرہ دن", "15 دن"),
    PaySchedule.MONTHLY: ("monthly", "mahina", "mahine", "every month", "مہینے", "مہینہ", "ماہانہ"),
}
WAGE_PERIODS: dict[str, tuple[str, ...]] = {
    WagePeriod.DAILY: (
        "daily",
        "per day",
        "a day",
        "rozana",
        "roz",
        "din ka",
        "dihari",
        "روزانہ",
        "روز",
        "دیہاڑی",
        "دن کا",
        "دن دی",
        "دن کے",
        "دن کی",
        "دن دے",
        "ہر دن",
        "فی دن",
        "روز کے",
        "ڈیلی",
        "یومیہ",
        "din ke",
        "din ki",
        "har din",
        "every day",
        "a day",
    ),
    WagePeriod.WEEKLY: (
        "weekly",
        "per week",
        "a week",
        "hafta",
        "haftay",
        "ہفتہ",
        "ہفتے",
        "ہفتہ وار",
        "ویکلی",
        "ہفتے کے",
        "ہر ہفتے",
    ),
    WagePeriod.MONTHLY: (
        "monthly",
        "per month",
        "a month",
        "mahina",
        "mahine",
        "tankhwah",
        "مہینہ",
        "مہینے",
        "ماہانہ",
        "تنخواہ",
        "منتھلی",
        "ماہوار",
        "مہینے کے",
        "مہینے کی",
        "مہینے دی",
    ),
}
_DEFAULT_PERIOD = {
    EmploymentType.DAILY_WAGE: WagePeriod.DAILY,
    EmploymentType.WEEKLY_WAGE: WagePeriod.WEEKLY,
    EmploymentType.MONTHLY_SALARY: WagePeriod.MONTHLY,
    EmploymentType.DOMESTIC_WORK: WagePeriod.MONTHLY,
}


def parse_choice(table: dict[str, tuple[str, ...]], text: str) -> Parsed:
    if text in table:
        return text, None
    key = _match(table, text)
    return (key, None) if key else (None, "not_understood")


def parse_wage(value: Any, text: str | None, employment_type: str | None) -> Parsed:
    if isinstance(value, dict):
        amount, period = parse_amount(str(value.get("amount", ""))), value.get("period")
    else:
        source = text or str(value or "")
        # "ایک دن کے بارہ سو" names one day, not an amount: drop it before reading the number.
        counted = re.sub(r"(?:^|\s)(?:ایک|اک|ek|ik|one|1) (?:دن|din|day)\b", " دن کے", source, flags=re.IGNORECASE)
        amount = parse_amount(counted) or find_sole_amount(counted)
        period, _ = parse_choice(WAGE_PERIODS, counted)
    if amount is None or amount <= 0 or amount > Decimal("10000000"):
        return None, "not_understood"
    if period is None and employment_type in _DEFAULT_PERIOD:
        period = _DEFAULT_PERIOD[EmploymentType(employment_type)]
    if period not in {p.value for p in WagePeriod}:
        return {"amount": _plain(amount)}, "wage_period"
    return {"amount": _plain(amount), "period": str(period)}, None


def parse_hours(text: str) -> Parsed:
    t = re.sub(r"(ghante|ghanta|ghantay|hours|hour|hrs|گھنٹے|گھنٹہ)", " ", _norm(text))
    number = parse_number(t.strip()) or find_sole_amount(t)
    if number is None or not Decimal(0) < number <= 24:
        return None, "not_understood"
    return _plain(number), None


WEEKDAYS: dict[str, tuple[str, ...]] = {
    Weekday.MONDAY: ("monday", "peer", "pir", "پیر", "سوموار", "somwar"),
    Weekday.TUESDAY: ("tuesday", "mangal", "منگل"),
    Weekday.WEDNESDAY: ("wednesday", "budh", "بدھ"),
    Weekday.THURSDAY: ("thursday", "jumerat", "jumeraat", "جمعرات"),
    Weekday.FRIDAY: ("friday", "jumma", "juma", "jumah", "جمعہ", "جمعے"),
    Weekday.SATURDAY: ("saturday", "hafta", "ہفتہ", "chhanchhar", "چھنچھر"),
    Weekday.SUNDAY: ("sunday", "itwaar", "itwar", "اتوار", "ایتوار"),
}
_NONE = ("none", "no", "koi nahi", "koi nai", "nahi", "کوئی نہیں", "کوئی نئیں", "نہیں", "کوئی چھٹی نہیں", "no day off")


def parse_weekdays(value: Any, text: str | None) -> Parsed:
    if isinstance(value, list):
        days = [d for d in value if d in {w.value for w in Weekday}]
        return days, None
    t = f" {_norm(text or str(value or ''))} "
    if any(f" {n} " in t for n in _NONE) and not any(f" {a} " in t for al in WEEKDAYS.values() for a in al):
        return [], None
    days = [key for key, aliases in WEEKDAYS.items() if any(f" {a} " in t for a in aliases)]
    return (days, None) if days else (None, "not_understood")


# ------------------------------------------------------------------ start date

_MONTHS = {
    1: ("january", "jan", "جنوری"),
    2: ("february", "feb", "فروری"),
    3: ("march", "mar", "مارچ"),
    4: ("april", "apr", "اپریل"),
    5: ("may", "مئی"),
    6: ("june", "jun", "جون"),
    7: ("july", "jul", "جولائی"),
    8: ("august", "aug", "اگست"),
    9: ("september", "sep", "ستمبر"),
    10: ("october", "oct", "اکتوبر"),
    11: ("november", "nov", "نومبر"),
    12: ("december", "dec", "دسمبر"),
}
_AGO = re.compile(
    r"(?P<n>.+?)\s+(?P<unit>saal|sal|years?|سال|mahin[ae]y?|months?|مہینے|مہینہ|hafte|weeks?|ہفتے)\s+(?:pehle|pehlay|pehlan|ago|پہلے|پہلاں)"
)


def parse_start_date(value: Any, text: str | None, today: date) -> Parsed:
    raw = str(value) if value is not None else (text or "")
    t = _norm(raw)
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
            parsed = date.fromisoformat(t)
            return (
                (None, "future_date") if parsed > today else ({"date": parsed.isoformat(), "approximate": False}, None)
            )
    except ValueError:
        return None, "not_understood"
    if m := re.fullmatch(r"(\d{1,2})[/-](\d{4})", t):
        month, year = int(m[1]), int(m[2])
        if 1 <= month <= 12:
            parsed = date(year, month, 1)
            return (
                (None, "future_date") if parsed > today else ({"date": parsed.isoformat(), "approximate": True}, None)
            )
    if m := _AGO.search(t):
        n = parse_number(m["n"].split()[-1]) or parse_number(m["n"])
        if n is None or n <= 0 or n > 60:
            return None, "not_understood"
        unit = m["unit"]
        months = int(n * 12) if unit[0] in "sy" or unit == "سال" else int(n) if unit[0] in "mم" else 0
        weeks = int(n) if months == 0 else 0
        y, mth = today.year, today.month - months
        while mth <= 0:
            y, mth = y - 1, mth + 12
        parsed = date(y, mth, 1) if months else date.fromordinal(today.toordinal() - 7 * weeks)
        return {"date": parsed.isoformat(), "approximate": True}, None
    year_match = re.search(r"\b(19[5-9]\d|20\d{2})\b", t)
    month = next((num for num, names in _MONTHS.items() if any(n in t.split() for n in names)), None)
    if year_match:
        parsed = date(int(year_match[1]), month or 1, 1)
        return (None, "future_date") if parsed > today else ({"date": parsed.isoformat(), "approximate": True}, None)
    # Everyday relative answers: "last month" / "this month" / "last year" / a month named without a year.
    words = set(t.split())
    last = bool(
        words
        & {
            "pichle",
            "pichlay",
            "pichli",
            "pichla",
            "pichhle",
            "pichhe",
            "pichhla",
            "pichhli",
            "last",
            "previous",
            "پچھلے",
            "پچھلی",
            "پچھلا",
            "پیچھے",
            "پیچھلے",
        }
    )
    this = bool(words & {"is", "this", "اس", "ایس", "ایہہ"})
    month_unit = bool(words & {"mahine", "mahinay", "mahina", "month", "مہینے", "مہینہ", "مہینا"})
    year_unit = bool(words & {"saal", "sal", "year", "سال", "ورھے", "ورھا", "ورہے"})
    if month is None and month_unit and (last or this):
        y, m = today.year, today.month - (1 if last else 0)
        if m == 0:
            y, m = y - 1, 12
        return {"date": date(y, m, 1).isoformat(), "approximate": True}, None
    if month is None and year_unit and (last or this):
        return {"date": date(today.year - (1 if last else 0), 1, 1).isoformat(), "approximate": True}, None
    if month is not None:
        y = today.year - (1 if last and year_unit else 0)
        parsed = date(y, month, 1)
        if parsed > today:
            parsed = date(y - 1, month, 1)
        return {"date": parsed.isoformat(), "approximate": True}, None
    if any(w in t for w in ("aaj", "آج", "today", "اج")):
        return {"date": today.isoformat(), "approximate": False}, None
    return None, "not_understood"


def parse_employer(text: str) -> Parsed:
    value = " ".join(text.split()).strip(" .!?؟۔")
    if _PHONE_OR_ID.search(value):
        return None, "no_phone_or_id"
    if 2 <= len(value) <= 120:
        return value, None
    return None, "not_understood"


def parse_language_answer(value: Any, text: str | None) -> Parsed:
    candidate = str(value) if value is not None else (text or "")
    if candidate in {"ur", "pa", "en"}:
        return candidate, None
    language = parse_language(candidate)
    if language is None:
        t = _norm(candidate)
        for code, words in {"pa": ("punjabi", "پنجابی"), "ur": ("urdu", "اردو"), "en": ("english", "انگریزی")}.items():
            if any(w in t for w in words):
                return code, None
        return None, "not_understood"
    return language.value, None


_NAME_MARKER = re.compile(r"نام|ناں|ناँ|\bname\b|\bnaam\b|\bnaa?n\b")


def job_given_as_name(answer: str | None, heard: str) -> bool:
    """A job title said without any "my name is" marker is not a name ("میں راج مستری آں")."""
    if not answer:
        return False
    code, error = parse_occupation(answer)
    return error is None and code in OCCUPATIONS and not _NAME_MARKER.search(normalize_text(heard))


def name_given_as_job(answer: str | None, heard: str) -> bool:
    """ "My name is …" answered to the job question is not an occupation."""
    if not answer:
        return False
    code, error = parse_occupation(answer)
    known_job = error is None and code in OCCUPATIONS
    return not known_job and bool(_NAME_MARKER.search(normalize_text(heard)))
