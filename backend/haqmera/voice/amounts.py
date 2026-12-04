"""Conservative normalization for spoken Pakistani rupee amounts."""

import re
from decimal import Decimal

from haqmera.tools.number_parser import normalize_text, parse_amount

# Alternative pronunciations used for the same number in Shahmukhi and Roman Punjabi.
_VARIANTS = {
    "ساڈے": "ساڈھے",
    "ساڑھےـ": "ساڑھے",
    "باران": "باراں",
    "پندرہں": "پندراں",
    "سارھے": "ساڑھے",
    "ڈیرھ": "ڈیڑھ",
    "ڈائی": "ڈھائی",
    "saarhe": "sarhe",
    "sare": "sarhe",
    "saadhey": "saadhe",
    "pandraan": "pandran",
}
_VARIANT_PATTERN = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, _VARIANTS)) + r")(?!\w)", re.IGNORECASE)
_UNCERTAINTY = re.compile(
    r"\b(?:or|about|roughly|around|maybe|approximately|between|ya|yaa|taqreeban|taqriban|"
    r"یا|تقریبا|اندازا|شاید|لگ بھگ|کے لگ بھگ|کوئی|کجھ|وچوں)\b|[?؟+−‐-―]|(?<!/)-"
)


def normalize_amount_words(text: str) -> str:
    # Preserve the original input apart from aliases and dialect spellings.
    return _VARIANT_PATTERN.sub(lambda match: _VARIANTS[match[0].casefold()], text)


def spoken_amount(phrase: str) -> Decimal | None:
    normalized = normalize_amount_words(normalize_text(phrase))
    if _UNCERTAINTY.search(normalized):
        return None
    value = parse_amount(normalized)
    if value is None or value <= 0 or value.normalize().as_tuple().exponent < -2:
        return None
    return value
