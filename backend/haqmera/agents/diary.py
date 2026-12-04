"""Parse grounded router slots and propose HaqDiary actions without a second model call."""

from __future__ import annotations

import json
import re
from datetime import date, time, timedelta
from decimal import Decimal
from hashlib import sha256
from typing import Any

from pydantic import ValidationError

from haqmera.assistant.copy import option_label
from haqmera.assistant.employment import list_employment
from haqmera.assistant.parsing import parse_hours, parse_weekdays
from haqmera.automation.copy3 import REMINDER_COPY, pick, render_alert
from haqmera.automation.proposals import DiaryProposal, ReminderSchedule
from haqmera.core.interfaces import AgentDeps, Principal
from haqmera.core.localization import Locale, locale_of, money
from haqmera.runtime.errors import Unavailable
from haqmera.schemas.assistant import EmploymentProfile, Weekday
from haqmera.schemas.common import ExecutionStatus, InputSource, Intent, pakistan_today
from haqmera.schemas.diary import (
    FINANCIAL_KINDS,
    AlertStatus,
    DiaryRecordInput,
    PaymentMethod,
    PaymentType,
    RecordKind,
    RecordSource,
    ReminderKind,
    ReportKind,
    ReportRequest,
)
from haqmera.schemas.envelope import AgentResult, NextAction, ProposedStateChange, StateChangeKind, TaskEnvelope
from haqmera.tools.number_parser import (
    find_amount,
    find_date_phrases,
    find_hours,
    find_sole_amount,
    grounded_span,
    normalize_text,
    parse_amount,
    parse_date,
    parse_number,
)

DIARY_INTENTS = frozenset(
    {Intent.ATTENDANCE_RECORD, Intent.ALERTS_REVIEW, Intent.REMINDER_SETUP, Intent.REPORT_REQUEST}
)
DIARY_TOOLS = ("list_employment", "list_alerts")
_COMPOUND = "work_day_payment"
_FOREIGN = re.compile(r"[$€£]|\b(?:usd|eur|gbp|aed|dollars?|euros?|dirhams?)\b")
_FUTURE = re.compile(r"\b(?:will work|will (?:get|receive)|will be paid|milay ga|mile ga|ملے گا|ملیں گے)\b")
_KIND_CUES = {
    RecordKind.ADVANCE: r"advances?|advance payment|پیشگی|ایڈوانس|ادھار|peshgi",
    RecordKind.DEDUCTION: r"deduct\w*|katoti|kaat\w*|کاٹ\w*|کٹوتی|کٹے",
    RecordKind.OVERTIME: r"overtime|over time|extra hours?|اوور ٹائم|اضافی|izafi",
    RecordKind.ABSENCE: r"absent|absence|missed work|did not work|didn't work|غیر حاضر|غیر حاضری|nahi gaya|نہیں گیا",
    RecordKind.HOLIDAY: r"holiday|day off|chutti|chhutti|چھٹی",
    RecordKind.PAYMENT: r"payment|received|got paid|salary|tankhwah|تنخواہ|ادائیگی|ملے|ملی|ملی اے|دتے|ملے نیں",
}
_WORK = re.compile(r"\b(?:i worked|worked|kaam kiya|kaam kia|kam kita|کام کیا|کم کیتا)\b")
_PAID = re.compile(r"\b(?:got|received|paid me|mil[ae]y?|milay|ditte|ملے|ملی|دتے|دِتے)\b")
_SENTENCE_BREAK = r"[!?;؛۔]|(?<!\brs)\.(?=\s)"
_CLAUSE_JOIN = re.compile(rf"\b(?:and|aur|te|اور|تے)\b|{_SENTENCE_BREAK}")
_PUNJABI_THREE = re.compile(r"\bتن\b")
_EXTRA_HOURS = re.compile(r"\b(?:extra|additional|izafi|اضافی)\s+(?=hours?\b|hrs?\b|ghant|گھنٹ)")

