"""Wage capture, confirmation proposals, and deterministic contract comparisons."""

import json
import re
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
from time import perf_counter
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import ValidationError

from haqmera.agents.adk import ADKSpecialist
from haqmera.core.interfaces import AgentDeps
from haqmera.core.localization import LOCALE_KEYS, Locale, date_label, locale_of, money, tr
from haqmera.prompts.registry import get_prompt
from haqmera.schemas.common import ErrorCode, ExecutionStatus, Intent, StrictModel
from haqmera.schemas.diary import DiaryRecord, RecordKind
from haqmera.schemas.domain import EmploymentInfo, WageEntryDraft
from haqmera.schemas.envelope import (
    AgentResult,
    NextAction,
    ProposedStateChange,
    StateChangeKind,
    TaskEnvelope,
    ToolReceipt,
)
from haqmera.schemas.registry import ModelTier
from haqmera.storage.diary import DiaryRepository
from haqmera.tools.number_parser import (
    find_amount,
    find_date_phrases,
    find_hours,
    find_sole_amount,
    grounded_span,
    has_amount_candidate,
    normalize_text,
    parse_amount,
    parse_date,
    parse_number,
)
from haqmera.tools.wage_calculator import round_money, summarize_wages

_PAGE_LIMIT = 100
WAGE_READ_INTENTS = frozenset({Intent.WAGE_HISTORY, Intent.WAGE_ANALYSIS, Intent.OVERTIME_ANALYSIS})
_KARACHI = ZoneInfo("Asia/Karachi")
_FUTURE = re.compile(r"\b(?:will get|will be paid|get paid tomorrow|milengi|milenge|milay ga|ملیں گے|ملیں گی|ملے گا)\b")
_FOREIGN_CURRENCY = re.compile(r"(?:[$€£]|\b(?:usd|eur|gbp|aed|dollars?|euros?|dirhams?)\b)")
_PKR = frozenset({"pkr", "rs", "rs.", "rupee", "rupees", "rupay", "روپے", "₨"})
_SLOT_UNSET = object()
# field -> (ur, ur-roman, pa, en); order matches localization.LOCALE_KEYS
_CONTRACT_FIELDS = {
    "agreed_rate_pkr": ("طے شدہ اجرت", "aap ki tay shuda ujrat", "طے شدہ مزدوری", "your agreed pay rate"),
    "pay_basis": ("اجرت کی قسم", "ujrat ki qisam", "مزدوری دی قسم", "how your pay rate is set"),
    "working_days": ("مہینے کے کام کے دن", "mahinay ke kaam ke din", "مہینے دے کم دے دن", "working days in the month"),
    "hours_worked": ("کام کے گھنٹے", "kaam ke ghantay", "کم دے گھنٹے", "hours worked"),
    "standard_hours_per_day": (
        "طے شدہ روزانہ اوقات",
        "tay shuda rozana auqat",
        "روز دے طے شدہ گھنٹے",
        "agreed daily hours",
    ),
    "overtime_multiplier": (
        "اوور ٹائم کی طے شدہ شرح",
        "overtime ki tay shuda sharah",
        "اوور ٹائم دی طے شدہ شرح",
        "the agreed overtime multiplier",
    ),
}


def wage_confirmation_summary(draft: WageEntryDraft, locale: Locale) -> str:
    hours = tr(locale, "wage_hours", hours=draft.hours_worked) if draft.hours_worked is not None else ""
    return tr(
        locale,
        "wage_confirm",
        date=date_label(locale, draft.work_date),
        amount=money(round_money(draft.amount_received_pkr)),
        hours=hours,
    )


class WageSlots(StrictModel):
    amount: str | None = None
    date: str | None = None
    hours: str | None = None


