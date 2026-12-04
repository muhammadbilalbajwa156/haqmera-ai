"""Worker domain models: profile, UI preferences, employment, wages.

OWNER: parent/integrator (shared interface). Money is Decimal PKR, never float.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum

from pydantic import Field, field_validator

from haqmera.schemas.common import (
    DEFAULT_LANGUAGE,
    DEFAULT_SCRIPT,
    Language,
    Script,
    StrictModel,
    pakistan_today,
    utcnow,
)

MAX_DAILY_WAGE_PKR = Decimal("100000")  # sanity bound; larger values require review, not silent acceptance


class TextSize(StrEnum):
    NORMAL = "normal"
    LARGE = "large"
    EXTRA_LARGE = "extra_large"


class AccessibilityMode(StrEnum):
    STANDARD = "standard"
    LOW_LITERACY = "low_literacy"  # icon-first, voice prompts, minimal text
    SCREEN_READER = "screen_reader"


class UIPreferences(StrictModel):
    """Declarative UI hints. The frontend renders these; the AI never emits executable UI code."""

    language: Language = DEFAULT_LANGUAGE
    script: Script = DEFAULT_SCRIPT  # roman = reply/UI in Roman Urdu/Punjabi
    direction: str = Field(default="rtl", pattern="^(rtl|ltr)$")
    text_size: TextSize = TextSize.LARGE
    accessibility_mode: AccessibilityMode = AccessibilityMode.LOW_LITERACY
    voice_first: bool = True
    hidden_features: list[str] = Field(default_factory=list, max_length=32)


class PayBasis(StrEnum):
    DAILY = "daily"
    HOURLY = "hourly"
    MONTHLY = "monthly"
    PIECE_RATE = "piece_rate"


class EmploymentInfo(StrictModel):
    """Only what the worker told us. Unknown stays None; never fabricate."""

    occupation: str | None = Field(default=None, max_length=80)
    employer_name: str | None = Field(default=None, max_length=120)
    province: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=60)
    pay_basis: PayBasis | None = None
    agreed_rate_pkr: Decimal | None = Field(default=None, gt=0, le=Decimal("10000000"), decimal_places=2)
    standard_hours_per_day: Decimal | None = Field(default=None, gt=0, le=24)
    overtime_multiplier: Decimal | None = Field(default=None, ge=1, le=5)  # from the worker's contract, not assumed law
    start_date: date | None = None


class WorkerProfile(StrictModel):
    user_id: str  # always the verified auth subject, never model/user supplied
    display_name: str | None = Field(default=None, max_length=80)
    preferred_language: Language = DEFAULT_LANGUAGE
    preferred_script: Script = DEFAULT_SCRIPT
    language_confirmed: bool = False
    ui: UIPreferences = Field(default_factory=UIPreferences)
    employment: EmploymentInfo = Field(default_factory=EmploymentInfo)
    onboarding_completed: bool = False
    consents: dict[str, bool] = Field(default_factory=dict)  # e.g. {"store_wage_records": true}
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    version: int = 0  # optimistic concurrency


class ProfilePatch(StrictModel):
    """Fields a worker may change. user_id/consents/version are deliberately absent."""

    display_name: str | None = Field(default=None, max_length=80)
    preferred_language: Language | None = None
    preferred_script: Script | None = None
    ui: UIPreferences | None = None
    employment: EmploymentInfo | None = None
    onboarding_completed: bool | None = None


class WageEntryDraft(StrictModel):
    """A parsed but UNCONFIRMED wage entry. Produced by the model/parser; never persisted directly."""

    work_date: date
    amount_received_pkr: Decimal = Field(gt=0, le=MAX_DAILY_WAGE_PKR, decimal_places=2)
    currency: str = Field(default="PKR", pattern="^PKR$")
    hours_worked: Decimal | None = Field(default=None, gt=0, le=24)
    note: str | None = Field(default=None, max_length=280)

    @field_validator("work_date")
    @classmethod
    def not_in_future(cls, v: date) -> date:
        if v > pakistan_today():
            raise ValueError("work_date cannot be in the future")
        return v


class WageEntry(WageEntryDraft):
    employment_id: str | None = None  # None on legacy documents awaiting job review
    entry_id: str
    user_id: str
    source_request_id: str
    idempotency_key: str
    confirmed_at: datetime = Field(default_factory=utcnow)
    created_at: datetime = Field(default_factory=utcnow)


class WageComparison(StrictModel):
    """Deterministic result. expected_* is None when the contract rate is unknown."""

    work_date: date
    amount_received_pkr: Decimal
    expected_amount_pkr: Decimal | None
    difference_pkr: Decimal | None  # received - expected; negative = underpaid
    regular_hours: Decimal | None = None
    overtime_hours: Decimal | None = None
    basis: str  # human-readable formula used, e.g. "daily rate 1200.00"
    underpaid: bool | None


class WageSummary(StrictModel):
    user_id: str
    period_start: date | None
    period_end: date | None
    entry_count: int
    total_received_pkr: Decimal
    total_expected_pkr: Decimal | None
    total_difference_pkr: Decimal | None
    underpaid_days: int
    comparisons: list[WageComparison] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