_ASK = (
    "ریکارڈ مکمل کرنے کے لیے یہ بتائیں {fields}۔",
    "Record mukammal karne ke liye yeh batayein {fields}.",
    "ریکارڈ پورا کرن لئی ایہہ دسو {fields}۔",
    "Please provide {fields} so I can prepare the record.",
)
_ASK_JOB = (
    "یہ کس کام کا ریکارڈ ہے؟ اپنی نوکری منتخب کریں۔",
    "Yeh kis kaam ka record hai? Apni naukri chunein.",
    "ایہہ کیہڑے کم دا ریکارڈ اے؟ اپنی نوکری چنو۔",
    "Which job is this for? Please choose a job.",
)
_NO_JOB = (
    "پہلے اپنی نوکری کی تفصیل درج کریں۔",
    "Pehle apni naukri ki tafseel darj karein.",
    "پہلاں اپنی نوکری دی تفصیل لکھو۔",
    "Add your job details first.",
)
_CONFIRM = (
    "{details}۔ کیا یہ محفوظ کر دوں؟",
    "{details}. Kya yeh mehfooz kar doon?",
    "{details}۔ ایہہ محفوظ کر دیاں؟",
    "{details}. Save this?",
)
_RECORD_READBACK = ("جی، ", "Ji, ", "جی، ", "Sure, ")
_SAVED = {
    StateChangeKind.DIARY_RECORD_CREATE: (
        "ریکارڈ ڈائری میں محفوظ ہو گیا۔",
        "Record diary mein mehfooz ho gaya.",
        "ریکارڈ ڈائری وچ محفوظ ہو گیا اے۔",
        "Saved to your diary.",
    ),
    StateChangeKind.REMINDER_SET: (
        "یاد دہانی محفوظ ہو گئی۔",
        "Yaad dehani mehfooz ho gayi.",
        "یاد دہانی محفوظ ہو گئی اے۔",
        "Reminder saved.",
    ),
}
_NO_ALERTS = (
    "ابھی آپ کی ڈائری میں کوئی نئی اطلاع نہیں ہے۔",
    "Abhi aap ki diary mein koi nayi ittila nahi hai.",
    "ہن تہاڈی ڈائری وچ کوئی نویں اطلاع نہیں اے۔",
    "You have no active diary alerts.",
)
_REPORT = (
    "رپورٹ بنانے کے لیے ایپ میں رپورٹ والا صفحہ کھولیں۔",
    "Report banane ke liye app mein report wala safha kholein.",
    "رپورٹ بناؤن لئی ایپ وچ رپورٹ والا صفحہ کھولو۔",
    "Open reports in the app to create your report.",
)
_LABELS = {
    "job": ("نوکری", "naukri", "نوکری", "job"),
    "work_date": ("کام کی تاریخ", "kaam ki tareekh", "کم دی تاریخ", "the work date"),
    "payment_date": ("ادائیگی کی تاریخ", "adaigi ki tareekh", "ادائیگی دی تاریخ", "the payment date"),
    "amount_pkr": ("رقم روپے میں", "raqam rupay mein", "رقم روپے وچ", "the amount in rupees"),
    "cash_received_pkr": ("ملی ہوئی رقم", "mili hui raqam", "ملی ہوئی رقم", "cash received"),
    "gross_pkr": ("کٹوتی سے پہلے کی رقم", "katoti se pehle ki raqam", "کٹوتی توں پہلاں دی رقم", "gross pay"),
    "hours_worked": ("کام کے گھنٹے", "kaam ke ghantay", "کم دے گھنٹے", "the hours worked"),
    "overtime_hours": ("اضافی گھنٹے", "izafi ghantay", "ودھ گھنٹے", "the overtime hours"),
    "record": ("درست تفصیل", "durust tafseel", "صحیح تفصیل", "the correct record details"),
    "reminder": (
        "یاد دہانی کا وقت اور دن",
        "yaad dehani ka waqt aur din",
        "یاد دہانی دا ویلا تے دن",
        "when to remind you",
    ),
    "covers_from": ("مدت کی پہلی تاریخ", "muddat ki pehli tareekh", "مدت دی پہلی تاریخ", "the period start date"),
    "covers_to": ("مدت کی آخری تاریخ", "muddat ki aakhri tareekh", "مدت دی آخری تاریخ", "the period end date"),
    "payment_method": ("ادائیگی کا طریقہ", "adaigi ka tareeqa", "ادائیگی دا طریقہ", "payment method"),
    "deduction_reason": ("کٹوتی کی وجہ", "katoti ki wajah", "کٹوتی دی وجہ", "reason for the deduction"),
    "note": ("نوٹ", "note", "نوٹ", "note"),
}
_KIND_LABELS = {
    RecordKind.WORK_DAY: ("کام کا دن", "kaam ka din", "کم دا دن", "worked"),
    RecordKind.PAYMENT: ("ادائیگی ملی", "adaigi mili", "ادائیگی ملی", "payment received"),
    RecordKind.ADVANCE: ("پیشگی رقم ملی", "peshgi raqam mili", "پیشگی پیسے ملے", "advance received"),
    RecordKind.DEDUCTION: ("کٹوتی ہوئی", "katoti hui", "کٹوتی ہوئی", "deduction"),
    RecordKind.OVERTIME: ("اوور ٹائم کیا", "overtime kiya", "اوور ٹائم کیتا", "overtime worked"),
    RecordKind.HOLIDAY: ("چھٹی تھی", "chhutti thi", "چھٹی سی", "day off"),
    RecordKind.ABSENCE: ("غیر حاضری", "ghair hazri", "غیر حاضری", "absence"),
    RecordKind.NOTE: _LABELS["note"],
}
_PAYMENT_LABELS = {
    PaymentType.PARTIAL: ("جزوی ادائیگی", "juzvi adaigi", "جزوی ادائیگی", "partial payment"),
    PaymentType.SALARY: ("تنخواہ ملی", "tankhwah mili", "تنخواہ ملی", "salary received"),
    PaymentType.BONUS: ("بونس ملا", "bonus mila", "بونس ملیا", "bonus received"),
    PaymentType.WAGE: ("اجرت ملی", "ujrat mili", "مزدوری ملی", "wages received"),
}
_PAYMENT_METHOD_LABELS = {
    PaymentMethod.CASH: ("نقد", "naqd", "نقد", "cash"),
    PaymentMethod.BANK: ("بینک", "bank", "بینک", "bank"),
    PaymentMethod.JAZZCASH: ("جاز کیش", "JazzCash", "جاز کیش", "JazzCash"),
    PaymentMethod.EASYPAISA: ("ایزی پیسہ", "Easypaisa", "ایزی پیسہ", "Easypaisa"),
    PaymentMethod.OTHER: ("دوسرا طریقہ", "doosra tareeqa", "ہور طریقہ", "other"),
}
_RUPEES = ("{amount} روپے", "{amount} rupay", "{amount} روپے", "Rs {amount}")


