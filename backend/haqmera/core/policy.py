"""Deterministic and bounded planning, tool permissions and mutation policy."""

from haqmera.schemas.common import Intent, Urgency
from haqmera.schemas.envelope import IntentCandidate, Permission, RoutingDecision, StateChangeKind

MAX_STEPS = 4
WAGE_READS = frozenset({Intent.WAGE_HISTORY, Intent.WAGE_ANALYSIS, Intent.OVERTIME_ANALYSIS})
MUTATIONS = {
    Intent.LANGUAGE_SELECTION: StateChangeKind.LANGUAGE_SET,
    Intent.ONBOARDING: StateChangeKind.PROFILE_UPDATE,
    Intent.PROFILE_UPDATE: StateChangeKind.PROFILE_UPDATE,
    Intent.DAILY_WAGE_RECORD: StateChangeKind.WAGE_RECORD_CREATE,
    Intent.ATTENDANCE_RECORD: StateChangeKind.DIARY_RECORD_CREATE,
    Intent.REMINDER_SETUP: StateChangeKind.REMINDER_SET,
}
CHANGE_INTENTS = {
    StateChangeKind.LANGUAGE_SET: Intent.LANGUAGE_SELECTION,
    StateChangeKind.PROFILE_UPDATE: Intent.PROFILE_UPDATE,
    StateChangeKind.WAGE_RECORD_CREATE: Intent.DAILY_WAGE_RECORD,
    StateChangeKind.DIARY_RECORD_CREATE: Intent.ATTENDANCE_RECORD,
    StateChangeKind.REMINDER_SET: Intent.REMINDER_SETUP,
}
CHANGE_TOOLS = {
    StateChangeKind.LANGUAGE_SET: "set_language",
    StateChangeKind.PROFILE_UPDATE: "patch_profile",
    StateChangeKind.WAGE_RECORD_CREATE: "create_wage_entry",
    StateChangeKind.DIARY_RECORD_CREATE: "create_diary_record",
    StateChangeKind.REMINDER_SET: "put_reminder",
}
WORKER_PERMISSIONS = frozenset(
    {
        Permission.PROFILE_READ,
        Permission.PROFILE_WRITE,
        Permission.WAGES_READ,
        Permission.WAGES_WRITE,
        Permission.CASES_READ,
        Permission.EVIDENCE_READ,
    }
)
INTENT_PERMISSIONS = {
    **dict.fromkeys(WAGE_READS, Permission.WAGES_READ),
    Intent.DAILY_WAGE_RECORD: Permission.WAGES_WRITE,
    Intent.ATTENDANCE_RECORD: Permission.WAGES_WRITE,
    Intent.REMINDER_SETUP: Permission.WAGES_WRITE,
    Intent.ALERTS_REVIEW: Permission.WAGES_READ,
    Intent.REPORT_REQUEST: Permission.WAGES_READ,
    Intent.COMPLAINT_TRACKING: Permission.CASES_READ,
    Intent.EVIDENCE_ANALYSIS: Permission.EVIDENCE_READ,
    Intent.EMPLOYMENT_CONTRACT: Permission.PROFILE_READ,
    Intent.LABOUR_RIGHTS: Permission.PROFILE_READ,
    Intent.SUPPORT_CENTRE_SEARCH: Permission.PROFILE_READ,
    Intent.NAVIGATION: Permission.PROFILE_READ,
    Intent.LANGUAGE_SELECTION: Permission.PROFILE_WRITE,
    Intent.ONBOARDING: Permission.PROFILE_WRITE,
    Intent.PROFILE_UPDATE: Permission.PROFILE_WRITE,
}


def plan(decision: RoutingDecision) -> list[IntentCandidate]:
    if decision.urgency == Urgency.EMERGENCY or decision.primary.intent == Intent.WORKER_SAFETY:
        return [IntentCandidate(intent=Intent.WORKER_SAFETY, confidence=1)]
    candidates = [decision.primary, *decision.additional]
    if any(candidate.intent == Intent.WORKER_SAFETY for candidate in candidates):
        return [IntentCandidate(intent=Intent.WORKER_SAFETY, confidence=1)]
    if decision.primary.intent in {Intent.CLARIFICATION_REQUIRED, Intent.UNSUPPORTED_REQUEST}:
        return [decision.primary]
    distinct: dict[Intent, IntentCandidate] = {}
    for candidate in candidates:
        if candidate.confidence >= 0.45:
            distinct.setdefault(candidate.intent, candidate)
    if Intent.DAILY_WAGE_RECORD in distinct and WAGE_READS.intersection(distinct):
        return [distinct.pop(Intent.DAILY_WAGE_RECORD), *distinct.values()][:MAX_STEPS]
    return list(distinct.values())[:MAX_STEPS]
