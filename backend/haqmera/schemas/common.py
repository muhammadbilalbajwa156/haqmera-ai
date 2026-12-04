"""Shared enums and the stable API response envelope.

OWNER: parent/integrator. Changing anything here is a shared-interface change:
coordinate before editing (see AGENTS.md).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from typing import Any, TypeVar

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"


def utcnow() -> datetime:
    return datetime.now(UTC)


def pakistan_today() -> date:
    """The worker's calendar date. Servers run in UTC, which is 5 hours behind Pakistan: using the server date
    rejected every 'today' wage between midnight and 5am PKT as a future date (found 2026-11-30 00:11 PKT)."""
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("Asia/Karachi")).date()


class StrictModel(BaseModel):
    """Base for all contracts: unknown fields are rejected, values are validated on assignment."""

    model_config = ConfigDict(extra="forbid", validate_assignment=True, str_strip_whitespace=True)


class Language(StrEnum):
    """Product languages (scope decision 2026-11-29: Urdu, Punjabi, English only).

    Script is tracked separately (see `Script`): Roman Urdu / Roman Punjabi are Urdu / Punjabi typed in Latin script.
    """

    URDU = "ur"
    PUNJABI = "pa"  # Pakistani Punjabi; native script is Shahmukhi
    ENGLISH = "en"


class Script(StrEnum):
    NATIVE = "native"  # Urdu script / Shahmukhi (RTL) for ur/pa; Latin for en
    ROMAN = "roman"  # Roman Urdu / Roman Punjabi (LTR)


DEFAULT_LANGUAGE = Language.URDU
DEFAULT_SCRIPT = Script.NATIVE
RTL_LANGUAGES = frozenset({Language.URDU, Language.PUNJABI})


def text_direction(language: Language, script: Script) -> str:
    """Deterministic UI direction: RTL only for Urdu/Punjabi in native script."""
    return "rtl" if language in RTL_LANGUAGES and script == Script.NATIVE else "ltr"


class InputSource(StrEnum):
    TEXT = "text"
    VOICE_TRANSCRIPT = "voice_transcript"
    IMAGE = "image"
    SYSTEM_EVENT = "system_event"


class Intent(StrEnum):
    LANGUAGE_SELECTION = "LANGUAGE_SELECTION"
    ONBOARDING = "ONBOARDING"
    PROFILE_UPDATE = "PROFILE_UPDATE"
    APP_TOUR = "APP_TOUR"
    DAILY_WAGE_RECORD = "DAILY_WAGE_RECORD"
    ATTENDANCE_RECORD = "ATTENDANCE_RECORD"
    WAGE_HISTORY = "WAGE_HISTORY"
    WAGE_ANALYSIS = "WAGE_ANALYSIS"
    OVERTIME_ANALYSIS = "OVERTIME_ANALYSIS"
    EMPLOYMENT_CONTRACT = "EMPLOYMENT_CONTRACT"
    LABOUR_RIGHTS = "LABOUR_RIGHTS"
    EVIDENCE_UPLOAD = "EVIDENCE_UPLOAD"
    EVIDENCE_ANALYSIS = "EVIDENCE_ANALYSIS"
    COMPLAINT_PREPARATION = "COMPLAINT_PREPARATION"
    COMPLAINT_TRACKING = "COMPLAINT_TRACKING"
    SUPPORT_CENTRE_SEARCH = "SUPPORT_CENTRE_SEARCH"
    NAVIGATION = "NAVIGATION"
    WORKER_SAFETY = "WORKER_SAFETY"
    GENERAL_HELP = "GENERAL_HELP"
    CLARIFICATION_REQUIRED = "CLARIFICATION_REQUIRED"
    UNSUPPORTED_REQUEST = "UNSUPPORTED_REQUEST"
    # Phase 3 (append-only)
    ALERTS_REVIEW = "ALERTS_REVIEW"  # "what alerts do I have?", "is anything wrong with my pay?"
    REMINDER_SETUP = "REMINDER_SETUP"  # "remind me every night to record my dihari"
    REPORT_REQUEST = "REPORT_REQUEST"  # "make my monthly wage report"


class Urgency(StrEnum):
    NORMAL = "normal"
    ELEVATED = "elevated"
    EMERGENCY = "emergency"  # immediate danger -> SafetyAgent + human assistance


class ExecutionStatus(StrEnum):
    SUCCESS = "success"
    PARTIAL_SUCCESS = "partial_success"
    NEEDS_CLARIFICATION = "needs_clarification"
    NEEDS_CONFIRMATION = "needs_confirmation"
    PERMISSION_DENIED = "permission_denied"
    UNSUPPORTED = "unsupported"
    FEATURE_NOT_IMPLEMENTED = "feature_not_implemented"
    FAILED = "failed"


class ErrorCode(StrEnum):
    """Stable machine-readable error codes for the frontend. Append only; never rename."""

    VALIDATION_ERROR = "VALIDATION_ERROR"
    UNAUTHENTICATED = "UNAUTHENTICATED"
    FORBIDDEN = "FORBIDDEN"
    NOT_FOUND = "NOT_FOUND"
    CONFLICT = "CONFLICT"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    RATE_LIMITED = "RATE_LIMITED"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    TIMEOUT = "TIMEOUT"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    MODEL_QUOTA_EXHAUSTED = "MODEL_QUOTA_EXHAUSTED"
    MODEL_AUTH_FAILED = "MODEL_AUTH_FAILED"
    BILLING_UNAVAILABLE = "BILLING_UNAVAILABLE"
    INVALID_MODEL_OUTPUT = "INVALID_MODEL_OUTPUT"
    CONFIRMATION_EXPIRED = "CONFIRMATION_EXPIRED"
    FEATURE_NOT_IMPLEMENTED = "FEATURE_NOT_IMPLEMENTED"
    STORAGE_UNAVAILABLE = "STORAGE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    CONSENT_REQUIRED = "CONSENT_REQUIRED"  # the worker has not granted the data-category consent this write needs


class ApiError(StrictModel):
    code: ErrorCode
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    retryable: bool = False


T = TypeVar("T")


class ApiResponse[T](BaseModel):
    """Every /api/v1 JSON response uses this envelope (success or error)."""

    model_config = ConfigDict(extra="forbid")

    ok: bool
    data: T | None = None
    error: ApiError | None = None
    request_id: str
    schema_version: str = SCHEMA_VERSION