class MissingDetails(ValueError):
    def __init__(self, *fields: str) -> None:
        self.fields = list(fields)


def _grounded(task: TaskEnvelope, key: str) -> str | None:
    raw = task.extracted_slots.get(key)
    return raw if isinstance(raw, str) and grounded_span(raw, task.untrusted_input) else None


def _source(task: TaskEnvelope) -> RecordSource:
    if task.context.get("explicit_action"):
        return RecordSource.MANUAL
    return RecordSource.VOICE if task.source == InputSource.VOICE_TRANSCRIPT else RecordSource.TEXT


def uses_diary(intent: Intent, slots: dict[str, Any], text: str) -> bool:
    if intent in DIARY_INTENTS:
        return True
    if intent != Intent.DAILY_WAGE_RECORD:
        return False
    return any(key in slots for key in ("kind", "diary_kind", "record", "employment_id")) or _looks_compound(text)


def _looks_compound(text: str) -> bool:
    normalized = normalize_text(text)
    return bool(_WORK.search(normalized) and _PAID.search(normalized) and find_hours(text) is not None)


def _record_kind(task: TaskEnvelope) -> str:
    text = normalize_text(task.untrusted_input)
    if _looks_compound(text):
        return _COMPOUND
    suggested = task.extracted_slots.get("diary_kind", task.extracted_slots.get("kind"))
    if suggested == _COMPOUND:
        if _WORK.search(text) and _PAID.search(text):
            return _COMPOUND
        raise MissingDetails("record")
    if suggested in (RecordKind.HOLIDAY, RecordKind.ABSENCE):
        for kind in (RecordKind.ABSENCE, RecordKind.HOLIDAY):
            if re.search(rf"\b(?:{_KIND_CUES[kind]})\b", text):
                return kind
    if isinstance(suggested, str) and suggested in RecordKind:
        return suggested
    for kind, cues in _KIND_CUES.items():
        if re.search(rf"\b(?:{cues})\b", text):
            return kind
    return RecordKind.PAYMENT if task.primary_intent == Intent.DAILY_WAGE_RECORD else RecordKind.WORK_DAY


