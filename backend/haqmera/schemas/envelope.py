"""Orchestration contracts: routing decision, task envelope, specialist result, confirmations.

OWNER: parent/integrator (shared interface).
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import Field, model_validator

from haqmera.schemas.common import (
    DEFAULT_LANGUAGE,
    DEFAULT_SCRIPT,
    ErrorCode,
    ExecutionStatus,
    InputSource,
    Intent,
    Language,
    Script,
    StrictModel,
    Urgency,
    utcnow,
)


class Permission(StrEnum):
    PROFILE_READ = "profile:read"
    PROFILE_WRITE = "profile:write"
    WAGES_READ = "wages:read"
    WAGES_WRITE = "wages:write"
    CASES_READ = "cases:read"
    CASES_WRITE = "cases:write"
    EVIDENCE_READ = "evidence:read"
    EVIDENCE_WRITE = "evidence:write"
    LOCATION_READ = "location:read"
    EXTERNAL_SUBMIT = "external:submit"  # never granted in Phase 1


class ExecutionBudget(StrictModel):
    max_model_calls: int = Field(ge=0, le=20)
    max_tool_calls: int = Field(ge=0, le=50)
    cost_limit_usd: float = Field(ge=0, le=5)
    timeout_seconds: float = Field(gt=0, le=120)


class IntentCandidate(StrictModel):
    intent: Intent
    confidence: float = Field(ge=0, le=1)
    extracted: dict[str, Any] = Field(default_factory=dict)  # slots e.g. {"amount": "800", "date": "today"}


class RoutingDecision(StrictModel):
    """What the router (model or deterministic) proposes. Always validated before execution."""

    primary: IntentCandidate
    additional: list[IntentCandidate] = Field(default_factory=list, max_length=4)
    detected_language: Language | None = None
    detected_script: Script | None = None
    urgency: Urgency = Urgency.NORMAL
    missing_information: list[str] = Field(default_factory=list)
    clarification_question: str | None = Field(default=None, max_length=400)
    routed_by: str = Field(pattern="^(deterministic|model|fallback)$")


class TaskEnvelope(StrictModel):
    """The ONLY input a specialist agent receives. User text sits in `untrusted_input`, never in instructions."""

    request_id: str
    session_id: str
    user_id: str  # verified auth subject
    source: InputSource
    detected_language: Language | None = None
    detected_script: Script | None = None
    preferred_language: Language
    response_script: Script
    primary_intent: Intent
    additional_intents: list[Intent] = Field(default_factory=list)
    selected_agent: str
    objective: str = Field(max_length=500)  # bounded instruction written by the orchestrator
    untrusted_input: str = Field(default="", max_length=4000)
    extracted_slots: dict[str, Any] = Field(default_factory=dict)
    context: dict[str, Any] = Field(default_factory=dict)  # only task-relevant, permission-filtered context
    allowed_tools: list[str] = Field(default_factory=list)
    granted_permissions: list[Permission] = Field(default_factory=list)
    requires_confirmation: bool = False
    confirmed_change_id: str | None = None  # set when executing a previously confirmed change
    budget: ExecutionBudget
    expected_result_schema: str  # name of the result model, e.g. "WageAgentResult"
    prompt_version: str
    created_at: datetime = Field(default_factory=utcnow)


class ToolReceipt(StrictModel):
    tool: str
    status: str = Field(pattern="^(ok|error|denied|skipped)$")
    duration_ms: float | None = None
    detail: str | None = Field(default=None, max_length=300)  # sanitised; no PII


class StateChangeKind(StrEnum):
    PROFILE_UPDATE = "profile_update"
    WAGE_RECORD_CREATE = "wage_record_create"
    LANGUAGE_SET = "language_set"
    DIARY_RECORD_CREATE = (
        "diary_record_create"  # Phase 3: attendance/payment/advance/deduction/overtime/holiday/absence
    )
    REMINDER_SET = "reminder_set"  # Phase 3


class ProposedStateChange(StrictModel):
    """A change the agent WANTS. Runtime decides; sensitive kinds need explicit user confirmation."""

    change_id: str
    kind: StateChangeKind
    payload: dict[str, Any]
    summary_for_user: str = Field(max_length=400)
    requires_confirmation: bool = True


class NextAction(StrEnum):
    NONE = "none"
    CONFIRM = "confirm"
    PROVIDE_INFO = "provide_info"
    CONTACT_HUMAN = "contact_human"
    RETRY_LATER = "retry_later"


class AgentResult(StrictModel):
    status: ExecutionStatus
    agent: str
    intent: Intent
    data: dict[str, Any] = Field(default_factory=dict)
    user_message: str = Field(max_length=2000)
    receipts: list[ToolReceipt] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    proposed_changes: list[ProposedStateChange] = Field(default_factory=list)
    next_action: NextAction = NextAction.NONE
    error_code: ErrorCode | None = None

    @model_validator(mode="after")
    def failure_has_code(self) -> AgentResult:
        if self.status in {ExecutionStatus.FAILED, ExecutionStatus.PERMISSION_DENIED} and self.error_code is None:
            raise ValueError("failed/permission_denied results must carry an error_code")
        return self


class PendingConfirmation(StrictModel):
    confirmation_id: str
    user_id: str
    session_id: str
    request_id: str
    change: ProposedStateChange
    follow_up_intents: list[Intent] = Field(default_factory=list)  # e.g. WAGE_ANALYSIS after recording
    reply_language: Language = DEFAULT_LANGUAGE  # locale the worker was using when asked to confirm
    reply_script: Script = DEFAULT_SCRIPT
    expires_at: datetime
    resolved: bool = False
    submission_fingerprint: str | None = Field(default=None, exclude=True)


# ---- API request/response bodies for the agent endpoints ----


class AgentMessageRequest(StrictModel):
    session_id: str
    client_operation_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,128}$")
    text: str | None = Field(default=None, max_length=4000)
    source: InputSource = InputSource.TEXT
    # Explicit UI action (button tap) -> deterministic routing, zero model calls.
    action: Intent | None = None
    action_payload: dict[str, Any] = Field(default_factory=dict)
    client_language: Language | None = None
    client_script: Script | None = None

    @model_validator(mode="after")
    def text_or_action(self) -> AgentMessageRequest:
        if not self.text and self.action is None:
            raise ValueError("either text or action is required")
        return self


class AgentConfirmRequest(StrictModel):
    session_id: str
    confirmation_id: str
    approved: bool


class ExecutionSummary(StrictModel):
    """Sanitised, user-visible activity summary (Agent Observatory). No prompts, no chain-of-thought."""

    request_id: str
    trace_id: str | None
    intents: list[Intent]
    agents: list[str]
    model_calls: int
    tool_calls: int
    duration_ms: float
    status: ExecutionStatus


class AgentMessageResponse(StrictModel):
    status: ExecutionStatus
    message: str
    language: Language
    script: Script
    results: list[AgentResult] = Field(default_factory=list)
    pending_confirmation: PendingConfirmation | None = None
    ui_preferences: dict[str, Any] | None = None
    execution: ExecutionSummary
