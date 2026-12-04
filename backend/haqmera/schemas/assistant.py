"""Phase 2 contracts: Personal Assistant — onboarding, employment profiles, preferences, memory, greetings, tour.

OWNER: integrator (shared interface). Every stored document carries `schema_version` and timestamps.
Money is Decimal PKR. Nothing here is ever filled from model guesses without a confirmation step.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import Field, field_validator, model_validator

from haqmera.schemas.common import Language, Script, StrictModel, pakistan_today, utcnow
from haqmera.schemas.domain import AccessibilityMode, TextSize

PHASE2_SCHEMA_VERSION = 2
PAKISTAN_TZ = "Asia/Karachi"


# --------------------------------------------------------------------------- employment


class Province(StrEnum):
    PUNJAB = "punjab"
    SINDH = "sindh"
    KHYBER_PAKHTUNKHWA = "khyber_pakhtunkhwa"
    BALOCHISTAN = "balochistan"
    ISLAMABAD = "islamabad_capital_territory"
    GILGIT_BALTISTAN = "gilgit_baltistan"
    AZAD_JAMMU_KASHMIR = "azad_jammu_kashmir"


class EmploymentType(StrEnum):
    DAILY_WAGE = "daily_wage"
    WEEKLY_WAGE = "weekly_wage"
    MONTHLY_SALARY = "monthly_salary"
    CONTRACT = "contract"  # through a thekedar / contractor
    PIECE_RATE = "piece_rate"
    DOMESTIC_WORK = "domestic_work"


class WagePeriod(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"


class PaySchedule(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"
    FORTNIGHTLY = "fortnightly"
    MONTHLY = "monthly"


class Weekday(StrEnum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"


class EmploymentStatus(StrEnum):
    ACTIVE = "active"
    ENDED = "ended"


class EmploymentDetails(StrictModel):
    """Fields a worker provides about one job. Everything optional except what onboarding requires."""

    occupation: str | None = Field(default=None, min_length=2, max_length=80)
    employment_type: EmploymentType | None = None
    province: Province | None = None
    district: str | None = Field(default=None, min_length=2, max_length=60)
    start_date: date | None = None
    wage_amount_pkr: Decimal | None = Field(default=None, gt=0, le=Decimal("10000000"), decimal_places=2)
    wage_period: WagePeriod | None = None
    hours_per_day: Decimal | None = Field(default=None, gt=0, le=24)
    payment_schedule: PaySchedule | None = None
    weekly_holidays: list[Weekday] | None = Field(default=None, max_length=7)
    employer_name: str | None = Field(default=None, max_length=120)  # optional; never phone/CNIC
    overtime_multiplier: Decimal | None = Field(default=None, ge=1, le=5)

    @field_validator("start_date")
    @classmethod
    def start_not_in_future(cls, value: date | None) -> date | None:
        if value is not None and value > pakistan_today():
            raise ValueError("start_date cannot be in the future")
        return value

    @field_validator("weekly_holidays")
    @classmethod
    def unique_days(cls, value: list[Weekday] | None) -> list[Weekday] | None:
        return list(dict.fromkeys(value)) if value is not None else None


class EmploymentProfile(EmploymentDetails):
    employment_id: str = Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")
    user_id: str
    is_primary: bool = True
    status: EmploymentStatus = EmploymentStatus.ACTIVE
    source: Literal["onboarding", "user_edit"] = "user_edit"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    version: int = 0
    schema_version: int = PHASE2_SCHEMA_VERSION


class EmploymentPatch(EmploymentDetails):
    is_primary: bool | None = None
    status: EmploymentStatus | None = None


# --------------------------------------------------------------------------- preferences


class GreetingFrequency(StrEnum):
    EVERY_OPEN = "every_open"
    ONCE_PER_DAY = "once_per_day"
    OFF = "off"


class AssistantVoice(StrEnum):
    FEMALE = "female"
    MALE = "male"


FEATURES = frozenset(
    {"record_wage", "wage_history", "wage_check", "rights", "complaint", "help_centres", "records", "tour"}
)


class Preferences(StrictModel):
    """Validated configuration the frontend can safely interpret. The AI never emits UI code."""

    language: Language = Language.URDU
    script: Script = Script.NATIVE
    language_confirmed: bool = False
    accessibility_mode: AccessibilityMode = AccessibilityMode.LOW_LITERACY
    text_size: TextSize = TextSize.LARGE
    voice_first: bool = True
    auto_greeting: bool = True  # consent to the spoken returning-user briefing
    greeting_frequency: GreetingFrequency = GreetingFrequency.ONCE_PER_DAY
    quiet_mode: bool = False  # show briefings as text, never speak
    listening_timeout_seconds: int = Field(default=8, ge=3, le=30)
    assistant_voice: AssistantVoice = AssistantVoice.MALE
    recommended_features: list[str] = Field(default_factory=list, max_length=8)
    updated_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE2_SCHEMA_VERSION

    @model_validator(mode="after")
    def scope_rules(self) -> Preferences:
        # Punjabi output is Shahmukhi only; English has one script.
        if self.language in {Language.PUNJABI, Language.ENGLISH} and self.script != Script.NATIVE:
            self.script = Script.NATIVE
        unknown = set(self.recommended_features) - FEATURES
        if unknown:
            raise ValueError(f"unknown features: {sorted(unknown)}")
        return self


class PreferencesPatch(StrictModel):
    language: Language | None = None
    script: Script | None = None
    accessibility_mode: AccessibilityMode | None = None
    text_size: TextSize | None = None
    voice_first: bool | None = None
    auto_greeting: bool | None = None
    greeting_frequency: GreetingFrequency | None = None
    quiet_mode: bool | None = None
    listening_timeout_seconds: int | None = Field(default=None, ge=3, le=30)
    assistant_voice: AssistantVoice | None = None


class VoiceSupport(StrEnum):
    AVAILABLE = "available"  # verified by a live test in this project
    EXPERIMENTAL = "experimental"  # provider lists it in preview / not verified for Pakistani usage
    UNAVAILABLE = "unavailable"


class VoiceCapability(StrictModel):
    language: Language
    speech_output: VoiceSupport
    speech_input: VoiceSupport
    note: str = Field(max_length=240)


class LocalisationView(StrictModel):
    """What the frontend needs to render the app in the worker's language."""

    language: Language
    script: Script
    direction: Literal["rtl", "ltr"]
    font_hint: Literal["nastaliq", "naskh", "latin"]
    voice: VoiceCapability