def _date(raw: object, today: date, field: str) -> date:
    result = parse_date(raw, today=today, direction="past")
    if result is None and isinstance(raw, str):
        previous = re.fullmatch(r"(?:last|pichle|pichlay|گزشتہ|پچھلے) (.+)", normalize_text(raw))
        if previous:
            weekdays, _ = parse_weekdays(None, previous[1])
            if weekdays and len(weekdays) == 1:
                delta = (today.weekday() - tuple(Weekday).index(weekdays[0])) % 7 or 7
                result = today - timedelta(days=delta)
    if result is None or result > today:
        raise MissingDetails(field)
    return result


def _clause_date(clause: str, slot: str | None, coverage: set[str]) -> str | None:
    dates = find_date_phrases(clause) - coverage
    if dates:
        return next(iter(dates)) if len(dates) == 1 else None
    if slot and grounded_span(slot, clause) and normalize_text(slot) not in coverage:
        return slot
    return None


def _compound_dates(
    text: str, work_slot: str | None, payment_slot: str | None, shared_slot: str | None, coverage: set[str]
) -> tuple[str | None, str | None]:
    work = _WORK.search(text)
    paid = _PAID.search(text, work.end()) if work else None
    if work and paid:
        joins = list(_CLAUSE_JOIN.finditer(text, work.end(), paid.start()))
        if joins:
            join = joins[-1]
            payment_clause = re.split(_SENTENCE_BREAK, text[join.end() :], maxsplit=1)[0]
            work_date = _clause_date(text[: join.start()], work_slot or shared_slot, coverage)
            payment_date = _clause_date(payment_clause, payment_slot, coverage)
            return work_date, payment_date or (shared_slot if work_date else None)
    return work_slot or shared_slot, payment_slot or shared_slot


