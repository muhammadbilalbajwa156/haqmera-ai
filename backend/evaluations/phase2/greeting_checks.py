"""Independent Decimal oracle for seeded daily-rate jobs and briefing provenance."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from random import Random

from evaluations.phase2.http import Worker
from haqmera.assistant import copy
from haqmera.core.localization import for_speech
from haqmera.schemas.common import utcnow
from haqmera.schemas.domain import EmploymentInfo, WageEntry, WorkerProfile
from haqmera.schemas.envelope import PendingConfirmation, ProposedStateChange
from haqmera.storage.local import LocalDevRepository

CENT = Decimal("0.01")
SHORTFALL_RATE = Decimal("1200.50")
MONEY_TOKEN = re.compile(r"(?<![\w,])\d+(?:,\d{3})*(?:\.\d+)?(?![\w,])")
# Wording comes from the reviewed copy itself (native-speaker review changes it); the checks stay on numbers.
_LOCALE_INDEX = {("ur", "native"): 0, ("ur", "roman"): 1, ("pa", "native"): 2, ("en", "native"): 3}


def _line(key: str, index: int) -> str:
    return re.sub(r"\{\w+\}", "{}", copy.GREETING[key][index]).rstrip(".۔")


MISSING_COPY = {
    locale: (_line("today_missing", index), _line("month_none", index)) for locale, index in _LOCALE_INDEX.items()
}
# Context around the displayed value keeps a correct month amount in a "today" sentence from passing.
NUMBER_COPY = {
    locale: tuple(_line(key, index) for key in ("today_recorded", "month_total", "shortfall", "pending"))
    for locale, index in _LOCALE_INDEX.items()
}
SPOKEN_KEYS = ("today_total", "month_total", "month_shortfall", "pending_confirmations")


@dataclass(frozen=True)
class Case:
    today: date
    rows: tuple[WageEntry, ...]
    pending: tuple[PendingConfirmation, ...]
    rate: Decimal | None
    language: str = "en"
    script: str = "native"
    standard_hours: Decimal = Decimal(8)
    overtime_multiplier: Decimal = Decimal("1.5")

    def day_shortage(self, rows: list[WageEntry]) -> Decimal:
        """Shortfall for one job-day: all receipts for the same job and work date settle one obligation (the
        production rule since audit fix 7); the day's hours are the largest recorded."""
        if self.rate is None or not rows:
            return Decimal(0)
        hours = max((row.hours_worked for row in rows if row.hours_worked is not None), default=None)
        overtime = max(Decimal(0), (hours or self.standard_hours) - self.standard_hours)
        expected = self.rate + overtime * self.rate / self.standard_hours * self.overtime_multiplier
        received = sum((row.amount_received_pkr for row in rows), Decimal(0))
        return max(Decimal(0), expected.quantize(CENT, rounding=ROUND_HALF_UP) - received)

    def shortage(self, row: WageEntry) -> Decimal:
        if self.rate is None:
            return Decimal(0)
        overtime = max(Decimal(0), (row.hours_worked or self.standard_hours) - self.standard_hours)
        expected = self.rate + overtime * self.rate / self.standard_hours * self.overtime_multiplier
        return max(Decimal(0), expected.quantize(CENT, rounding=ROUND_HALF_UP) - row.amount_received_pkr)


def wage(uid: str, index: int, day: date, amount: Decimal | str, hours: int | None = None) -> WageEntry:
    return WageEntry(
        entry_id=f"wage-{index}",
        user_id=uid,
        work_date=day,
        amount_received_pkr=amount,
        hours_worked=hours,
        idempotency_key=f"seed-wage-{index}",
        source_request_id=f"seed-request-{index}",
    )


def pending(uid: str, index: int, *, resolved: bool = False, expired: bool = False) -> PendingConfirmation:
    return PendingConfirmation(
        confirmation_id=f"pending-{index}",
        user_id=uid,
        session_id=f"seed-session-{index}",
        request_id=f"seed-request-{index}",
        expires_at=utcnow() + timedelta(hours=-1 if expired else 3),
        resolved=resolved,
        change=ProposedStateChange(
            change_id=f"seed-change-{index}", kind="profile_update", payload={}, summary_for_user="Synthetic check"
        ),
    )


async def seed(repo: LocalDevRepository, uid: str, case: Case) -> None:
    employment = EmploymentInfo(
        pay_basis="daily" if case.rate is not None else None,
        agreed_rate_pkr=case.rate,
        standard_hours_per_day=case.standard_hours,
        overtime_multiplier=case.overtime_multiplier,
    )
    await repo.upsert_profile(
        WorkerProfile(
            user_id=uid,
            onboarding_completed=True,
            language_confirmed=True,
            preferred_language=case.language,
            preferred_script=case.script,
            employment=employment,
        ),
        expected_version=None,
    )
    for row in case.rows:
        await repo.create_wage_entry(row)
    for confirmation in case.pending:
        await repo.save_confirmation(confirmation)


