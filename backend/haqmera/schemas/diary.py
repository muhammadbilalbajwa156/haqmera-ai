"""Phase 3 contracts: HaqDiary employment ledger, wage engine, monitoring, alerts, reminders, evidence, reports, sync.

OWNER: integrator (shared interface). Money is Decimal PKR (2 dp) — never float. Calendar dates are Pakistan dates
(Asia/Karachi); timestamps are UTC. Every stored document has schema_version, ownership (user_id) and timestamps.
Nothing the model proposes is stored without passing these validators and an explicit worker confirmation.

Relationship to Phase 1: a Phase 1 `WageEntry` (users/{uid}/wages) is "a day's pay received for that work date".
The ledger reads WageEntry as {attendance: worked, payment: amount} for its date. Diary records add everything a
WageEntry cannot express (attendance without pay, salary/partial/advance payments, deductions, holidays, absences,
overtime, notes). A payment is counted exactly once: either as a WageEntry or as a diary PAYMENT, never both
(`diary.payment` records may reference no work date; the engine allocates them — see ledger contract).
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field, SerializerFunctionWrapHandler, field_validator, model_serializer, model_validator

from haqmera.schemas.common import Language, StrictModel, pakistan_today, utcnow

PHASE3_SCHEMA_VERSION = 3
MAX_AMOUNT = Decimal("10000000")
Money = Decimal

_ID = r"^[A-Za-z0-9_-]{8,64}$"


# =============================================================================== employment terms (versioned)


class PayArrangement(StrEnum):
    DAILY = "daily"
    HOURLY = "hourly"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    PIECE_RATE = "piece_rate"  # recorded, but expected wage is not computable (status incomplete)


class EmploymentTerms(StrictModel):
    """One version of the agreed terms for one job. Terms are never edited in place: a change creates a new version
    with a later effective_from, so historical calculations keep using the terms that applied at the time."""

    terms_id: str = Field(pattern=_ID)
    user_id: str
    employment_id: str = Field(pattern=_ID)
    effective_from: date
    effective_to: date | None = None  # exclusive; None = still in force
    arrangement: PayArrangement
    rate_pkr: Money = Field(gt=0, le=MAX_AMOUNT, decimal_places=2)  # per day / hour / week / month
    standard_hours_per_day: Decimal | None = Field(default=None, gt=0, le=24)
    # Required for MONTHLY/WEEKLY pro-rating. Never assumed (no divide-by-30): if absent, calculation is incomplete.
    working_days_per_month: int | None = Field(default=None, ge=1, le=31)
    working_days_per_week: int | None = Field(default=None, ge=1, le=7)
    weekly_holidays: list[str] = Field(default_factory=list, max_length=7)  # Weekday values
    overtime_multiplier: Decimal | None = Field(default=None, ge=1, le=5)
    overtime_rule_source: Literal["worker_contract", "unknown"] = "unknown"  # never "law" until Phase 4 verifies it
    payday_day_of_month: int | None = Field(default=None, ge=1, le=31)  # monthly salary due day
    payday_weekday: str | None = None  # weekly pay day (Weekday value)
    grace_days: int = Field(default=3, ge=0, le=15)  # before a salary counts as overdue
    source: Literal["onboarding", "user_edit", "employment_profile"] = "user_edit"
    created_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE3_SCHEMA_VERSION

    @model_validator(mode="after")
    def window(self) -> EmploymentTerms:
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError("effective_to must be after effective_from")
        return self


class TermsCreate(StrictModel):
    employment_id: str = Field(pattern=_ID)
    effective_from: date
    arrangement: PayArrangement
    rate_pkr: Money = Field(gt=0, le=MAX_AMOUNT, decimal_places=2)
    standard_hours_per_day: Decimal | None = Field(default=None, gt=0, le=24)
    working_days_per_month: int | None = Field(default=None, ge=1, le=31)
    working_days_per_week: int | None = Field(default=None, ge=1, le=7)
    weekly_holidays: list[str] = Field(default_factory=list, max_length=7)
    overtime_multiplier: Decimal | None = Field(default=None, ge=1, le=5)
    payday_day_of_month: int | None = Field(default=None, ge=1, le=31)
    payday_weekday: str | None = None
    grace_days: int = Field(default=3, ge=0, le=15)


# =============================================================================== diary records


class RecordKind(StrEnum):
    WORK_DAY = "work_day"  # attendance: worked on work_date (hours optional)
    PAYMENT = "payment"  # money received (wage / salary / partial / bonus)
    ADVANCE = "advance"  # money received before it was earned (offsets later wages)
    DEDUCTION = "deduction"  # money withheld by the employer (with stated reason or not)
    OVERTIME = "overtime"  # extra hours on work_date beyond standard hours
    HOLIDAY = "holiday"  # agreed day off / public holiday (not owed, not absent)
    ABSENCE = "absence"  # worker did not work (not owed under daily/hourly)
    NOTE = "note"  # free note, no financial effect


FINANCIAL_KINDS = frozenset({RecordKind.PAYMENT, RecordKind.ADVANCE, RecordKind.DEDUCTION})


class PaymentMethod(StrEnum):
    CASH = "cash"
    BANK = "bank"
    JAZZCASH = "jazzcash"
    EASYPAISA = "easypaisa"
    OTHER = "other"


class PaymentType(StrEnum):
    WAGE = "wage"  # pay for specific work date(s)
    SALARY = "salary"  # periodic salary
    PARTIAL = "partial"  # worker says it is only part of what is owed
    BONUS = "bonus"


class RecordSource(StrEnum):
    MANUAL = "manual"  # form/button
    VOICE = "voice"  # spoken, read back and confirmed
    TEXT = "text"  # typed message, read back and confirmed
    OFFLINE_SYNC = "offline_sync"
    DOCUMENT = "document"  # extracted from evidence and confirmed by the worker


class RecordStatus(StrEnum):
    ACTIVE = "active"
    DELETED = "deleted"  # soft delete; history kept, excluded from calculations


class DiaryRecordInput(StrictModel):
    """What a client (form, offline queue, confirmed assistant proposal) may submit."""

    kind: RecordKind
    employment_id: str | None = Field(default=None, pattern=_ID)  # None -> worker's primary job
    work_date: date | None = None  # Pakistan date the record is about (required except PAYMENT/ADVANCE)
    hours_worked: Decimal | None = Field(default=None, gt=0, le=24, description="Total hours, including overtime.")
    overtime_hours: Decimal | None = Field(default=None, gt=0, le=24, description="Overtime is part of total hours.")
    amount_pkr: Money | None = Field(
        default=None,
        gt=0,
        le=MAX_AMOUNT,
        decimal_places=2,
        description="Actual cash for a payment, or gross if cash_received_pkr is supplied.",
    )
    payment_date: date | None = None  # when money changed hands (defaults to work_date / today)
    payment_method: PaymentMethod | None = None
    payment_type: PaymentType | None = None
    covers_from: date | None = None  # period a salary/partial payment is for (optional)
    covers_to: date | None = None
    deduction_reason: str | None = Field(default=None, max_length=200)  # None = unexplained deduction
    cash_received_pkr: Money | None = Field(
        default=None,
        ge=0,
        le=MAX_AMOUNT,
        decimal_places=2,
        exclude_if=lambda value: value is None,
        description="Actual cash when the payment amount explicitly represents gross pay.",
    )
    deduction_authorized: bool | None = Field(default=None, exclude_if=lambda value: value is None)
    linked_wage_entry_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        exclude_if=lambda value: value is None,
    )
    separate_receipt: Literal[True] | None = Field(default=None, exclude_if=lambda value: value is None)
    note: str | None = Field(default=None, max_length=500)
    evidence_ids: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("work_date", "payment_date", "covers_from", "covers_to")
    @classmethod
    def not_future(cls, value: date | None) -> date | None:
        if value is not None and value > pakistan_today():
            raise ValueError("date cannot be in the future")
        return value

    @model_validator(mode="after")
    def by_kind(self) -> DiaryRecordInput:
        k = self.kind
        if k in FINANCIAL_KINDS and self.amount_pkr is None:
            raise ValueError(f"{k} requires amount_pkr")
        if k not in FINANCIAL_KINDS and self.amount_pkr is not None:
            raise ValueError(f"{k} cannot carry an amount")
        if k in {
            RecordKind.WORK_DAY,
            RecordKind.OVERTIME,
            RecordKind.HOLIDAY,
            RecordKind.ABSENCE,
            RecordKind.DEDUCTION,
        }:
            if self.work_date is None:
                raise ValueError(f"{k} requires work_date")
        if k == RecordKind.OVERTIME and self.overtime_hours is None:
            raise ValueError("overtime requires overtime_hours")
        if (
            self.hours_worked is not None
            and self.overtime_hours is not None
            and self.overtime_hours > self.hours_worked
            and type(self) is DiaryRecordInput
        ):
            raise ValueError("overtime_hours cannot exceed total hours_worked")
        if self.cash_received_pkr is not None and (
            k != RecordKind.PAYMENT or self.amount_pkr is None or self.cash_received_pkr > self.amount_pkr
        ):
            raise ValueError("cash_received_pkr requires a payment and cannot exceed its gross amount")
        if self.deduction_authorized is not None and k != RecordKind.DEDUCTION:
            raise ValueError("deduction_authorized only applies to a deduction")
        if (self.linked_wage_entry_id or self.separate_receipt) and k != RecordKind.PAYMENT:
            raise ValueError("receipt identity only applies to a payment")
        if self.linked_wage_entry_id and self.separate_receipt:
            raise ValueError("a linked payment cannot be marked as a separate receipt")
        if k != RecordKind.PAYMENT and (self.payment_type or self.payment_method) and k != RecordKind.ADVANCE:
            raise ValueError("payment fields only apply to payments/advances")
        if (self.covers_from is None) != (self.covers_to is None) or (
            self.covers_from and self.covers_to and self.covers_from > self.covers_to
        ):
            raise ValueError("covers_from/covers_to must both be set and ordered")
        return self


class RecordRevision(StrictModel):
    version: int
    changed_at: datetime
    change: Literal["created", "updated", "deleted"]
    previous: dict[str, Any] | None = None  # the record fields before this change (auditable correction history)
    reason: str | None = Field(default=None, max_length=200)


class DiaryRecord(DiaryRecordInput):
    record_id: str = Field(pattern=_ID)  # client-generated UUID allowed (offline)
    user_id: str
    employment_id: str = Field(pattern=_ID)  # resolved (never None once stored)
    terms_id: str | None = None  # terms version in force on work_date/payment_date at write time
    source: RecordSource = RecordSource.MANUAL
    status: RecordStatus = RecordStatus.ACTIVE
    idempotency_key: str = Field(min_length=1, max_length=128)
    version: int = 1
    history: list[RecordRevision] = Field(default_factory=list, max_length=50)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE3_SCHEMA_VERSION


class DiaryRecordPatch(StrictModel):
    """Correction of an existing record. base_version must match (no silent overwrite)."""

    base_version: int = Field(ge=1)
    reason: str | None = Field(default=None, max_length=200)
    work_date: date | None = None
    hours_worked: Decimal | None = Field(default=None, gt=0, le=24)
    overtime_hours: Decimal | None = Field(default=None, gt=0, le=24)
    amount_pkr: Money | None = Field(default=None, gt=0, le=MAX_AMOUNT, decimal_places=2)
    payment_date: date | None = None
    payment_method: PaymentMethod | None = None
    payment_type: PaymentType | None = None
    deduction_reason: str | None = Field(default=None, max_length=200)
    cash_received_pkr: Money | None = Field(default=None, ge=0, le=MAX_AMOUNT, decimal_places=2)
    deduction_authorized: bool | None = None
    linked_wage_entry_id: str | None = Field(default=None, min_length=1, max_length=128)
    separate_receipt: Literal[True] | None = None
    note: str | None = Field(default=None, max_length=500)
    evidence_ids: list[str] | None = Field(default=None, max_length=10)

    @model_serializer(mode="wrap")
    def serialize_patch(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        # Preserve idempotency fingerprints for older patches and keep explicit nulls when clearing fields.
        new_fields = {"cash_received_pkr", "deduction_authorized", "linked_wage_entry_id", "separate_receipt"}
        for field in new_fields - self.model_fields_set:
            data.pop(field, None)
        return data


# =============================================================================== ledger (deterministic engine output)


class CalculationStatus(StrEnum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"  # some days/amounts could not be computed — listed in missing_inputs


class PayCalculation(StrictModel):
    arrangement: PayArrangement
    rate_pkr: Money
    regular_pkr: Money
    divisor: int | None = None
    standard_hours: Decimal | None = None
    overtime_multiplier: Decimal | None = None
    overtime_pkr: Money = Decimal(0)


class LedgerFinding(StrictModel):
    kind: Literal["possible_duplicate", "payment_coverage"]
    date: date
    record_ids: list[str]
    amount_pkr: Money | None = None


class LedgerDay(StrictModel):
    work_date: date
    worked: bool | None  # None = no attendance record for this date
    hours: Decimal | None = None
    regular_hours: Decimal | None = None
    overtime_hours: Decimal | None = None
    expected_pkr: Money | None = None  # None when terms do not allow a computation
    received_pkr: Money = Decimal(0)  # payments allocated to this date
    deducted_pkr: Money = Decimal(0)
    authorized_deduction_pkr: Money = Decimal(0)
    advance_received_pkr: Money = Decimal(0)
    advance_offset_pkr: Money = Decimal(0)
    unlinked_advance_pkr: Money = Decimal(0)
    calculation: PayCalculation | None = None
    difference_pkr: Money | None = None  # received - expected (negative = shortfall)
    terms_id: str | None = None
    record_ids: list[str] = Field(default_factory=list)


class ReceiptAllocation(StrictModel):
    """One reconciled receipt allocated to the displayed earned period."""

    record_ids: list[str]
    evidence_ids: list[str] = Field(default_factory=list)
    paid_on: date
    earned_start: date
    earned_end: date
    gross_pkr: Money | None = None
    cash_pkr: Money
    allocated_cash_pkr: Money


class LedgerResult(StrictModel):
    """Contractual reconciliation for one job and period. This is NOT a legal finding."""

    user_id: str
    employment_id: str
    period_start: date
    period_end: date
    status: CalculationStatus
    missing_inputs: list[str] = Field(default_factory=list)  # e.g. "working_days_per_month", "terms:2026-11-03"
    days: list[LedgerDay] = Field(default_factory=list)
    expected_pkr: Money | None = None  # None if any required day is not computable
    received_pkr: Money = Decimal(0)  # wages + salary + partial + bonus (advances excluded)
    advances_pkr: Money = Decimal(0)
    deductions_pkr: Money = Decimal(0)
    authorized_deductions_applied_pkr: Money = Decimal(0)
    unexplained_deductions_pkr: Money = Decimal(0)
    advances_applied_pkr: Money = Decimal(0)
    outstanding_pkr: Money | None = None  # max(expected - received - advances_applied, 0); None if incomplete
    overpaid_pkr: Money | None = None
    days_worked: int = 0
    hours_worked: Decimal = Decimal(0)
    overtime_hours: Decimal = Decimal(0)
    record_ids: list[str] = Field(default_factory=list)  # every record that contributed
    breakdown: list[str] = Field(default_factory=list)  # human-auditable formula lines (English, stable)
    findings: list[LedgerFinding] = Field(default_factory=list)
    receipt_allocations: list[ReceiptAllocation] = Field(default_factory=list, exclude_if=lambda value: not value)
    basis: Literal["contractual"] = "contractual"
    computed_at: datetime = Field(default_factory=utcnow)


# =============================================================================== monitoring & alerts


class AlertKind(StrEnum):
    UNDERPAYMENT = "underpayment"  # a day paid below the agreed wage
    CONSECUTIVE_UNDERPAYMENT = "consecutive_underpayment"  # >=3 consecutive recorded workdays underpaid
    MISSING_SALARY = "missing_salary"  # scheduled salary not recorded after payday + grace
    REPEATED_PARTIAL = "repeated_partial"  # >=2 partial payments in a period
    UNEXPLAINED_DEDUCTION = "unexplained_deduction"
    OVERTIME_DISCREPANCY = "overtime_discrepancy"  # overtime recorded, contract multiplier known, pay below it
    OUTSTANDING_CARRIED = "outstanding_carried"  # unpaid balance carried from an earlier period
    MISSING_RECORDS = "missing_records"  # expected workdays without any record (not assumed unpaid)


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    IMPORTANT = "important"


class AlertStatus(StrEnum):
    ACTIVE = "active"
    READ = "read"
    DISMISSED = "dismissed"
    RESOLVED = "resolved"  # condition no longer holds after new records


class Alert(StrictModel):
    alert_id: str = Field(pattern=_ID)
    user_id: str
    employment_id: str | None = None
    kind: AlertKind
    severity: AlertSeverity
    status: AlertStatus = AlertStatus.ACTIVE
    # Stable dedupe key, e.g. "consecutive_underpayment:job-1:2026-11-03..2026-11-05": re-running monitoring for the
    # same facts updates the same alert instead of creating a duplicate.
    dedupe_key: str = Field(max_length=200)
    period_start: date | None = None
    period_end: date | None = None
    amount_pkr: Money | None = None
    record_ids: list[str] = Field(default_factory=list, max_length=200)
    message_key: str  # localized at read time from templates (ur, ur-roman, pa, en)
    params: dict[str, str] = Field(default_factory=dict)  # template parameters (already formatted, no PII)
    classification: Literal["contractual_shortfall", "record_gap", "information"] = "contractual_shortfall"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE3_SCHEMA_VERSION


class AlertView(Alert):
    title: str
    message: str  # in the worker's language
    actions: list[dict[str, str]] = Field(default_factory=list)  # [{action, label}] frontend-known actions


class MonitoringEvent(StrictModel):
    """Audit of one deterministic monitoring run (no model calls)."""

    event_id: str = Field(pattern=_ID)
    user_id: str
    trigger: Literal["record_created", "record_updated", "record_deleted", "wage_entry", "terms_changed", "scheduled"]
    employment_ids: list[str]
    alerts_created: int = 0
    alerts_updated: int = 0
    alerts_resolved: int = 0
    duration_ms: float | None = None
    model_calls: Literal[0] = 0
    created_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE3_SCHEMA_VERSION


# =============================================================================== reminders (durable)


class ReminderKind(StrEnum):
    DAILY_RECORD = "daily_record"
    MISSING_RECORDS = "missing_records"
    SALARY_UPCOMING = "salary_upcoming"
    SALARY_OVERDUE = "salary_overdue"
    PAYMENT_FOLLOWUP = "payment_followup"
    WEEKLY_SUMMARY = "weekly_summary"
    MONTHLY_SUMMARY = "monthly_summary"
    COMPLAINT_INCOMPLETE = "complaint_incomplete"
    EVIDENCE_MISSING = "evidence_missing"
    APPROVAL_PENDING = "approval_pending"
    CASE_FOLLOW_UP = "case_follow_up"
    DOCUMENTS_REQUESTED = "documents_requested"


class Reminder(StrictModel):
    reminder_id: str = Field(pattern=_ID)
    user_id: str
    kind: ReminderKind
    enabled: bool = True
    local_time: time = time(20, 0)  # Asia/Karachi wall-clock time
    weekday: str | None = None  # for weekly reminders
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    employment_id: str | None = None
    next_run_at: datetime  # UTC; indexed for the due-reminder query
    last_run_at: datetime | None = None
    last_delivery_key: str | None = None  # idempotency: one delivery per (reminder, local occurrence)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE3_SCHEMA_VERSION


class ReminderCreate(StrictModel):
    kind: ReminderKind
    enabled: bool = True
    local_time: time = time(20, 0)
    weekday: str | None = None
    day_of_month: int | None = Field(default=None, ge=1, le=31)
    employment_id: str | None = None


class ReminderPatch(StrictModel):
    enabled: bool | None = None
    local_time: time | None = None
    weekday: str | None = None
    day_of_month: int | None = Field(default=None, ge=1, le=31)


class Notification(StrictModel):
    """In-app notification produced by a reminder or monitoring run (push delivery is a later phase)."""

    notification_id: str = Field(pattern=_ID)
    user_id: str
    source: Literal["reminder", "alert"]
    source_id: str
    delivery_key: str  # unique per occurrence (dedupe)
    message_key: str
    params: dict[str, str] = Field(default_factory=dict)
    read: bool = False
    created_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE3_SCHEMA_VERSION


# =============================================================================== evidence


class EvidenceKind(StrEnum):
    SALARY_RECEIPT = "salary_receipt"
    PAYMENT_SCREENSHOT = "payment_screenshot"
    BANK_TRANSFER = "bank_transfer"
    EMPLOYMENT_AGREEMENT = "employment_agreement"
    PHOTO = "photo"


class Evidence(StrictModel):
    evidence_id: str = Field(pattern=_ID)
    user_id: str
    kind: EvidenceKind
    content_type: Literal[
        "image/jpeg",
        "image/png",
        "image/webp",
        "application/pdf",
        "text/plain",
        "audio/mpeg",
        "audio/mp4",
        "audio/ogg",
        "audio/wav",
    ]
    size_bytes: int = Field(gt=0, le=10 * 1024 * 1024)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    storage_path: str  # private object path: evidence/{uid}/{evidence_id}; never a public URL
    linked_record_ids: list[str] = Field(default_factory=list, max_length=50)
    extraction_status: Literal["not_requested", "proposed", "confirmed", "rejected", "failed"] = "not_requested"
    created_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE3_SCHEMA_VERSION


class ExtractedPayment(StrictModel):
    """What multimodal extraction may propose. Untrusted until the worker confirms; then becomes a DiaryRecordInput."""

    amount_pkr: Money | None = Field(default=None, gt=0, le=MAX_AMOUNT, decimal_places=2)
    payment_date: date | None = None
    payer_name: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=200)
    period_from: date | None = None
    period_to: date | None = None
    confidence: Literal["high", "medium", "low"] = "low"
    warnings: list[str] = Field(default_factory=list, max_length=5)


# =============================================================================== analytics & reports


class Granularity(StrEnum):
    DAY = "day"
    WEEK = "week"
    MONTH = "month"


class SeriesPoint(StrictModel):
    period_start: date
    expected_pkr: Money | None
    received_pkr: Money
    outstanding_pkr: Money | None
    days_worked: int
    hours_worked: Decimal
    overtime_hours: Decimal
    underpaid_days: int


class WageAnalysis(StrictModel):
    user_id: str
    employment_id: str
    start: date
    end: date
    granularity: Granularity
    status: CalculationStatus
    missing_inputs: list[str] = Field(default_factory=list)
    totals: LedgerResult
    series: list[SeriesPoint]
    has_records: bool  # False -> frontend shows an empty state, never fictional data


class ReportKind(StrEnum):
    DAILY_STATEMENT = "daily_statement"
    WEEKLY_WAGES = "weekly_wages"
    MONTHLY_EARNINGS = "monthly_earnings"
    ATTENDANCE = "attendance"
    OUTSTANDING = "outstanding"
    DISCREPANCIES = "discrepancies"


class ReportRequest(StrictModel):
    kind: ReportKind
    employment_id: str | None = Field(default=None, pattern=_ID)
    start: date
    end: date
    language: Language | None = None  # defaults to the worker's preference

    @model_validator(mode="after")
    def ordered(self) -> ReportRequest:
        if self.start > self.end or (self.end - self.start).days > 366:
            raise ValueError("invalid period (max 366 days)")
        return self


class ReportMeta(StrictModel):
    report_id: str = Field(pattern=_ID)
    user_id: str
    kind: ReportKind
    employment_id: str
    start: date
    end: date
    language: Language
    pages: int
    size_bytes: int
    sha256: str
    storage_path: str  # private object path; downloaded only through the authenticated API
    record_ids: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE3_SCHEMA_VERSION


# =============================================================================== offline sync


class SyncOperation(StrictModel):
    op: Literal["create", "update", "delete"]
    record_id: str = Field(pattern=_ID)  # client-generated for create
    idempotency_key: str = Field(min_length=1, max_length=128)
    base_version: int | None = Field(default=None, ge=1)  # required for update/delete
    record: DiaryRecordInput | None = None  # create
    patch: DiaryRecordPatch | None = None  # update
    client_created_at: datetime | None = None

    @model_validator(mode="after")
    def shape(self) -> SyncOperation:
        if self.op == "create" and self.record is None:
            raise ValueError("create requires record")
        if self.op == "update" and (self.patch is None or self.base_version is None):
            raise ValueError("update requires patch and base_version")
        if self.op == "delete" and self.base_version is None:
            raise ValueError("delete requires base_version")
        return self


class SyncRequest(StrictModel):
    device_id: str = Field(min_length=4, max_length=64)
    operations: list[SyncOperation] = Field(min_length=1, max_length=100)


class SyncItemResult(StrictModel):
    record_id: str
    result: Literal["applied", "duplicate", "conflict", "rejected"]
    server_version: int | None = None
    server_record: DiaryRecord | None = None  # returned on conflict so the client can show both versions
    error_code: str | None = None


class SyncResponse(StrictModel):
    results: list[SyncItemResult]
    server_time: datetime = Field(default_factory=utcnow)