def _natural_record(task: TaskEnvelope) -> list[dict[str, Any]]:
    text = task.untrusted_input
    normalized = normalize_text(text)
    kind = _record_kind(task)
    today = pakistan_today()
    dates = find_date_phrases(text)
    common_slot = _grounded(task, "date")
    work_slot = _grounded(task, "work_date")
    payment_slot = _grounded(task, "payment_date")
    cover_start = _grounded(task, "covers_from")
    cover_end = _grounded(task, "covers_to")
    coverage = {normalize_text(value) for value in (cover_start, cover_end) if value}
    date_terms = dates - coverage
    shared_date = next(iter(date_terms)) if len(date_terms) == 1 else None
    if not date_terms and not (cover_start or cover_end):
        shared_date = normalize_text(common_slot) if common_slot else None
    amount = None
    if kind in FINANCIAL_KINDS or kind == _COMPOUND:
        if _FOREIGN.search(normalized):
            raise MissingDetails("amount_pkr")
        # Ground the amount both in the transcript and in its role as money.
        currency_amount = find_amount(text)
        raw_amount = _grounded(task, "amount")
        amount = currency_amount
        if raw_amount is not None:
            candidate = parse_amount(raw_amount)
            non_dates = normalized
            for phrase in dates:
                non_dates = non_dates.replace(phrase, " ")
            phrase = normalize_text(raw_amount)
            near_payment_verb = re.search(
                rf"\b(?:received|got|deducted)\s+(?:paid\s+)?{re.escape(phrase)}(?![\w.,])",
                non_dates,
            )
            sole_amount = (
                currency_amount is None
                and phrase not in {"دو", "do", "so", "no"}
                and candidate == find_sole_amount(non_dates)
            )
            amount = candidate if candidate == currency_amount or near_payment_verb or sole_amount else None
        if amount is None or amount <= 0:
            raise MissingDetails("amount_pkr")
    if _FUTURE.search(normalized) and (kind == _COMPOUND or not (work_slot or payment_slot)):
        # "Mark today's attendance, I will get paid Friday" can still record the explicitly dated work.
        if kind in FINANCIAL_KINDS or kind == _COMPOUND or shared_date is None:
            raise MissingDetails("payment_date" if amount is not None else "work_date")
    if kind == _COMPOUND:
        # The router uses `date` for shared timing. A scoped date takes precedence over that convention.
        shared_slot = (
            shared_date
            if common_slot and not (work_slot or payment_slot) and shared_date == normalize_text(common_slot)
            else None
        )
        work_date, payment_date = _compound_dates(normalized, work_slot, payment_slot, shared_slot, coverage)
        worked_on = _date(work_date, today, "work_date")
        paid_on = _date(payment_date, today, "payment_date")
    elif kind in {RecordKind.PAYMENT, RecordKind.ADVANCE}:
        paid_on = _date(payment_slot or shared_date, today, "payment_date")
        worked_on = _date(work_slot, today, "work_date") if work_slot else None
    else:
        worked_on = _date(work_slot or shared_date, today, "work_date")
        paid_on = None

    hours = None
    if kind in {RecordKind.WORK_DAY, RecordKind.OVERTIME, _COMPOUND}:
        slot = _grounded(task, "overtime_hours") or _grounded(task, "hours")
        found = find_hours(_EXTRA_HOURS.sub("", _PUNJABI_THREE.sub("تین", normalized)))
        if slot is not None:
            slot = _PUNJABI_THREE.sub("تین", normalize_text(slot))
            hours = parse_number(slot)
            if hours is None:
                parsed, _ = parse_hours(slot)
                hours = parse_number(parsed)
            if hours is None or hours != found:
                raise MissingDetails("overtime_hours" if kind == RecordKind.OVERTIME else "hours_worked")
        if found is not None:
            hours = found
    if kind == RecordKind.OVERTIME and hours is None:
        raise MissingDetails("overtime_hours")

    if kind == _COMPOUND:
        attendance = {"kind": RecordKind.WORK_DAY, "work_date": worked_on, "hours_worked": hours}
        entries = [attendance, {"kind": RecordKind.PAYMENT, "work_date": worked_on}]
    else:
        entries = [{"kind": kind, "work_date": worked_on}]
    record = entries[-1]
    if kind == RecordKind.WORK_DAY:
        record["hours_worked"] = hours
    if kind == RecordKind.OVERTIME:
        record["overtime_hours"] = hours
    if amount is not None:
        record["amount_pkr"] = amount
    if paid_on is not None:
        record["payment_date"] = paid_on
    if record["kind"] == RecordKind.PAYMENT:
        payment_type = task.extracted_slots.get("payment_type")
        record["payment_type"] = payment_type if isinstance(payment_type, str) and payment_type in PaymentType else None
        if cover_start is not None or cover_end is not None:
            record["covers_from"] = _date(cover_start, today, "covers_from")
            record["covers_to"] = _date(cover_end, today, "covers_to")
    method = task.extracted_slots.get("payment_method")
    if (
        record["kind"] in {RecordKind.PAYMENT, RecordKind.ADVANCE}
        and isinstance(method, str)
        and method in PaymentMethod
    ):
        record["payment_method"] = method
    if kind == RecordKind.DEDUCTION and (reason := _grounded(task, "deduction_reason")) is not None:
        record["deduction_reason"] = reason
    return entries


def _explicit_record(task: TaskEnvelope) -> dict[str, Any]:
    payload = task.extracted_slots.get("record", task.extracted_slots)
    if not isinstance(payload, dict):
        raise MissingDetails("record")
    values = {key: value for key, value in payload.items() if key in DiaryRecordInput.model_fields}
    values.setdefault("kind", RecordKind.WORK_DAY if task.primary_intent == Intent.ATTENDANCE_RECORD else "payment")
    kind = values["kind"]
    if not isinstance(kind, str) or isinstance(values.get("amount_pkr"), float):
        raise MissingDetails("record")
    if kind in FINANCIAL_KINDS and values.get("amount_pkr") is None:
        raise MissingDetails("amount_pkr")
    if kind in (RecordKind.PAYMENT, RecordKind.ADVANCE):
        if values.get("payment_date") is None and values.get("work_date") is None:
            raise MissingDetails("payment_date")
    elif values.get("work_date") is None:
        raise MissingDetails("work_date")
    return values