def wage_idempotency_key(task: TaskEnvelope, draft: WageEntryDraft) -> str:
    parts = [
        task.user_id,
        draft.work_date.isoformat(),
        str(round_money(draft.amount_received_pkr)),
        task.request_id,
        task.session_id,
    ]
    return sha256(json.dumps(parts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def _today() -> date:
    return datetime.now(_KARACHI).date()


def _slot(slots: dict[str, Any], *names: str, text: str, explicit: bool) -> Any:
    for name in names:
        if name in slots and slots[name] is not None:
            return slots[name] if explicit or grounded_span(slots[name], text) else _SLOT_UNSET
    return _SLOT_UNSET


def _record_values(task: TaskEnvelope, slots: dict[str, Any]) -> dict[str, Any]:
    text = task.untrusted_input
    explicit = bool(task.context.get("explicit_action"))
    payload = slots.get("draft", slots) if explicit else slots
    if not isinstance(payload, dict):
        return {}
    normalized = normalize_text(text)
    direction = "future" if _FUTURE.search(normalized) else "past"
    today = _today()
    amount = _slot(payload, "amount_received_pkr", "amount", text=text, explicit=explicit)
    if amount is _SLOT_UNSET:
        amount = find_amount(text) or parse_amount(text) or find_sole_amount(text)
    hours = _slot(payload, "hours_worked", "hours", text=text, explicit=explicit)
    if hours is _SLOT_UNSET:
        hours = find_hours(text)
    work_date = _slot(payload, "work_date", "date", text=text, explicit=explicit)
    if work_date is _SLOT_UNSET:
        dates = find_date_phrases(text)
        work_date = next(iter(dates)) if len(dates) == 1 else None if dates or direction == "future" else "today"
    currency = payload.get("currency", "PKR")
    currency_valid = isinstance(currency, str) and normalize_text(currency) in _PKR
    if _FOREIGN_CURRENCY.search(normalized):
        currency_valid = False
    parsed_hours = parse_number(hours)
    return {
        "amount_received_pkr": parse_amount(amount),
        "work_date": parse_date(work_date, today=today, direction=direction),
        "hours_worked": "invalid" if hours is not None and parsed_hours is None else parsed_hours,
        "currency": "PKR" if currency_valid else None,
        "note": payload.get("note") if explicit else None,
    }


class WageAgent(ADKSpecialist):
    async def execute(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        if task.primary_intent == Intent.DAILY_WAGE_RECORD:
            return await self._record(task, deps)
        return await self._read(task, deps)

    def _result(self, task: TaskEnvelope, **kwargs: Any) -> AgentResult:
        return AgentResult(agent=self.name, intent=task.primary_intent, **kwargs)

    def _clarification(self, task: TaskEnvelope, fields: list[str]) -> AgentResult:
        return self._result(
            task,
            status=ExecutionStatus.NEEDS_CLARIFICATION,
            user_message=tr(locale_of(task), "wage_details"),
            missing_information=fields,
            next_action=NextAction.PROVIDE_INFO,
        )

    async def _record(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        slots = task.extracted_slots
        values = _record_values(task, slots)
        if (
            values
            and values["amount_received_pkr"] is None
            and values["currency"] == "PKR"
            and has_amount_candidate(task.untrusted_input)
            and not task.context.get("explicit_action")
            and deps.llm is not None
            and task.budget.max_model_calls > 0
        ):
            prompt = get_prompt("wage_parse.v1")
            parsed = await deps.llm.generate_structured(
                tier=ModelTier.LIGHTWEIGHT,
                system_instruction=prompt.system_instruction,
                untrusted_input=prompt.pack(task.preferred_language, current_text=task.untrusted_input),
                response_model=WageSlots,
                max_output_tokens=192,
            )
            try:
                extracted = WageSlots.model_validate(parsed.value.model_dump()).model_dump(exclude_none=True)
            except (AttributeError, ValidationError):
                return self._clarification(task, ["amount_received_pkr"])
            values = _record_values(task, {**slots, **extracted})
        try:
            draft = WageEntryDraft.model_validate(values)
        except ValidationError as exc:
            fields = sorted({str(item["loc"][0]) for item in exc.errors() if item["loc"]})
            return self._clarification(task, fields)
        message = wage_confirmation_summary(draft, locale_of(task))
        return self._result(
            task,
            status=ExecutionStatus.NEEDS_CONFIRMATION,
            user_message=message,
            proposed_changes=[
                ProposedStateChange(
                    change_id=wage_idempotency_key(task, draft),
                    kind=StateChangeKind.WAGE_RECORD_CREATE,
                    payload=draft.model_dump(mode="json"),
                    summary_for_user=message,
                )
            ],
            next_action=NextAction.CONFIRM,
        )

    async def _read(self, task: TaskEnvelope, deps: AgentDeps) -> AgentResult:
        language = locale_of(task)
        payload = task.extracted_slots
        start_value = payload.get("start", payload.get("start_date"))
        end_value = payload.get("end", payload.get("end_date"))
        today = _today()
        start = parse_date(start_value, today=today, direction="past")
        end = parse_date(end_value, today=today, direction="past")
        if (
            (start_value is not None and start is None)
            or (end_value is not None and end is None)
            or (start is not None and end is not None and start > end)
        ):
            return self._clarification(task, ["date_range"])
        deps.tool_counter.charge_tool("list_wage_entries")
        start_call = perf_counter()
        entries = await deps.repo.list_wage_entries(task.user_id, start=start, end=end, limit=_PAGE_LIMIT)
        receipts = [
            ToolReceipt(tool="list_wage_entries", status="ok", duration_ms=(perf_counter() - start_call) * 1000)
        ]
        entries = [entry for entry in entries if entry.user_id == task.user_id]
        payments: list[DiaryRecord] = []
        if task.primary_intent == Intent.WAGE_HISTORY or (task.primary_intent in WAGE_READ_INTENTS and not entries):
            # Voice and diary payments live in HaqDiary; history totals both stores without double counting.
            deps.tool_counter.charge_tool("list_diary_records")
            start_call = perf_counter()
            store = DiaryRepository(getattr(deps.repo, "diary_backend", deps.repo))
            linked = {entry.entry_id for entry in entries}
            payments = [
                record
                for record in await store.list_records(
                    task.user_id, start=start, end=end, kinds={RecordKind.PAYMENT}, limit=_PAGE_LIMIT
                )
                if record.user_id == task.user_id
                and record.amount_pkr is not None
                and record.linked_wage_entry_id not in linked
            ]
            receipts.append(
                ToolReceipt(tool="list_diary_records", status="ok", duration_ms=(perf_counter() - start_call) * 1000)
            )
        if not entries and not payments:
            return self._result(
                task,
                status=ExecutionStatus.SUCCESS,
                user_message=tr(language, "wage_none"),
                data={"entries": []},
                receipts=receipts,
            )
        if not entries and task.primary_intent != Intent.WAGE_HISTORY:
            # Only HaqDiary payments: say what was received and what is needed to work out what is owed,
            # instead of comparing an empty legacy list (live E2E 2026-12-02).
            received = round_money(sum((record.amount_pkr for record in payments), Decimal(0)))
            return self._result(
                task,
                status=ExecutionStatus.PARTIAL_SUCCESS,
                user_message=tr(language, "wage_diary_received", received=money(received)),
                data={"diary_received_pkr": str(received), "diary_payment_count": len(payments)},
                missing_information=["work_days"],
                next_action=NextAction.PROVIDE_INFO,
                receipts=receipts,
            )
        warnings = ["history_limit_reached"] if len(entries) == _PAGE_LIMIT else []
        if task.primary_intent == Intent.WAGE_HISTORY:
            received = round_money(
                sum(entry.amount_received_pkr for entry in entries)
                + sum((record.amount_pkr for record in payments), Decimal(0))
            )
            if len(entries) == _PAGE_LIMIT or len(payments) == _PAGE_LIMIT:
                warnings = ["history_limit_reached"]
            return self._result(
                task,
                status=ExecutionStatus.SUCCESS,
                user_message=tr(language, "wage_history", count=len(entries) + len(payments), received=money(received)),
                data={
                    "entries": [
                        entry.model_dump(mode="json", exclude={"user_id", "idempotency_key"}) for entry in entries
                    ],
                    "diary_payments": [
                        record.model_dump(
                            mode="json",
                            include={"record_id", "employment_id", "work_date", "payment_date", "amount_pkr"},
                        )
                        for record in payments
                    ],
                },
                warnings=warnings,
                receipts=receipts,
            )

        raw_days = _slot(
            payload, "working_days", text=task.untrusted_input, explicit=bool(task.context.get("explicit_action"))
        )
        days = parse_number(raw_days)
        working_days = int(days) if days is not None and days == int(days) and 1 <= days <= 31 else None
        employment = EmploymentInfo.model_validate(task.context.get("employment", {}))
        deps.tool_counter.charge_tool("wage_calculator")
        start_call = perf_counter()
        summary = summarize_wages(task.user_id, entries, employment, working_days=working_days, start=start, end=end)
        receipts.append(
            ToolReceipt(tool="wage_calculator", status="ok", duration_ms=(perf_counter() - start_call) * 1000)
        )
        fields = summary.missing_information.copy()
        hours = [item.overtime_hours for item in summary.comparisons if item.overtime_hours is not None]
        if task.primary_intent == Intent.OVERTIME_ANALYSIS:
            if employment.standard_hours_per_day is None:
                fields.append("standard_hours_per_day")
            if not all(entry.hours_worked is not None for entry in entries):
                fields.append("hours_worked")
        fields = sorted(set(fields))
        if "piece_rate_unsupported" in fields:
            summary_message = tr(language, "wage_piece")
            status = ExecutionStatus.FEATURE_NOT_IMPLEMENTED
        elif fields or summary.total_expected_pkr is None:
            index = LOCALE_KEYS.index(language.key)
            names = ", ".join(_CONTRACT_FIELDS[field][index] for field in fields)
            summary_message = tr(language, "wage_missing_contract", fields=names)
            status = ExecutionStatus.PARTIAL_SUCCESS
        else:
            summary_message = tr(
                language,
                "wage_totals",
                received=money(summary.total_received_pkr),
                expected=money(summary.total_expected_pkr),
            )
            difference = summary.total_difference_pkr
            verdict = (
                tr(language, "wage_short", short=money(-difference))
                if difference is not None and difference < 0
                else tr(language, "wage_full")
            )
            summary_message = f"{summary_message} {verdict}"
            status = ExecutionStatus.SUCCESS
        if task.primary_intent == Intent.OVERTIME_ANALYSIS and hours:
            summary_message = f"{tr(language, 'overtime_hours', hours=sum(hours))} {summary_message}"
        return self._result(
            task,
            status=status,
            user_message=summary_message,
            data={"summary": summary.model_dump(mode="json", exclude={"user_id"})},
            missing_information=fields,
            next_action=NextAction.PROVIDE_INFO if status == ExecutionStatus.PARTIAL_SUCCESS else NextAction.NONE,
            error_code=ErrorCode.FEATURE_NOT_IMPLEMENTED if status == ExecutionStatus.FEATURE_NOT_IMPLEMENTED else None,
            warnings=warnings,
            receipts=receipts,
        )
