"""Verified registry data used in investigations and handoff."""

from datetime import date
from typing import Protocol

from haqmera.schemas.rights import (
    Authority,
    Citation,
    IssueCategory,
    Jurisdiction,
    LegalSource,
    LegalTopic,
    RetrievedProvision,
    VerificationStatus,
)

ISSUE_TOPICS = {
    IssueCategory.UNPAID_WAGES: LegalTopic.WAGE_PAYMENT,
    IssueCategory.UNDERPAYMENT: LegalTopic.WAGE_PAYMENT,
    IssueCategory.UNFAIR_DEDUCTIONS: LegalTopic.DEDUCTIONS,
    IssueCategory.OVERTIME_UNPAID: LegalTopic.OVERTIME,
    IssueCategory.BELOW_MINIMUM_WAGE: LegalTopic.MINIMUM_WAGE,
    IssueCategory.UNSAFE_CONDITIONS: LegalTopic.HEALTH_SAFETY,
    IssueCategory.HARASSMENT: LegalTopic.HARASSMENT,
    IssueCategory.WRONGFUL_TERMINATION: LegalTopic.TERMINATION,
    IssueCategory.OTHER: LegalTopic.COMPLAINT_PROCEDURE,
}


class Registry(Protocol):
    def get_source(self, source_id: str) -> LegalSource | None: ...

    def search(self, query, *, jurisdictions, topics=None, on_date=None, limit=5) -> list[RetrievedProvision]: ...

    def authorities(self, *, jurisdiction=None, topic=None, verified_only=True) -> list[Authority]: ...

    def get_authority(self, authority_id: str) -> Authority | None: ...


def verified_authority(registry: Registry | None, authority_id: str | None) -> Authority | None:
    if registry is None or authority_id is None:
        return None
    entry = registry.get_authority(authority_id)
    if (
        entry is None
        or entry.authority_id != authority_id
        or entry.verification_status != VerificationStatus.VERIFIED
        or entry.source_url is None
        or entry.last_verified is None
        or entry.emergency
    ):
        return None
    return entry


def relevant_citations(
    registry: Registry | None,
    citations: list[Citation],
    start: date,
    end: date,
    jurisdiction: Jurisdiction | None,
) -> list[Citation]:
    if registry is None or jurisdiction is None:
        return []
    entries = {}
    for citation in citations:
        source = registry.get_source(citation.source_id)
        if (
            source is None
            or source.source_id != citation.source_id
            or source.verification_status != VerificationStatus.VERIFIED
            or citation.verification_status != VerificationStatus.VERIFIED
            or source.jurisdiction not in {jurisdiction, Jurisdiction.FEDERAL}
            or citation.jurisdiction != source.jurisdiction
            or (source.effective_date is not None and source.effective_date > end)
            or (source.effective_to is not None and source.effective_to < start)
        ):
            continue
        entries.setdefault(
            (source.source_id, citation.provision_id or ""),
            citation.model_copy(
                update={
                    "title": source.title,
                    "official_url": source.official_url,
                    "effective_date": source.effective_date,
                    "last_verified": source.last_verified,
                }
            ),
        )
    return list(entries.values())


def jurisdiction_for_province(province: str | None) -> Jurisdiction | None:
    # Use the shared mapping when integrated. These aliases are the existing EmploymentProfile enum values.
    from importlib import import_module

    try:
        module = import_module("haqmera.legal.jurisdiction")
    except ModuleNotFoundError as exc:
        if exc.name not in {"haqmera.legal", "haqmera.legal.jurisdiction"}:
            raise
    else:
        return module.jurisdiction_for_province(province)
    key = (province or "").strip().lower()
    key = {"islamabad_capital_territory": "islamabad", "azad_jammu_kashmir": "azad_kashmir"}.get(key, key)
    return next((item for item in Jurisdiction if item.value == key), None)