async def _jobs(task: TaskEnvelope, deps: AgentDeps) -> list[EmploymentProfile]:
    deps.tool_counter.charge_tool("list_employment")
    profiles = await list_employment(deps.repo, Principal(task.user_id, "verified"))
    return [profile for profile in profiles if profile.user_id == task.user_id]


def _job(
    task: TaskEnvelope, jobs: list[EmploymentProfile], employment_id: object = None, *, match_text: bool = False
) -> EmploymentProfile:
    if employment_id is not None:
        if match := next((job for job in jobs if job.employment_id == employment_id), None):
            return match
        raise MissingDetails("job")
    if _source(task) != RecordSource.MANUAL:
        raw_job = _grounded(task, "job")
        if raw_job:
            named = [
                job
                for job in jobs
                if any(
                    value and normalize_text(value) == normalize_text(raw_job)
                    for value in (job.occupation, job.employer_name)
                )
            ]
            if len(named) == 1:
                return named[0]
        if match_text:
            named = [
                job
                for job in jobs
                if any(grounded_span(value, task.untrusted_input) for value in (job.occupation, job.employer_name))
            ]
            if len(named) == 1:
                return named[0]
            if named:
                raise MissingDetails("job")
        if raw_job:
            raise MissingDetails("job")
    if len(jobs) == 1:
        return jobs[0]
    raise MissingDetails("job")


def _job_data(job: EmploymentProfile) -> dict[str, str | None]:
    return {"employment_id": job.employment_id, "occupation": job.occupation, "employer_name": job.employer_name}


def _clarify(task: TaskEnvelope, fields: list[str], jobs: list[EmploymentProfile] | None = None) -> AgentResult:
    locale = locale_of(task)
    data = {}
    if "job" in fields:
        message = pick(_ASK_JOB if jobs else _NO_JOB, locale)
        data["jobs"] = [_job_data(job) for job in (jobs or [])]
    else:
        names = ", ".join(pick(_LABELS.get(field, _LABELS["record"]), locale) for field in fields)
        message = pick(_ASK, locale).format(fields=names)
    return _result(
        task,
        ExecutionStatus.NEEDS_CLARIFICATION,
        message,
        data=data,
        missing_information=fields,
        next_action=NextAction.PROVIDE_INFO,
    )


def _result(task: TaskEnvelope, status: ExecutionStatus, message: str, **kwargs: Any) -> AgentResult:
    return AgentResult(
        agent=task.selected_agent, intent=task.primary_intent, status=status, user_message=message, **kwargs
    )


def proposal_summary(kind: StateChangeKind, details: str, locale: Locale) -> str:
    summary = pick(_CONFIRM, locale).format(details=details)
    if kind == StateChangeKind.DIARY_RECORD_CREATE:
        summary = pick(_RECORD_READBACK, locale) + summary
    return summary


def _proposal(
    task: TaskEnvelope, kind: StateChangeKind, payload: dict[str, Any], details: str, **data: Any
) -> AgentResult:
    summary = proposal_summary(kind, details, locale_of(task))
    # Transport request IDs can change during retries. Scope identity to the worker, session and canonical payload.
    stable_key = json.dumps([task.user_id, task.session_id, kind, payload], sort_keys=True, ensure_ascii=False)
    return _result(
        task,
        ExecutionStatus.NEEDS_CONFIRMATION,
        summary,
        proposed_changes=[
            ProposedStateChange(
                change_id=sha256(stable_key.encode()).hexdigest(),
                kind=kind,
                payload=payload,
                summary_for_user=summary[:400],
                requires_confirmation=True,
            )
        ],
        next_action=NextAction.CONFIRM,
        data=data,
    )