# --------------------------------------------------------------------------- onboarding


class OnboardingStep(StrEnum):
    LANGUAGE = "language"
    NAME = "name"
    OCCUPATION = "occupation"
    PROVINCE = "province"
    DISTRICT = "district"
    EMPLOYMENT_TYPE = "employment_type"
    START_DATE = "start_date"
    WAGE = "wage"
    HOURS = "hours"
    PAYMENT_SCHEDULE = "payment_schedule"
    WEEKLY_HOLIDAYS = "weekly_holidays"
    EMPLOYER = "employer"
    REVIEW = "review"


OPTIONAL_STEPS = frozenset({OnboardingStep.EMPLOYER, OnboardingStep.WEEKLY_HOLIDAYS})


class OnboardingStatus(StrEnum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    COMPLETED = "completed"


class OnboardingState(StrictModel):
    user_id: str
    status: OnboardingStatus = OnboardingStatus.NOT_STARTED
    current_step: OnboardingStep = OnboardingStep.LANGUAGE
    answers: dict[OnboardingStep, Any] = Field(default_factory=dict)  # unconfirmed until /onboarding/confirm
    skipped: list[OnboardingStep] = Field(default_factory=list)
    attempts: dict[OnboardingStep, int] = Field(default_factory=dict)
    model_calls: int = 0
    started_at: datetime | None = None
    updated_at: datetime = Field(default_factory=utcnow)
    completed_at: datetime | None = None
    version: int = 0
    schema_version: int = PHASE2_SCHEMA_VERSION


class InputKind(StrEnum):
    CHOICE = "choice"
    MULTI_CHOICE = "multi_choice"
    TEXT = "text"
    NUMBER = "number"
    DATE = "date"
    MONEY = "money"
    CONFIRM = "confirm"


class ChoiceOption(StrictModel):
    value: str
    label: str


class OnboardingTurn(StrictModel):
    """One question (or the final review) for the frontend to show and speak."""

    status: OnboardingStatus
    step: OnboardingStep
    question: str
    speak_text: str
    acknowledgement: str | None = None
    input_kind: InputKind
    options: list[ChoiceOption] = Field(default_factory=list)
    optional: bool = False
    answered: int
    total: int
    summary: dict[str, Any] = Field(default_factory=dict)  # current (unconfirmed) answers, display-ready
    error: str | None = None  # localized validation message for the last answer
    understood: dict[str, Any] = Field(default_factory=dict)  # what was taken from the last answer
    model_calls: int = 0
    localisation: LocalisationView


class OnboardingStartRequest(StrictModel):
    language: Language | None = None
    restart: bool = False


class OnboardingRespondRequest(StrictModel):
    """Either a structured value (button / form) or free text (typed or voice transcript)."""

    step: OnboardingStep | None = None  # defaults to current step; set to correct an earlier answer
    value: Any = None
    text: str | None = Field(default=None, max_length=500)
    skip: bool = False

    @model_validator(mode="after")
    def something(self) -> OnboardingRespondRequest:
        if self.value is None and not self.text and not self.skip:
            raise ValueError("value, text or skip is required")
        return self


class OnboardingConfirmRequest(StrictModel):
    approved: bool
    consents: dict[str, bool] = Field(default_factory=dict)  # explicit choices shown on the review screen


# --------------------------------------------------------------------------- greeting & tour


class GreetingEvent(StrEnum):
    APP_OPEN = "app_open"
    FOREGROUND = "foreground"
    MANUAL_REPLAY = "manual_replay"


class GreetingRequest(StrictModel):
    event: GreetingEvent
    local_date: date | None = None  # device date; server uses Asia/Karachi when absent
    client_platform: Literal["android", "ios", "web"] = "android"


class GreetingFact(StrictModel):
    """A number in the briefing and the records it came from (auditable)."""

    key: Literal[
        "today_total",
        "month_total",
        "month_shortfall",
        "pending_confirmations",
        "records_this_month",
        "month_outstanding",
        "active_alert",
        "next_payday",
    ]
    value: str
    source_record_ids: list[str] = Field(default_factory=list)


class AssistantAction(StrictModel):
    action: str = Field(pattern=r"^[a-z_]{3,40}$")  # frontend-known action id, never code
    label: str


class ListeningPolicy(StrictModel):
    enabled: bool
    timeout_seconds: int
    end_of_speech_silence_ms: int = 1500
    end_session_on_silence: bool = True
    max_turns: int = 1


class GreetingResponse(StrictModel):
    greeting_id: str
    speak: bool
    reason: Literal["ok", "quiet_mode", "disabled", "duplicate", "frequency", "onboarding_required"]
    text: str
    speak_segments: list[str]
    facts: list[GreetingFact]
    recommendations: list[AssistantAction]
    listen: ListeningPolicy
    requires_user_gesture: bool  # web autoplay/mic rules: show a tap-to-hear button first
    fallback_prompt: str
    localisation: LocalisationView
    model_calls: int = 0


class GreetingRecord(StrictModel):
    greeting_id: str
    user_id: str
    event: GreetingEvent
    local_date: date
    content_hash: str
    spoken: bool
    created_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE2_SCHEMA_VERSION


class TourStep(StrictModel):
    index: int
    key: str
    title: str
    text: str
    speak_text: str
    action: AssistantAction | None = None


class TourState(StrEnum):
    NOT_STARTED = "not_started"
    PLAYING = "playing"
    PAUSED = "paused"
    COMPLETED = "completed"
    SKIPPED = "skipped"


class TourView(StrictModel):
    version: str
    steps: list[TourStep]
    state: TourState
    current_index: int
    localisation: LocalisationView


class TourProgressRequest(StrictModel):
    action: Literal["play", "pause", "next", "previous", "replay", "skip", "complete"]
    index: int | None = Field(default=None, ge=0, le=20)


class TourProgress(StrictModel):
    user_id: str
    state: TourState = TourState.NOT_STARTED
    current_index: int = 0
    updated_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE2_SCHEMA_VERSION


# --------------------------------------------------------------------------- memory, consent, account


class MemoryCategory(StrEnum):
    PERSONAL_PROFILE = "personal_profile"
    EMPLOYMENT_PROFILES = "employment_profiles"
    LANGUAGE_PREFERENCES = "language_preferences"
    ACCESSIBILITY_PREFERENCES = "accessibility_preferences"
    ONBOARDING_PROGRESS = "onboarding_progress"
    CONVERSATION_SUMMARIES = "conversation_summaries"
    CONFIRMED_FACTS = "confirmed_facts"
    PENDING_ACTIONS = "pending_actions"
    RECENT_ACTIVITY = "recent_activity"


class ConfirmedFact(StrictModel):
    fact_id: str
    user_id: str
    key: str = Field(pattern=r"^[a-z_]{2,40}$")
    value: str = Field(max_length=200)
    source: Literal["onboarding", "user_edit", "confirmation"]
    confirmed_at: datetime = Field(default_factory=utcnow)
    superseded_by: str | None = None
    schema_version: int = PHASE2_SCHEMA_VERSION


class ActivityEvent(StrictModel):
    event_id: str
    user_id: str
    kind: Literal[
        "onboarding_completed",
        "profile_updated",
        "employment_saved",
        "preferences_updated",
        "greeting_shown",
        "tour_completed",
        "consent_changed",
        "data_exported",
    ]
    at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE2_SCHEMA_VERSION


class ConsentRecord(StrictModel):
    """Append-only consent audit trail (the profile holds the current state)."""

    record_id: str
    user_id: str
    consent: str = Field(pattern=r"^[a-z_]{3,40}$")
    granted: bool
    source: Literal["onboarding_review", "settings", "api"]
    policy_version: str = "2026-11-29"
    recorded_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE2_SCHEMA_VERSION


class AccountExport(StrictModel):
    exported_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE2_SCHEMA_VERSION
    user_id: str
    data: dict[str, Any]


class AccountDeletionResult(StrictModel):
    deleted_collections: list[str]
    auth_account_deleted: bool
    note: str
