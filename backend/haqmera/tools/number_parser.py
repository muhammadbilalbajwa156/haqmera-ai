"""Deterministic parsing of Pakistani wage amounts and relative dates."""

import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹\u066b٬", "01234567890123456789.,")
_URDU = (
    "صفر ایک دو تین چار پانچ چھ سات آٹھ نو دس گیارہ بارہ تیرہ چودہ پندرہ سولہ سترہ اٹھارہ انیس "
    "بیس اکیس بائیس تئیس چوبیس پچیس چھبیس ستائیس اٹھائیس انتیس تیس اکتیس بتیس تینتیس چونتیس پینتیس "
    "چھتیس سینتیس اڑتیس انتالیس چالیس اکتالیس بیالیس تینتالیس چوالیس پینتالیس چھیالیس سینتالیس اڑتالیس "
    "انچاس پچاس اکیاون باون ترپن چون پچپن چھپن ستاون اٹھاون انسٹھ ساٹھ"
).split()
_URDU += (
    "اکسٹھ باسٹھ تریسٹھ چونسٹھ پینسٹھ چھیاسٹھ سڑسٹھ اڑسٹھ انہتر ستر اکہتر بہتر تہتر چوہتر پچہتر چھہتر "
    "ستتر اٹھہتر اناسی اسی اکیاسی بیاسی تراسی چوراسی پچاسی چھیاسی ستاسی اٹھاسی نواسی نوے اکیانوے "
    "بانوے ترانوے چورانوے پچانوے چھیانوے ستانوے اٹھانوے ننانوے"
).split()
_ROMAN = (
    "zero|aik,ek|do|teen,tin|char,chaar|panch,paanch|chhe,chay,che,chhah,chah|saat,sat|aath,ath|nau,no|"
    "das,dass|gyarah,giyarah|bara,barah,baara|terah,tera|chaudah,choda|pandrah,pandra|solah,sola|satrah,satra|"
    "atharah,athara|unnees,unis|bees,bis"
).split("|")
_WORDS = {word: Decimal(i) for i, word in enumerate(_URDU)}
_WORDS.update({word: Decimal(i) for i, words in enumerate(_ROMAN) for word in words.split(",")})
_WORDS.update(
    {
        word: Decimal(i)
        for i, word in enumerate(
            "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
            "sixteen seventeen eighteen nineteen twenty".split()
        )
    }
)
_WORDS.update({"چھے": Decimal(6), "اٹھ": Decimal(8), "باون": Decimal(52), "چون": Decimal(54)})
# Pakistani Punjabi number words (Shahmukhi + Roman) that differ from Urdu.
_WORDS.update(
    {
        "اک": Decimal(1),
        "اکّ": Decimal(1),
        "ہک": Decimal(1),
        "تن": Decimal(3),
        "ترے": Decimal(3),
        "پنج": Decimal(5),
        "ستّ": Decimal(7),
        "ست": Decimal(7),
        "دس": Decimal(10),
        "یاراں": Decimal(11),
        "باراں": Decimal(12),
        "تیراں": Decimal(13),
        "چوداں": Decimal(14),
        "پندراں": Decimal(15),
        "سولاں": Decimal(16),
        "ستاراں": Decimal(17),
        "اٹھاراں": Decimal(18),
        "ویہہ": Decimal(20),
        "ویہ": Decimal(20),
        "تیہہ": Decimal(30),
        "چالی": Decimal(40),
        "پنجاہ": Decimal(50),
        "ik": Decimal(1),
        "ikk": Decimal(1),
        "trai": Decimal(3),
        "panj": Decimal(5),
        "vih": Decimal(20),
        "chali": Decimal(40),
        "panjah": Decimal(50),
        "satt": Decimal(7),
        "athth": Decimal(8),
        "yaaran": Decimal(11),
        "yaran": Decimal(11),
        "baaran": Decimal(12),
        "baran": Decimal(12),
        "teran": Decimal(13),
        "tera": Decimal(13),
        "chodan": Decimal(14),
        "pandran": Decimal(15),
        "solan": Decimal(16),
        "staran": Decimal(17),
        "satharan": Decimal(18),
    }
)
_SCALES = {
    "سو": 100,
    "سؤ": 100,
    "sau": 100,
    "so": 100,
    "hundred": 100,
    "ہزار": 1000,
    "هزار": 1000,
    "hazar": 1000,
    "hazaar": 1000,
    "thousand": 1000,
    "لاکھ": 100000,
    "lakh": 100000,
    "lac": 100000,
    "کروڑ": 10000000,
    "crore": 10000000,
    "karor": 10000000,
}
_FRACTIONS = {
    "ڈیڑھ": Decimal("1.5"),
    "dedh": Decimal("1.5"),
    "derh": Decimal("1.5"),
    "ڈھائی": Decimal("2.5"),
    "dhai": Decimal("2.5"),
    "dhaai": Decimal("2.5"),
    "آدھا": Decimal("0.5"),
    "adha": Decimal("0.5"),
    "نصف": Decimal("0.5"),
    "half": Decimal("0.5"),
}
_HALF_PLUS = frozenset({"ساڑھے", "ساڈھے", "sarhe", "saarhay", "sadhe", "saadhe"})
_PLUS = frozenset({"سوا", "sawa", "sava", "savaa"}) | _HALF_PLUS
_MINUS = frozenset({"پونے", "paune", "paunay", "pone", "ponay"})
# Every token parse_number understands as part of a number phrase (used by the Live output gate).
NUMBER_WORDS = frozenset(_WORDS) | frozenset(_SCALES) | frozenset(_FRACTIONS) | _PLUS | _MINUS
_CURRENCY = r"(?:pkr|rs\.?|rupees?|rup(?:ay|ey|iya|iye|e)|روپ(?:ے|یہ|یے)|رپيا|₨)"
_NUMBER = re.compile(r"[+-]?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+|[0-9]{1,2}(?:,[0-9]{2})+,[0-9]{3})(?:\.[0-9]+)?[km]?")
_NUMBER_WORD = "|".join(
    re.escape(word)
    for word in sorted(_WORDS.keys() | _SCALES.keys() | _FRACTIONS.keys() | _PLUS | _MINUS, key=len, reverse=True)
)
_AMOUNT_TOKEN = rf"(?:[+-]?[0-9]+(?:[.,][0-9]+)*[km]?|{_NUMBER_WORD})"
_AMOUNT_PHRASE = rf"{_AMOUNT_TOKEN}(?:[ \t]+{_AMOUNT_TOKEN}){{0,7}}"
_CURRENCY_AMOUNT = re.compile(
    rf"(?<![\w.,])(?:(?P<before>{_AMOUNT_PHRASE})[ \t]*{_CURRENCY}|{_CURRENCY}[ \t]*"
    rf"(?P<after>{_AMOUNT_PHRASE}))(?![\w])"
)
_HOURS = re.compile(rf"(?<![\w.,])({_AMOUNT_PHRASE})[ \t]*(?:hours?|hrs?|ghant(?:e|ay|a)|گھنٹ[ہے])\b")
_TODAY = frozenset({"aaj", "aj", "ajj", "آج", "اج", "today"})  # ajj/اج = Punjabi
_YESTERDAY = frozenset({"yesterday", "yday", "last day", "گزشتہ کل", "گزشتہ روز", "guzishta kal", "baita kal"})
_TOMORROW = frozenset({"tomorrow", "آنے والا کل", "ane wala kal", "agla kal"})
_KAL = frozenset({"kal", "کل"})
_PARSON = frozenset({"parson", "parso", "perso", "پرسوں", "پرسو", "پرسو‌ں"})
_DATE_WORDS = sorted(_TODAY | _YESTERDAY | _TOMORROW | _KAL | _PARSON, key=len, reverse=True)
_DATE_IN_TEXT = re.compile(
    rf"(?<!\w)(?:[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}|[0-9]{{1,2}}[/-][0-9]{{1,2}}[/-][0-9]{{4}}|"
    rf"{'|'.join(map(re.escape, _DATE_WORDS))})(?!\w)"
)
_NUMBER_IN_TEXT = re.compile(rf"(?<![\w.,]){_AMOUNT_TOKEN}(?!\w|[.,][0-9])")
DateDirection = Literal["past", "future"]


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_DIGITS).casefold()
    return "".join(c for c in text if unicodedata.category(c) not in {"Mn", "Cf"}).strip()