def record_readback(records: list[DiaryRecordInput], job_name: str | None, locale: Locale) -> str:
    parts = []
    if job_name:
        parts.append(f"{pick(_LABELS['job'], locale)} {job_name[:70]}")
    for record in records:
        label = _PAYMENT_LABELS.get(record.payment_type, _KIND_LABELS[record.kind])
        parts.append(pick(label, locale))
        for field in ("work_date", "payment_date", "covers_from", "covers_to"):
            if day := getattr(record, field):
                parts.append(f"{pick(_LABELS[field], locale)} {day:%d-%m-%Y}")
        if record.amount_pkr is not None:
            if record.cash_received_pkr is None:
                parts.append(pick(_RUPEES, locale).format(amount=money(record.amount_pkr)))
            else:
                for label, amount in (
                    ("gross_pkr", record.amount_pkr),
                    ("cash_received_pkr", record.cash_received_pkr),
                ):
                    parts.append(f"{pick(_LABELS[label], locale)} {pick(_RUPEES, locale).format(amount=money(amount))}")
        for field in ("hours_worked", "overtime_hours", "payment_method", "deduction_reason", "note"):
            if value := getattr(record, field):
                shown = pick(_PAYMENT_METHOD_LABELS[value], locale) if field == "payment_method" else str(value)[:80]
                parts.append(f"{pick(_LABELS[field], locale)} {shown}")
    return "، ".join(parts) if locale.direction == "rtl" else ", ".join(parts)