def random_case(rng: Random, uid: str, today: date) -> Case:
    month_start = today.replace(day=1)
    previous_month = month_start - timedelta(days=1)
    language, script = rng.choice(list(MISSING_COPY))
    rows = []
    for index in range(rng.randrange(18)):
        # Repeat today's date to exercise separate records for the same day.
        day = rng.choice([today, previous_month, month_start + timedelta(days=rng.randrange(today.day))])
        rows.append(wage(uid, index, day, Decimal(rng.randrange(45_000, 185_001)) / 100, rng.choice([None, 8, 10])))
    states = [rng.choice(["expired", "resolved", "open"]) for _ in range(rng.randrange(6))]
    confirmations = tuple(
        pending(uid, index, expired=state == "expired", resolved=state == "resolved")
        for index, state in enumerate(states)
    )
    return Case(today, tuple(rows), confirmations, rng.choice([None, SHORTFALL_RATE]), language, script)


def greeting(worker: Worker, **overrides) -> dict:
    result = worker.send("POST", "/assistant/greeting", {"event": "app_open", **overrides})
    assert result["model_calls"] == 0, "greeting called the model"
    return result


def _received(rows: Iterable[WageEntry]) -> Decimal:
    return sum((row.amount_received_pkr for row in rows), Decimal(0))


def check_briefing(briefing: dict, case: Case) -> None:
    # Verify both membership and re-summing of listed sources so omissions cannot pass a self-consistency check.
    monthly = [row for row in case.rows if case.today.replace(day=1) <= row.work_date <= case.today]
    daily = [row for row in monthly if row.work_date == case.today]
    days: dict[tuple[str | None, date], list[WageEntry]] = {}
    for row in monthly:
        days.setdefault((row.employment_id, row.work_date), []).append(row)
    short = [row for rows in days.values() if case.day_shortage(rows) > 0 for row in rows]
    open_ids = {p.confirmation_id for p in case.pending if not p.resolved and p.expires_at > utcnow()}
    rows_by_id = {row.entry_id: row for row in case.rows}
    expected_ids = {}
    if daily:
        expected_ids["today_total"] = {row.entry_id for row in daily}
    if monthly:
        expected_ids["month_total"] = expected_ids["records_this_month"] = {row.entry_id for row in monthly}
    if short:
        expected_ids["month_shortfall"] = {row.entry_id for row in short}
    if open_ids:
        expected_ids["pending_confirmations"] = open_ids

    facts = {fact["key"]: fact for fact in briefing["facts"]}
    assert len(facts) == len(briefing["facts"]), "duplicate fact keys"
    assert set(facts) == set(expected_ids), "missing or unexpected briefing facts"
    numerals = {}
    provenance_mismatches = []
    for key, fact in facts.items():
        ids = fact["source_record_ids"]
        assert len(ids) == len(set(ids)), f"{key}: repeated source"
        if key == "month_shortfall":
            cited: dict[tuple[str | None, date], list[WageEntry]] = {}
            for id_ in ids:
                row = rows_by_id[id_]
                cited.setdefault((row.employment_id, row.work_date), []).append(row)
            expected = sum((case.day_shortage(rows) for rows in cited.values()), Decimal(0))
        elif key in {"today_total", "month_total"}:
            expected = _received(rows_by_id[id_] for id_ in ids)
        else:
            expected = Decimal(len(ids))
        if key in SPOKEN_KEYS:
            numerals[key] = expected
        assert Decimal(fact["value"]) == expected, f"{key}: fact value differs from listed sources"
        if set(ids) != expected_ids[key]:
            provenance_mismatches.append(key)

    locale = case.language, case.script
    missing_today, missing_month = MISSING_COPY[locale]
    assert (missing_today in briefing["text"]) == (not daily), "incorrect missing-today line"
    assert (missing_month in briefing["text"]) == (not monthly), "incorrect missing-month line"
    for key, template in zip(SPOKEN_KEYS, NUMBER_COPY[locale], strict=True):
        if key in numerals:
            left, right = template.split("{}")
            pattern = re.escape(left) + f"({MONEY_TOKEN.pattern})" + re.escape(right)
            matches = re.findall(pattern, briefing["text"])
            assert len(matches) == 1, f"{key}: briefing line missing or repeated"
            assert Decimal(matches[0].replace(",", "")) == numerals[key], f"{key}: wrong value in briefing text"
    visible = [Decimal(token.replace(",", "")) for token in MONEY_TOKEN.findall(briefing["text"])]
    assert sorted(visible) == sorted(numerals.values()), "visible numbers differ from source-backed facts"
    # Spoken segments are the speech form of the text (digits without separators; verified TTS reading).
    assert briefing["speak_segments"] and " ".join(briefing["speak_segments"]) == for_speech(briefing["text"])
    assert not provenance_mismatches, f"{', '.join(provenance_mismatches)}: source IDs differ from contributing records"
