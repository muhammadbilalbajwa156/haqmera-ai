"""Resolve voice wage fields before sending the shared HaqDiary action to Core."""

from haqmera.schemas.common import pakistan_today
from haqmera.tools.number_parser import parse_date
from haqmera.voice.amounts import spoken_amount


def voice_payment_slots(record: dict) -> dict:
    normalized = record.copy()
    if isinstance(amount := record.get("amount_pkr"), str):
        value = spoken_amount(amount)
        normalized["amount_pkr"] = format(value, "f") if value is not None else None
    today = pakistan_today()
    for field in ("work_date", "payment_date"):
        if day := parse_date(record.get(field), today=today):
            normalized[field] = day.isoformat()
    return normalized
