"""Resolve employment location using the Phase 2 province and district aliases."""

import re

from haqmera.assistant.parsing import DISTRICTS, PROVINCES, parse_province
from haqmera.schemas.assistant import Province
from haqmera.schemas.rights import Jurisdiction
from haqmera.tools.number_parser import normalize_text

_PROVINCES = {
    Province.ISLAMABAD: Jurisdiction.ISLAMABAD,
    Province.AZAD_JAMMU_KASHMIR: Jurisdiction.AZAD_KASHMIR,
}

_QUESTION_PLACES = {
    normalize_text(alias): province
    for province, aliases in (*PROVINCES.items(), *DISTRICTS.values())
    for alias in aliases
}
_PLACE_PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(_QUESTION_PLACES, key=len, reverse=True))) + r")(?!\w)"
)


def jurisdiction_for_province(province: str | None) -> Jurisdiction | None:
    if not province or not province.strip():
        return None
    normalized = province.strip().casefold().replace("-", "_")
    if normalized in Jurisdiction:
        return Jurisdiction(normalized)
    parsed, _ = parse_province(normalized)
    value = parsed["province"] if isinstance(parsed, dict) else parsed
    if value is None:
        return None
    return _as_jurisdiction(value)


def _as_jurisdiction(province: str) -> Jurisdiction:
    return _PROVINCES[province] if province in _PROVINCES else Jurisdiction(province)


def jurisdictions_in_question(question: str) -> set[Jurisdiction]:
    words = " ".join(re.findall(r"[^\W_]+", normalize_text(question)))
    return {_as_jurisdiction(_QUESTION_PLACES[match[0]]) for match in _PLACE_PATTERN.finditer(words)}
