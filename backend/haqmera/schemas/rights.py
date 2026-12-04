"""Phase 4 + 5 shared data contracts: legal knowledge, rights assessment, contracts, evidence extraction,
investigation, complaints, official handoff and case management.

OWNER: integrator (shared interface). Money is Decimal PKR (2 dp). Calendar dates are Pakistan dates.
Provenance is explicit on every fact that can reach a complaint: a model may PROPOSE, only the worker CONFIRMS,
only deterministic code CALCULATES, and only the curated legal registry CITES.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import Field, HttpUrl, model_validator

from haqmera.schemas.common import Language, StrictModel, utcnow
from haqmera.schemas.diary import MAX_AMOUNT, Money

PHASE45_SCHEMA_VERSION = 4
_ID = r"^[A-Za-z0-9_.:-]{3,80}$"

# =============================================================================== legal knowledge (Phase 4)


class Jurisdiction(StrEnum):
    FEDERAL = "federal"
    PUNJAB = "punjab"
    SINDH = "sindh"
    KHYBER_PAKHTUNKHWA = "khyber_pakhtunkhwa"
    BALOCHISTAN = "balochistan"
    ISLAMABAD = "islamabad"  # ICT
    GILGIT_BALTISTAN = "gilgit_baltistan"
    AZAD_KASHMIR = "azad_kashmir"


class SourceCategory(StrEnum):
    STATUTE = "statute"  # act / ordinance
    RULES = "rules"
    NOTIFICATION = "notification"  # e.g. minimum wage notification
    AUTHORITY_PAGE = "authority_page"  # official department page (procedures, contacts)
    GUIDANCE = "guidance"


class VerificationStatus(StrEnum):
    VERIFIED = "verified"  # fetched from the official URL and checked by a person/agent on last_verified
    UNVERIFIED = "unverified"  # known to exist but text/URL not confirmed — never presented as current law
    OUTDATED = "outdated"  # superseded or past effective period
    SUPERSEDED = "superseded"


class LegalTopic(StrEnum):
    MINIMUM_WAGE = "minimum_wage"
    WORKING_HOURS = "working_hours"
    OVERTIME = "overtime"
    WAGE_PAYMENT = "wage_payment"  # timing of payment
    DEDUCTIONS = "deductions"
    EMPLOYMENT_CONDITIONS = "employment_conditions"
    TERMINATION = "termination"
    HEALTH_SAFETY = "health_safety"
    LEAVE = "leave"
    HARASSMENT = "harassment"
    FORCED_LABOUR = "forced_labour"
    CHILD_LABOUR = "child_labour"
    DOMESTIC_WORK = "domestic_work"
    COMPLAINT_PROCEDURE = "complaint_procedure"


class LegalSource(StrictModel):
    source_id: str = Field(pattern=_ID)
    title: str = Field(max_length=300)
    issuing_authority: str = Field(max_length=200)
    jurisdiction: Jurisdiction
    category: SourceCategory
    official_url: HttpUrl | None = None
    publication_date: date | None = None
    effective_date: date | None = None
    effective_to: date | None = None
    version_note: str | None = Field(default=None, max_length=300)  # amendment / version information
    last_verified: date | None = None
    verification_status: VerificationStatus
    verification_note: str | None = Field(default=None, max_length=500)  # how it was verified / why not
    content_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")

    @model_validator(mode="after")
    def _verified_needs_evidence(self) -> LegalSource:
        if self.verification_status == VerificationStatus.VERIFIED and (
            self.official_url is None or self.last_verified is None
        ):
            raise ValueError("a verified source needs an official_url and a last_verified date")
        return self


class LegalProvision(StrictModel):
    provision_id: str = Field(pattern=_ID)
    source_id: str = Field(pattern=_ID)
    section_ref: str = Field(max_length=80)  # e.g. "s. 7" — exactly as in the source
    heading: str = Field(max_length=200)
    text: str = Field(max_length=4000)  # extracted/quoted text (English or Urdu as published)
    summary_en: str | None = Field(default=None, max_length=600)  # plain-language summary, not legal text
    topics: list[LegalTopic] = Field(min_length=1, max_length=6)
    text_language: Literal["en", "ur"] = "en"


class Citation(StrictModel):
    source_id: str
    provision_id: str | None = None
    title: str
    section_ref: str | None = None
    jurisdiction: Jurisdiction
    effective_date: date | None = None
    official_url: HttpUrl | None = None
    verification_status: VerificationStatus
    last_verified: date | None = None


class RetrievedProvision(StrictModel):
    provision: LegalProvision
    citation: Citation
    score: float = Field(ge=0)


class MinimumWage(StrictModel):
    jurisdiction: Jurisdiction
    monthly_pkr: Money | None = Field(default=None, gt=0, le=MAX_AMOUNT, decimal_places=2)
    daily_pkr: Money | None = Field(default=None, gt=0, le=MAX_AMOUNT, decimal_places=2)
    hourly_pkr: Money | None = Field(default=None, gt=0, le=MAX_AMOUNT, decimal_places=2)
    applies_to: str = Field(max_length=200)  # e.g. "unskilled adult workers" — as stated in the notification
    effective_from: date
    effective_to: date | None = None
    citation: Citation


class Authority(StrictModel):
    """A verified complaint destination / referral. Contact fields are None unless verified."""

    authority_id: str = Field(pattern=_ID)
    name: str = Field(max_length=200)
    name_ur: str | None = Field(default=None, max_length=200)
    jurisdiction: Jurisdiction
    topics: list[LegalTopic] = Field(min_length=1)
    kind: Literal["labour_department", "ombudsperson", "helpline", "police", "legal_aid", "court", "other"]
    portal_url: HttpUrl | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=300)
    required_documents: list[str] = Field(default_factory=list, max_length=15)
    submission_steps: list[str] = Field(default_factory=list, max_length=15)
    source_url: HttpUrl | None = None  # where the contact/procedure information was verified
    verification_status: VerificationStatus
    last_verified: date | None = None
    emergency: bool = False


# =============================================================================== rights answers & assessment


class ClaimKind(StrEnum):
    """The five categories the brief requires every rights answer to keep apart."""

    VERIFIED_PROVISION = "verified_provision"
    USER_TERM = "user_term"
    POTENTIAL_CONCERN = "potential_concern"
    MISSING_INFORMATION = "missing_information"
    GENERAL_GUIDANCE = "general_guidance"  # may need professional legal advice


class RightsClaim(StrictModel):
    kind: ClaimKind
    text: str = Field(max_length=800)  # in the worker's language
    citations: list[Citation] = Field(default_factory=list, max_length=6)

    @model_validator(mode="after")
    def _provision_needs_verified_citation(self) -> RightsClaim:
        if self.kind == ClaimKind.VERIFIED_PROVISION and not any(
            c.verification_status == VerificationStatus.VERIFIED for c in self.citations
        ):
            raise ValueError("a verified_provision claim must cite at least one verified source")
        return self


class RightsAnswer(StrictModel):
    language: Language
    claims: list[RightsClaim] = Field(min_length=1, max_length=12)
    jurisdiction: Jurisdiction | None = None
    disclaimer: str = Field(max_length=400)
    model_calls: int = Field(ge=0)


class ConcernBasis(StrEnum):
    CONTRACTUAL = "contractual"  # differs from the worker's own agreed terms
    LEGAL_REQUIREMENT = "legal_requirement"  # differs from a VERIFIED legal provision — "potential", never "proven"
    RECORD_GAP = "record_gap"


class Concern(StrictModel):
    concern_id: str = Field(pattern=_ID)
    basis: ConcernBasis
    topic: LegalTopic
    message_key: str = Field(max_length=80)
    params: dict[str, str] = Field(default_factory=dict)
    amount_pkr: Money | None = Field(default=None, decimal_places=2)
    record_ids: list[str] = Field(default_factory=list, max_length=200)
    citations: list[Citation] = Field(default_factory=list, max_length=6)


class Provenance(StrEnum):
    USER_REPORTED = "user_reported"
    SYSTEM_CALCULATED = "system_calculated"
    DOCUMENT_EXTRACTED = "document_extracted"
    LEGALLY_SOURCED = "legally_sourced"


class AssessmentFact(StrictModel):
    value: str
    provenance: Provenance
    source_revision: str = Field(pattern=r"^[a-f0-9]{64}$")


class EmploymentAssessment(StrictModel):
    assessment_id: str = Field(pattern=_ID)
    user_id: str
    employment_id: str | None
    period_start: date
    period_end: date
    jurisdiction: Jurisdiction | None
    facts: dict[str, str] = Field(default_factory=dict)  # legacy display values
    sourced_facts: dict[str, AssessmentFact] = Field(default_factory=dict)
    concerns: list[Concern] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)  # missing-information keys
    next_actions: list[str] = Field(default_factory=list)  # action keys
    citations: list[Citation] = Field(default_factory=list)
    model_calls: Literal[0] = 0
    created_at: datetime = Field(default_factory=utcnow)


# =============================================================================== worker protection


class ProtectionIssue(StrEnum):
    UNPAID_WAGES = "unpaid_wages"
    UNFAIR_DEDUCTIONS = "unfair_deductions"
    UNSAFE_CONDITIONS = "unsafe_conditions"
    HARASSMENT = "harassment"
    THREATS = "threats"
    FORCED_LABOUR = "forced_labour"  # incl. debt bondage, withheld ID documents, confinement
    OTHER = "other"


class ProtectionInput(StrictModel):
    issues: list[ProtectionIssue] = Field(min_length=1, max_length=7)
    immediate_danger: bool | None = None  # None = not answered
    documents_withheld: bool | None = None
    movement_restricted: bool | None = None
    debt_to_employer: bool | None = None
    jurisdiction: Jurisdiction | None = None
    language: Language = Language.URDU


class ProtectionAssessment(StrictModel):
    urgent: bool
    questions: list[str] = Field(default_factory=list)  # essential follow-up question keys only
    options: list[str] = Field(default_factory=list)  # option keys (explained in the worker's language)
    referrals: list[Authority] = Field(default_factory=list)  # VERIFIED authorities only
    documentation_tips: list[str] = Field(default_factory=list)
    model_calls: Literal[0] = 0


# =============================================================================== employment contracts


class ContractInput(StrictModel):
    worker_name: str = Field(min_length=1, max_length=120)
    worker_cnic_last4: str | None = Field(default=None, pattern=r"^\d{4}$")  # never the full CNIC
    worker_phone: str | None = Field(default=None, max_length=20)
    employer_name: str = Field(min_length=1, max_length=160)
    employer_address: str | None = Field(default=None, max_length=300)
    job_title: str = Field(min_length=1, max_length=120)
    occupation: str | None = Field(default=None, max_length=120)
    work_location: str = Field(min_length=1, max_length=200)
    pay_arrangement: Literal["daily", "hourly", "weekly", "monthly", "piece_rate"]
    rate_pkr: Money = Field(gt=0, le=MAX_AMOUNT, decimal_places=2)
    payment_schedule: str = Field(min_length=1, max_length=200)
    hours_per_day: Decimal | None = Field(default=None, gt=0, le=24, decimal_places=2)
    days_per_week: int | None = Field(default=None, ge=1, le=7)
    duties: list[str] = Field(default_factory=list, max_length=20)
    leave_terms: str | None = Field(default=None, max_length=600)
    start_date: date
    additional_terms: list[str] = Field(default_factory=list, max_length=20)


class ContractVersion(StrictModel):
    version: int = Field(ge=1)
    fields: ContractInput
    language: Literal["ur", "en"]
    created_at: datetime = Field(default_factory=utcnow)
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    pdf_path: str | None = None  # private object path


class Contract(StrictModel):
    contract_id: str = Field(pattern=_ID)
    user_id: str
    employment_id: str | None = None
    status: Literal["draft", "archived"] = "draft"  # never "signed"/"valid": a generated contract is a DRAFT
    current_version: int = Field(ge=1)
    versions: list[ContractVersion] = Field(min_length=1, max_length=50)
    evidence_id: str | None = None  # set when the worker adds the draft to the evidence vault
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE45_SCHEMA_VERSION


# =============================================================================== evidence vault (Phase 5)


class EvidenceCategory(StrEnum):
    SALARY_RECEIPT = "salary_receipt"
    BANK_TRANSFER = "bank_transfer"
    EMPLOYMENT_CONTRACT = "employment_contract"
    CONVERSATION = "conversation"  # WhatsApp export / screenshot
    PHOTO = "photo"
    AUDIO_STATEMENT = "audio_statement"
    DOCUMENT = "document"
    OTHER = "other"


EVIDENCE_CONTENT_TYPES = (
    "image/jpeg",
    "image/png",
    "image/webp",
    "application/pdf",
    "text/plain",  # WhatsApp chat export
    "audio/mpeg",
    "audio/mp4",
    "audio/ogg",
    "audio/wav",
)
EVIDENCE_MAX_BYTES = 20 * 1024 * 1024


class EvidenceItem(StrictModel):
    """Phase 5 evidence metadata (bytes live in private object storage). Supersets the Phase 3 `Evidence`."""

    evidence_id: str = Field(pattern=_ID)
    user_id: str
    category: EvidenceCategory
    title: str | None = Field(default=None, max_length=120)
    content_type: str
    size_bytes: int = Field(gt=0, le=EVIDENCE_MAX_BYTES)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    storage_path: str  # private; never returned to clients
    scan_status: Literal["not_scanned", "clean", "infected", "unsupported"] = "not_scanned"
    linked_record_ids: list[str] = Field(default_factory=list, max_length=50)
    case_ids: list[str] = Field(default_factory=list, max_length=20)
    extraction_ids: list[str] = Field(default_factory=list, max_length=20)
    status: Literal["active", "deleted"] = "active"
    retention_until: date | None = None
    created_at: datetime = Field(default_factory=utcnow)
    deleted_at: datetime | None = None
    schema_version: int = PHASE45_SCHEMA_VERSION


class EvidenceAccess(StrictModel):
    """Access history (who/when/what) — no content."""

    access_id: str = Field(pattern=_ID)
    user_id: str
    evidence_id: str
    action: Literal["upload", "view_metadata", "download_url", "download", "analyse", "attach", "delete"]
    at: datetime = Field(default_factory=utcnow)
    request_id: str | None = None


class ExtractedFieldName(StrEnum):
    DOCUMENT_TYPE = "document_type"
    WORKER_NAME = "worker_name"
    EMPLOYER_NAME = "employer_name"
    PAYMENT_AMOUNT = "payment_amount"
    PAYMENT_AMOUNT_KIND = "payment_amount_kind"  # worker-reviewed "gross" or "cash"
    PAYMENT_DATE = "payment_date"
    TRANSACTION_REFERENCE = "transaction_reference"
    SALARY_PERIOD_FROM = "salary_period_from"
    SALARY_PERIOD_TO = "salary_period_to"
    EMPLOYMENT_DETAIL = "employment_detail"
    STATEMENT = "statement"  # an important statement (e.g. in a chat)
    RELEVANT_DATE = "relevant_date"


class ExtractedField(StrictModel):
    name: ExtractedFieldName
    value: str | None = Field(default=None, max_length=500)  # as read; None when unreadable
    confidence: Literal["high", "medium", "low"]
    readable: bool = True
    review: Literal["proposed", "confirmed", "corrected", "rejected"] = "proposed"
    corrected_value: str | None = Field(default=None, max_length=500)
    reviewed_at: datetime | None = None


class EvidenceExtraction(StrictModel):
    extraction_id: str = Field(pattern=_ID)
    user_id: str
    evidence_id: str
    fields: list[ExtractedField] = Field(default_factory=list, max_length=40)
    warnings: list[str] = Field(default_factory=list, max_length=10)
    model: str | None = None
    model_calls: int = Field(ge=0)
    status: Literal["proposed", "reviewed", "failed"] = "proposed"
    authenticity_note: str = "A readable document does not prove that it is authentic."
    created_at: datetime = Field(default_factory=utcnow)


# =============================================================================== investigation


class Fact(StrictModel):
    key: str = Field(max_length=80)
    value: str = Field(max_length=500)
    provenance: Provenance
    confirmed: bool  # confirmed by the worker or computed from confirmed records
    record_ids: list[str] = Field(default_factory=list, max_length=200)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    citations: list[Citation] = Field(default_factory=list, max_length=6)


class IssueCategory(StrEnum):
    UNPAID_WAGES = "unpaid_wages"
    UNDERPAYMENT = "underpayment"
    UNFAIR_DEDUCTIONS = "unfair_deductions"
    OVERTIME_UNPAID = "overtime_unpaid"
    BELOW_MINIMUM_WAGE = "below_minimum_wage"
    UNSAFE_CONDITIONS = "unsafe_conditions"
    HARASSMENT = "harassment"
    WRONGFUL_TERMINATION = "wrongful_termination"
    OTHER = "other"


class AssessmentSnapshot(StrictModel):
    assessment_id: str = Field(pattern=_ID)
    created_at: datetime
    sourced_facts: dict[str, AssessmentFact] = Field(default_factory=dict)


class Investigation(StrictModel):
    investigation_id: str = Field(pattern=_ID)
    user_id: str
    employment_id: str | None
    issue: IssueCategory
    period_start: date
    period_end: date
    jurisdiction: Jurisdiction | None = None
    user_account: str | None = Field(default=None, max_length=2000)  # untrusted narrative, quoted verbatim
    confirmed: list[Fact] = Field(default_factory=list)
    unverified: list[Fact] = Field(default_factory=list)
    calculations: list[Fact] = Field(default_factory=list)  # provenance == system_calculated
    evidence_ids: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)  # keys
    legal_references: list[Citation] = Field(default_factory=list)
    assessment_concerns: list[Concern] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)  # keys
    next_steps: list[str] = Field(default_factory=list)  # keys
    outstanding_pkr: Money | None = Field(default=None, decimal_places=2)  # from the deterministic ledger only
    historical_assessment: AssessmentSnapshot | None = None
    model_calls: Literal[0] = 0
    created_at: datetime = Field(default_factory=utcnow)


# =============================================================================== complaints & handoff


class ComplaintStatus(StrEnum):
    DRAFT = "draft"
    AWAITING_REVIEW = "awaiting_review"
    APPROVED = "approved"
    PORTAL_OPENED = "portal_opened"
    HANDOFF_ATTEMPTED = "handoff_attempted"
    SUBMISSION_CONFIRMED = "submission_confirmed"
    REFERENCE_RECEIVED = "reference_received"
    UNDER_REVIEW = "under_review"
    RESOLVED = "resolved"
    CLOSED = "closed"


COMPLAINT_HANDOFF_STATUSES = {
    "portal_opened": ComplaintStatus.PORTAL_OPENED,
    "handoff_attempted": ComplaintStatus.HANDOFF_ATTEMPTED,
    "submission_confirmed_by_user": ComplaintStatus.SUBMISSION_CONFIRMED,
    "reference_recorded": ComplaintStatus.REFERENCE_RECEIVED,
}


# An edit invalidates current approval. Before submission it returns the workflow to review.
# After submission the workflow continues to track the submitted version.
COMPLAINT_TRANSITIONS: dict[ComplaintStatus, frozenset[ComplaintStatus]] = {
    ComplaintStatus.DRAFT: frozenset({ComplaintStatus.AWAITING_REVIEW, ComplaintStatus.CLOSED}),
    ComplaintStatus.AWAITING_REVIEW: frozenset(
        {ComplaintStatus.APPROVED, ComplaintStatus.DRAFT, ComplaintStatus.CLOSED}
    ),
    ComplaintStatus.APPROVED: frozenset(
        {
            ComplaintStatus.PORTAL_OPENED,
            ComplaintStatus.HANDOFF_ATTEMPTED,
            ComplaintStatus.SUBMISSION_CONFIRMED,
            ComplaintStatus.AWAITING_REVIEW,
            ComplaintStatus.CLOSED,
        }
    ),
    ComplaintStatus.PORTAL_OPENED: frozenset(
        {
            ComplaintStatus.HANDOFF_ATTEMPTED,
            ComplaintStatus.SUBMISSION_CONFIRMED,
            ComplaintStatus.AWAITING_REVIEW,
            ComplaintStatus.CLOSED,
        }
    ),
    ComplaintStatus.HANDOFF_ATTEMPTED: frozenset(
        {
            ComplaintStatus.SUBMISSION_CONFIRMED,
            ComplaintStatus.PORTAL_OPENED,
            ComplaintStatus.AWAITING_REVIEW,
            ComplaintStatus.CLOSED,
        }
    ),
    ComplaintStatus.SUBMISSION_CONFIRMED: frozenset(
        {ComplaintStatus.REFERENCE_RECEIVED, ComplaintStatus.UNDER_REVIEW, ComplaintStatus.CLOSED}
    ),
    ComplaintStatus.REFERENCE_RECEIVED: frozenset(
        {ComplaintStatus.UNDER_REVIEW, ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}
    ),
    ComplaintStatus.UNDER_REVIEW: frozenset({ComplaintStatus.RESOLVED, ComplaintStatus.CLOSED}),
    ComplaintStatus.RESOLVED: frozenset({ComplaintStatus.CLOSED}),
    ComplaintStatus.CLOSED: frozenset(),
}

SUBMITTED_COMPLAINT_STATUSES = frozenset(
    {
        ComplaintStatus.SUBMISSION_CONFIRMED,
        ComplaintStatus.REFERENCE_RECEIVED,
        ComplaintStatus.UNDER_REVIEW,
        ComplaintStatus.RESOLVED,
    }
)


class ComplaintContent(StrictModel):
    """Everything that is printed. Each fact carries its provenance; unconfirmed extracted facts are excluded."""

    language: Literal["ur", "en"]
    worker_name: str = Field(max_length=120)
    worker_contact: str | None = Field(default=None, max_length=120)
    employer_name: str = Field(max_length=160)
    employer_address: str | None = Field(default=None, max_length=300)
    employment_summary: list[Fact] = Field(default_factory=list)
    issue: IssueCategory
    description: str = Field(max_length=4000)  # worker-approved narrative
    relevant_dates: list[Fact] = Field(default_factory=list)
    calculations: list[Fact] = Field(default_factory=list)
    payment_history: list[Fact] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list, max_length=50)
    legal_references: list[Citation] = Field(default_factory=list, max_length=10)
    requested_resolution: str = Field(max_length=1000)
    authority_id: str | None = None


class ComplaintVersion(StrictModel):
    version: int = Field(ge=1)
    content: ComplaintContent
    investigation_id: str | None = None
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    created_at: datetime = Field(default_factory=utcnow)
    pdf_path: str | None = None


class ComplaintApproval(StrictModel):
    version: int
    content_sha256: str
    approved_at: datetime
    request_id: str | None = None


class Complaint(StrictModel):
    complaint_id: str = Field(pattern=_ID)
    user_id: str
    employment_id: str | None = None
    status: ComplaintStatus = ComplaintStatus.DRAFT
    current_version: int = Field(ge=1)
    versions: list[ComplaintVersion] = Field(min_length=1, max_length=50)
    approval: ComplaintApproval | None = None  # valid only while it matches current_version + hash
    approvals_history: list[ComplaintApproval] = Field(default_factory=list, max_length=50)
    authority_id: str | None = None
    official_reference: str | None = Field(default=None, max_length=80)
    submitted_version: int | None = Field(default=None, ge=1)
    case_id: str | None = None
    idempotency_key: str | None = None
    version_lock: int = 0  # optimistic concurrency counter for transitions
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE45_SCHEMA_VERSION

    @property
    def tracked_version(self) -> int | None:
        if self.submitted_version is not None:
            return self.submitted_version
        # Older records stored submission state in the top-level status.
        if self.status in SUBMITTED_COMPLAINT_STATUSES:
            return self.current_version
        return None


class HandoffEvent(StrictModel):
    handoff_id: str = Field(pattern=_ID)
    user_id: str
    complaint_id: str
    complaint_version: int
    content_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    authority_id: str
    action: Literal["portal_opened", "handoff_attempted", "submission_confirmed_by_user", "reference_recorded"]
    official_reference: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=500)
    at: datetime = Field(default_factory=utcnow)


# =============================================================================== cases


class CaseInternalStatus(StrEnum):
    OPEN = "open"
    AWAITING_USER = "awaiting_user"
    WAITING_AUTHORITY = "waiting_authority"
    RESOLVED = "resolved"
    CLOSED = "closed"


class CaseExternalStatus(StrEnum):
    """Only ever set from a user-supplied or authorised-integration fact — never inferred."""

    NOT_SUBMITTED = "not_submitted"
    SUBMISSION_CONFIRMED = "submission_confirmed"
    REFERENCE_RECEIVED = "reference_received"
    UNDER_REVIEW = "under_review"
    RESOLVED = "resolved"


class Case(StrictModel):
    case_id: str = Field(pattern=_ID)
    user_id: str
    complaint_id: str
    complaint_version: int
    category: IssueCategory
    employment_id: str | None = None
    investigation_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=150)
    internal_status: CaseInternalStatus = CaseInternalStatus.OPEN
    external_status: CaseExternalStatus = CaseExternalStatus.NOT_SUBMITTED
    external_status_source: Literal["none", "user", "integration"] = "none"
    authority_id: str | None = None
    official_reference: str | None = Field(default=None, max_length=80)
    resolution: str | None = Field(default=None, max_length=1000)
    next_follow_up: date | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    schema_version: int = PHASE45_SCHEMA_VERSION


class CaseEvent(StrictModel):
    event_id: str = Field(pattern=_ID)
    user_id: str
    case_id: str
    complaint_version: int | None = Field(default=None, ge=1)
    kind: Literal[
        "created",
        "complaint_version_changed",
        "evidence_attached",
        "note_added",
        "status_changed",
        "external_status_recorded",
        "reference_recorded",
        "follow_up_scheduled",
        "report_generated",
        "handoff",
    ]
    actor: Literal["user", "system"]
    detail_key: str = Field(max_length=80)
    params: dict[str, str] = Field(default_factory=dict)
    note: str | None = Field(default=None, max_length=1000)  # worker's own follow-up note
    at: datetime = Field(default_factory=utcnow)


class AuditEvent(StrictModel):
    """Security/audit trail for sensitive workflow actions. PII-free (ids and action names only)."""

    audit_id: str = Field(pattern=_ID)
    user_id: str
    action: str = Field(max_length=80)
    target_kind: str = Field(max_length=40)
    target_id: str = Field(max_length=80)
    at: datetime = Field(default_factory=utcnow)
    request_id: str | None = None