async def _record(task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
    jobs = None
    try:
        values = [_explicit_record(task)] if _source(task) == RecordSource.MANUAL else _natural_record(task)
        jobs = await _jobs(task, deps)
        job = _job(task, jobs, values[0].get("employment_id"), match_text=True)
        records = [DiaryRecordInput.model_validate(row | {"employment_id": job.employment_id}) for row in values]
        for record in records:
            if record.amount_pkr is not None:
                record.amount_pkr = Decimal(format(record.amount_pkr.normalize(), "f"))
        proposal = DiaryProposal(records=records, source=_source(task), intent=task.primary_intent)
    except MissingDetails as exc:
        return _clarify(task, exc.fields, jobs)
    except ValidationError as exc:
        fields = sorted({str(error["loc"][0]) for error in exc.errors() if error["loc"]})
        return _clarify(task, fields or ["record"], jobs)
    return _proposal(
        task,
        StateChangeKind.DIARY_RECORD_CREATE,
        proposal.model_dump(mode="json"),
        record_readback(records, job.employer_name or job.occupation, locale_of(task)),
        job=_job_data(job),
    )


_MERIDIEM = re.compile(r"(?<![a-z])(?:a\.?m\.?|p\.?m\.?|subah|morning|shaam|sham|raat|evening|night|صبح|شام|رات)(?!\w)")


def _local_time(raw: str, text: str) -> time:
    value = normalize_text(raw)
    period = _MERIDIEM.search(value) or _MERIDIEM.search(normalize_text(text))
    phrase = re.sub(r"\s+(?:بجے|وجے|bajay|baje|vajay|wajay)$", "", _MERIDIEM.sub("", value).strip())
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", phrase)
    if match:
        hour, minute = int(match[1]), int(match[2])
    else:
        parsed = parse_number(phrase)
        if parsed is None or parsed != int(parsed):
            raise MissingDetails("reminder")
        hour, minute = int(parsed), 0
    if period:
        if not 1 <= hour <= 12:
            raise MissingDetails("reminder")
        before_noon = period[0].replace(".", "") in {"am", "صبح", "subah", "morning"}
        hour = hour % 12 + (0 if before_noon else 12)
    elif hour <= 12 and match is None:
        raise MissingDetails("reminder")
    try:
        return time(hour, minute)
    except ValueError:
        raise MissingDetails("reminder") from None


async def _reminder(task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
    slots = task.extracted_slots
    explicit = _source(task) == RecordSource.MANUAL
    try:
        if explicit:
            values = slots.get("reminder", slots)
        else:
            if (raw_time := _grounded(task, "reminder_time")) is None:
                raise MissingDetails("reminder")
            weekday_slot = _grounded(task, "weekday")
            weekday, _ = parse_weekdays(None, weekday_slot) if weekday_slot else (None, None)
            day = parse_number(_grounded(task, "day_of_month"))
            if (weekday_slot and (not weekday or len(weekday) != 1)) or (day is not None and day != int(day)):
                raise MissingDetails("reminder")
            values = {
                "kind": slots.get("reminder_kind"),
                "local_time": _local_time(raw_time, task.untrusted_input),
                "weekday": weekday[0] if weekday else None,
                "day_of_month": int(day) if day is not None else None,
            }
        schedule = ReminderSchedule.model_validate(values)
    except (MissingDetails, ValidationError):
        return _clarify(task, ["reminder"])
    job = None
    if schedule.employment_id is not None or (not explicit and _grounded(task, "job") is not None):
        jobs = await _jobs(task, deps)
        try:
            job = _job(task, jobs, schedule.employment_id)
        except MissingDetails as exc:
            return _clarify(task, exc.fields, jobs)
        schedule.employment_id = job.employment_id
    name = job.employer_name or job.occupation if job is not None else None
    details = reminder_readback(schedule, name, locale_of(task))
    return _proposal(task, StateChangeKind.REMINDER_SET, schedule.model_dump(mode="json"), details)


def reminder_readback(schedule: ReminderSchedule, job_name: str | None, locale: Locale) -> str:
    details = f"{pick(REMINDER_COPY[schedule.kind][0], locale)} {schedule.local_time:%H:%M}"
    weekday = schedule.weekday
    if weekday is None and schedule.kind == ReminderKind.WEEKLY_SUMMARY and schedule.day_of_month is None:
        weekday = "sunday"
    if weekday is not None:
        details = f"{details}, {option_label('weekday', weekday, locale)}"
    elif schedule.day_of_month is not None:
        details = f"{details}, {schedule.day_of_month}"
    if job_name:
        details = f"{details}, {job_name}"
    return details


async def _alerts(task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
    from haqmera.automation.integrations import diary_store

    deps.tool_counter.charge_tool("list_alerts")
    store = diary_store(deps.repo)
    if store is None:
        raise Unavailable()
    alerts = [
        render_alert(alert, locale_of(task))
        for alert in await store.list_alerts(task.user_id, statuses={AlertStatus.ACTIVE})
        if alert.user_id == task.user_id and alert.status == AlertStatus.ACTIVE
    ]
    locale = locale_of(task)
    message = pick(_NO_ALERTS, locale)
    if alerts:
        message = " ".join(alert.message for alert in alerts[:3])
    return _result(
        task,
        ExecutionStatus.SUCCESS,
        message,
        data={"alerts": [alert.model_dump(mode="json", exclude={"user_id"}) for alert in alerts]},
    )


async def _report(task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
    explicit = _source(task) == RecordSource.MANUAL
    slots = task.extracted_slots.get("report", task.extracted_slots) if explicit else task.extracted_slots
    if not isinstance(slots, dict):
        slots = {}
    selected = slots.get("kind" if explicit else "report_kind")
    locale = locale_of(task)
    language = locale.language
    data: dict[str, Any] = {"action": "open_reports"}
    jobs = await _jobs(task, deps)
    try:
        job = _job(task, jobs, slots.get("employment_id") if explicit else None)
    except MissingDetails:
        job = None
        data["jobs"] = [_job_data(candidate) for candidate in jobs]
    start = slots.get("start") if explicit else _grounded(task, "start")
    end = slots.get("end") if explicit else _grounded(task, "end")
    if isinstance(selected, str) and selected in ReportKind:
        data["report_kind"] = selected
        resource = "attendance" if selected == ReportKind.ATTENDANCE else "wages"
        data["report_endpoint"] = f"/api/v1/reports/{resource}"
    if job is not None:
        data["employment_id"] = job.employment_id
    if job is not None and selected is not None and start is not None and end is not None:
        try:
            req = ReportRequest(
                kind=selected,
                employment_id=job.employment_id,
                start=_date(start, pakistan_today(), "start"),
                end=_date(end, pakistan_today(), "end"),
                language=language,
            )
            data["report_request"] = req.model_dump(mode="json") | {"script": locale.script.value}
        except (MissingDetails, ValidationError):
            pass  # Let the report screen collect the incomplete period.
    return _result(task, ExecutionStatus.SUCCESS, pick(_REPORT, locale), data=data)


def saved_copy(kind: StateChangeKind, task_locale: Locale) -> str:
    return pick(_SAVED[kind], task_locale)


async def run_diary_skill(task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
    if task.primary_intent == Intent.REMINDER_SETUP:
        return await _reminder(task, deps)
    if task.primary_intent == Intent.ALERTS_REVIEW:
        return await _alerts(task, deps)
    if task.primary_intent == Intent.REPORT_REQUEST:
        return await _report(task, deps)
    return await _record(task, deps)
