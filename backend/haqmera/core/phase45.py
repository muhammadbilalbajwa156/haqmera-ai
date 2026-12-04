"""Phase 4 + 5 cross-module contracts (OWNER: integrator). Implement exactly these names and signatures.

Production runtime agents stay at THREE: HaqMeraCore, PersonalAssistantAgent, RightsResolutionAgent. All Phase 4/5
intelligence is in RightsResolutionAgent; everything else is deterministic services.

Agent L (legal knowledge & rights; pure, zero model calls):
    haqmera.legal.registry.load_registry() -> LegalRegistry          (cached; curated data under haqmera/legal/data/)
    LegalRegistry.sources(*, jurisdiction=None, include_unverified=False) -> list[LegalSource]
    LegalRegistry.get_source(source_id) -> LegalSource | None
    LegalRegistry.search(query, *, jurisdictions, topics=None, on_date=None, limit=5) -> list[RetrievedProvision]
          (lexical + metadata retrieval over provisions; jurisdiction-aware: province first, then federal;
           outdated/superseded sources excluded unless on_date falls in their period)
    LegalRegistry.minimum_wage(jurisdiction, on_date) -> MinimumWage | None   (VERIFIED notifications only)
    LegalRegistry.authorities(*, jurisdiction=None, topic=None, verified_only=True) -> list[Authority]
    LegalRegistry.get_authority(authority_id) -> Authority | None
    haqmera.legal.assessment.assess_employment(user_id, employment_id, start, end, *, profile, terms, ledger,
          registry, today) -> EmploymentAssessment
    haqmera.legal.protection.assess_protection(inp: ProtectionInput, *, registry) -> ProtectionAssessment
    haqmera.legal.jurisdiction.jurisdiction_for_province(province: str | None) -> Jurisdiction | None

Agent D (documents: contracts, investigation, complaints; deterministic):
    haqmera.contracts.service.ContractService(store, objects)  .generate/.update/.get/.list/.render_pdf/.to_evidence
    haqmera.complaints.investigation.investigate(user_id, employment_id, issue, start, end, *, ledger, alerts,
          evidence, extractions, terms, profile, assessment, registry, user_account, today) -> Investigation  (pure)
    haqmera.complaints.service.ComplaintService(store, objects, registry)
          .generate(user_id, investigation, *, language, authority_id, overrides, idempotency_key) -> Complaint
          .update(user_id, complaint_id, patch, *, base_lock) -> Complaint      (new version; approval invalidated)
          .approve(user_id, complaint_id, *, version, content_sha256) -> Complaint
          .handoff(user_id, complaint_id, *, action, authority_id, official_reference, note,
                   version, content_sha256) -> Complaint
          .render_pdf(user_id, complaint_id, version=None) -> bytes
    haqmera.reports.legal_pdf.render_contract(contract, version) -> bytes
    haqmera.reports.legal_pdf.render_complaint(complaint, version, *, authority) -> bytes
    haqmera.reports.legal_pdf.render_case_report(case, events, complaint, *, language, evidence=()) -> bytes

Agent V (vault, cases, storage):
    haqmera.storage.rights_store.build_rights_store(repo) -> RightsStore   (Firestore + local; protocol below)
    haqmera.cases.service.CaseService(store, objects)
          .create_from_complaint(user_id, complaint_id) -> Case   (only from an APPROVED complaint; idempotent)
          .attach_evidence / .add_note / .set_internal_status / .record_external(…source="user") / .report_pdf
    haqmera.evidence.vault.EvidenceVault(store, objects, settings) .upload/.list/.get/.signed_url/.delete/.access_log

Agent R (assistant intelligence):
    haqmera.agents.rights_resolution.RightsResolutionAgent   (replaces UnavailableAgent for its intents)
    haqmera.automation.evidence_ai.extract_document(llm, data, content_type, category, language, ctx=None)
          -> tuple[list[ExtractedField], list[str], int]      (fields, warnings, model calls; never applied)
    haqmera.legal.answer.answer_rights_question(llm, question, *, language, jurisdiction, user_context,
          registry, ctx) -> RightsAnswer    (retrieval first; Gemini only phrases using RETRIEVED provisions;
          every verified_provision claim must cite a retrieved VERIFIED source, else it is downgraded)
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from haqmera.schemas.diary import ReminderKind
from haqmera.schemas.rights import (
    AuditEvent,
    Case,
    CaseEvent,
    Complaint,
    ComplaintStatus,
    Contract,
    EmploymentAssessment,
    EvidenceAccess,
    EvidenceExtraction,
    EvidenceItem,
    HandoffEvent,
    Investigation,
)


class RightsStore(Protocol):
    """Per-user Phase 4/5 persistence (users/{uid}/<collection>). Every method is scoped by the verified user_id.
    Writes that change workflow state are transactional compare-and-set. Implemented by Agent V."""

    # assessments & investigations (immutable snapshots)
    async def put_assessment(self, a: EmploymentAssessment) -> None: ...
    async def get_assessment(self, user_id: str, assessment_id: str) -> EmploymentAssessment | None: ...
    async def put_investigation(self, inv: Investigation) -> None: ...
    async def get_investigation(self, user_id: str, investigation_id: str) -> Investigation | None: ...

    # contracts (versioned)
    async def create_contract(self, c: Contract) -> Contract: ...
    async def update_contract(self, c: Contract, *, expected_version: int) -> Contract:
        """CAS on current_version; raises Conflict when stale."""
        ...

    async def get_contract(self, user_id: str, contract_id: str) -> Contract | None: ...
    async def list_contracts(self, user_id: str, *, limit: int = 50) -> list[Contract]: ...

    # evidence vault
    async def put_evidence_item(self, e: EvidenceItem) -> tuple[EvidenceItem, bool]:
        """Idempotent on (user_id, sha256) for active items: returns (existing, False) for a duplicate upload."""
        ...

    async def get_evidence_item(self, user_id: str, evidence_id: str) -> EvidenceItem | None: ...
    async def list_evidence_items(
        self, user_id: str, *, category: str | None = None, include_deleted: bool = False, limit: int = 100
    ) -> list[EvidenceItem]: ...
    async def update_evidence_item(self, e: EvidenceItem) -> EvidenceItem: ...
    async def add_evidence_access(self, a: EvidenceAccess) -> None: ...
    async def list_evidence_access(
        self, user_id: str, evidence_id: str, *, limit: int = 100
    ) -> list[EvidenceAccess]: ...
    async def put_extraction(self, x: EvidenceExtraction) -> None: ...
    async def get_extraction(self, user_id: str, extraction_id: str) -> EvidenceExtraction | None: ...
    async def list_extractions(self, user_id: str, *, evidence_id: str | None = None) -> list[EvidenceExtraction]: ...

    # complaints
    async def lookup_complaint_generation(
        self, user_id: str, key: str, fingerprint: str
    ) -> tuple[Complaint, bool] | None:
        """Return a committed generation. The bool indicates whether it has a request fingerprint."""
        ...

    async def create_complaint(self, c: Complaint, *, request_fingerprint: str | None = None) -> tuple[Complaint, bool]:
        """Idempotent on (user_id, idempotency_key); a different payload under the same key -> IdempotencyConflict."""
        ...

    async def update_complaint(self, c: Complaint, *, expected_lock: int) -> Complaint:
        """CAS on version_lock (incremented on write); raises Conflict when stale."""
        ...

    async def get_complaint(self, user_id: str, complaint_id: str) -> Complaint | None: ...
    async def list_complaints(self, user_id: str, *, limit: int = 50) -> list[Complaint]: ...
    async def add_handoff(self, h: HandoffEvent) -> None: ...
    async def commit_handoff(self, h: HandoffEvent, *, target: ComplaintStatus, expected_lock: int) -> Complaint:
        """Atomically persist the handoff, complaint transition, audit and case projection."""
        ...

    async def list_handoffs(self, user_id: str, complaint_id: str) -> list[HandoffEvent]: ...

    # cases
    async def create_case(self, c: Case) -> tuple[Case, bool]:
        """Idempotent on complaint_id: one case per complaint."""
        ...

    async def replay_case_follow_up(self, user_id: str, case_id: str, key: str, fingerprint: str) -> Case | None: ...
    async def update_case(
        self,
        c: Case,
        *,
        expected_updated_at: datetime,
        events: tuple[CaseEvent, ...] = (),
        attach: str | None = None,
        reminders: tuple[tuple[ReminderKind, datetime, str], ...] = (),
        follow_up: tuple[str, str] | None = None,
        approval_binding: tuple[int, str] | None = None,
    ) -> Case: ...
    async def get_case(self, user_id: str, case_id: str) -> Case | None: ...
    async def list_cases(self, user_id: str, *, active: bool | None = None, limit: int = 50) -> list[Case]: ...
    async def add_case_event(self, e: CaseEvent) -> None: ...
    async def list_case_events(self, user_id: str, case_id: str, *, limit: int = 200) -> list[CaseEvent]: ...

    # audit
    async def add_audit(self, a: AuditEvent) -> None: ...