def grounded_span(value: object, text: str) -> bool:
    if isinstance(value, int | Decimal) and not isinstance(value, bool):
        value = str(value)
    if not isinstance(value, str):
        return False
    phrase = " ".join(normalize_text(value).split())
    source = " ".join(normalize_text(text).split())
    return bool(phrase and re.search(rf"(?<![\w.,]){re.escape(phrase)}(?!\w|[.,][0-9])", source))


def _numeric(token: str) -> Decimal | None:
    if _NUMBER.fullmatch(token) is None:
        return None
    multiplier = {"k": 1000, "m": 1000000}.get(token[-1], 1)
    if multiplier != 1:
        token = token[:-1]
    value = Decimal(token.replace(",", ""))
    return value if multiplier == 1 else value * multiplier


def parse_number(value: object) -> Decimal | None:
    """Parse a standalone number. Ambiguous or malformed phrases return None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float | Decimal):
        number = Decimal(str(value))
        return number if number.is_finite() else None
    if not isinstance(value, str) or len(value) > 100:
        return None
    text = normalize_text(value)
    text = re.sub(rf"^{_CURRENCY}\s*|\s*{_CURRENCY}$", "", text).strip()
    if text.endswith("/-"):
        text = text[:-2].strip()
    numeric = _numeric(text)
    if numeric is not None:
        return numeric
    tokens = text.split()
    total = Decimal(0)
    current: Decimal | None = None
    last_scale = 100000000
    modifier = Decimal(0)
    for token in tokens:
        if token in _PLUS | _MINUS:
            if current is not None or modifier:
                return None
            modifier = (
                -Decimal("0.25") if token in _MINUS else Decimal("0.5") if token in _HALF_PLUS else Decimal("0.25")
            )
        elif token in _SCALES:
            scale = _SCALES[token]
            if scale >= last_scale:
                return None
            total += (current if current is not None else Decimal(1) + modifier) * scale
            last_scale, current, modifier = scale, None, Decimal(0)
        else:
            number = _WORDS.get(token, _FRACTIONS.get(token))
            if number is None:
                number = _numeric(token)
            if current is not None or number is None or (last_scale != 100000000 and number >= last_scale):
                return None
            current, modifier = number + modifier, Decimal(0)
    return total + (current or 0) if tokens and not modifier else None


def parse_amount(value: object) -> Decimal | None:
    return parse_number(value)


def find_amount(text: str) -> Decimal | None:
    amounts = {
        number
        for match in _CURRENCY_AMOUNT.finditer(normalize_text(text))
        if (number := parse_amount(match["before"] or match["after"])) is not None
    }
    return next(iter(amounts)) if len(amounts) == 1 else None


def find_hours(text: str) -> Decimal | None:
    amounts = {
        hours for match in _HOURS.finditer(normalize_text(text)) if (hours := parse_number(match[1])) is not None
    }
    return next(iter(amounts)) if len(amounts) == 1 else None


def parse_date(value: object, *, today: date, direction: DateDirection | None = None) -> date | None:
    if type(value) is date:
        return value
    if not isinstance(value, str):
        return None
    text = " ".join(normalize_text(value).split())
    if text in _TODAY:
        return today
    days = 0
    if text in _YESTERDAY:
        days = -1
    elif text in _TOMORROW:
        days = 1
    elif text in _KAL | _PARSON:
        if direction is None:
            return None
        days = (1 if text in _KAL else 2) * (-1 if direction == "past" else 1)
    if days:
        try:
            return today + timedelta(days=days)
        except OverflowError:
            return None
    try:
        if re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", text):
            return date.fromisoformat(text)
        if match := re.fullmatch(r"([0-9]{1,2})([/-])([0-9]{1,2})\2([0-9]{4})", text):
            return date(int(match[4]), int(match[3]), int(match[1]))
    except ValueError:
        return None
    return None


def find_date_phrases(text: str) -> set[str]:
    return set(_DATE_IN_TEXT.findall(normalize_text(text)))


_PHRASE_IN_TEXT = re.compile(rf"(?<![\w.,]){_AMOUNT_PHRASE}(?!\w|[.,][0-9])")


def find_sole_amount(text: str) -> Decimal | None:
    """The single number phrase left after removing dates and hours, else None (ambiguous or absent).

    Used only for wage-record requests, whose amount is always shown back to the worker for confirmation.
    """
    remaining = _DATE_IN_TEXT.sub(" ", _HOURS.sub(" ", normalize_text(text)))
    values = {
        value
        for match in _PHRASE_IN_TEXT.finditer(remaining)
        if match[0] not in {"do", "so", "no"} and (value := parse_amount(match[0])) is not None
    }
    return next(iter(values)) if len(values) == 1 else None


def has_amount_candidate(text: str) -> bool:
    possible_amounts = _DATE_IN_TEXT.sub(" ", _HOURS.sub(" ", normalize_text(text)))
    return any(match[0] not in {"do", "so", "no"} for match in _NUMBER_IN_TEXT.finditer(possible_amounts))
