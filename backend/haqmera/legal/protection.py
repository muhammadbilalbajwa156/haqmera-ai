"""Deterministic safety triage and verified public referrals."""

from haqmera.legal.registry import LegalRegistry
from haqmera.schemas.rights import Jurisdiction, LegalTopic, ProtectionAssessment, ProtectionInput, ProtectionIssue

_REFERRAL_TOPICS = {
    ProtectionIssue.UNPAID_WAGES: LegalTopic.WAGE_PAYMENT,
    ProtectionIssue.UNFAIR_DEDUCTIONS: LegalTopic.DEDUCTIONS,
    ProtectionIssue.UNSAFE_CONDITIONS: LegalTopic.HEALTH_SAFETY,
    ProtectionIssue.HARASSMENT: LegalTopic.HARASSMENT,
    ProtectionIssue.FORCED_LABOUR: LegalTopic.FORCED_LABOUR,
    ProtectionIssue.OTHER: LegalTopic.COMPLAINT_PROCEDURE,
}
_WORKPLACE = {ProtectionIssue.UNPAID_WAGES, ProtectionIssue.UNFAIR_DEDUCTIONS, ProtectionIssue.UNSAFE_CONDITIONS}


def assess_protection(
    inp: ProtectionInput, *, registry: LegalRegistry, debt_used_to_compel_work: bool | None = None
) -> ProtectionAssessment:
    issues = set(inp.issues)
    indicators = {
        "ask_documents_withheld": inp.documents_withheld,
        "ask_movement_restricted": inp.movement_restricted,
    }
    reports_coercion = ProtectionIssue.FORCED_LABOUR in issues
    forced = reports_coercion or debt_used_to_compel_work is True or any(value is True for value in indicators.values())
    urgent = inp.immediate_danger is True or forced
    questions = ["ask_immediate_danger"] if inp.immediate_danger is None else []
    if inp.immediate_danger is not True:
        screen_for_coercion = forced or ProtectionIssue.THREATS in issues
        if screen_for_coercion:
            questions.extend(key for key, value in indicators.items() if value is None)
        if (
            debt_used_to_compel_work is None
            and not reports_coercion
            and (inp.debt_to_employer is True or (inp.debt_to_employer is None and screen_for_coercion))
        ):
            questions.append("ask_debt_coercion")

    topics = {_REFERRAL_TOPICS[issue] for issue in issues if issue in _REFERRAL_TOPICS}
    if forced:
        topics.add(LegalTopic.FORCED_LABOUR)
    referrals = [
        authority
        for authority in registry.authorities(jurisdiction=inp.jurisdiction or Jurisdiction.FEDERAL)
        if (urgent if authority.emergency else topics.intersection(authority.topics))
    ]
    referrals.sort(key=lambda authority: not authority.emergency)

    options = ["reach_safety", "seek_emergency_help"] if urgent else []
    if topics:
        options.append("discuss_support_options")
    if issues & _WORKPLACE and not urgent:
        options.append("review_work_records")
    if ProtectionIssue.HARASSMENT in issues and not urgent:
        options.append("review_harassment_options")
    if inp.jurisdiction is None:
        options.append("share_work_location")
    if not options:
        options.append("contact_trusted_person")

    tips = ["document_only_if_safe", "keep_private_copies"]
    if issues & {ProtectionIssue.UNPAID_WAGES, ProtectionIssue.UNFAIR_DEDUCTIONS}:
        tips.append("save_wage_records")
    if urgent or issues - {ProtectionIssue.UNPAID_WAGES, ProtectionIssue.UNFAIR_DEDUCTIONS}:
        tips.append("record_incident_details")
    return ProtectionAssessment(
        urgent=urgent, questions=questions, options=options, referrals=referrals, documentation_tips=tips
    )
