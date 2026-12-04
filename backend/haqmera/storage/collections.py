"""The complete, closed set of per-user collections (users/{uid}/<name>). Anything else is rejected.

Phase 1: profile, wages, confirmations, sessions, executions, confirm_replays.
Phase 2: employment, preferences, onboarding, greetings, tour, consent_records, facts, activity.
Conversation summaries live in each session document (consent-gated, text-free rollover summary).
"""

PHASE1_COLLECTIONS = ("profile", "wages", "confirmations", "sessions", "executions", "confirm_replays")
PHASE2_COLLECTIONS = (
    "employment",
    "archived_employment",
    "preferences",
    "onboarding",
    "greetings",
    "tour",
    "consent_records",
    "facts",
    "activity",
)
PHASE3_COLLECTIONS = (
    "terms",
    "diary",
    "alerts",
    "monitoring",
    "reminders",
    "notifications",
    "evidence",
    "reports",
    "sync",
    "ledger_summaries",
    "monitoring_deadlines",
    "artifact_stages",
)
# Phase 4/5 (schemas/rights.py). Evidence metadata stays in Phase 3's "evidence" collection (superset model).
PHASE45_COLLECTIONS = (
    "assessments",
    "investigations",
    "contracts",
    "evidence_access",
    "extractions",
    "complaints",
    "handoffs",
    "cases",
    "case_events",
    "audit",
)
USER_COLLECTIONS = frozenset(PHASE1_COLLECTIONS + PHASE2_COLLECTIONS + PHASE3_COLLECTIONS + PHASE45_COLLECTIONS)
# Exported to the worker on request (internal idempotency replays and telemetry are excluded).
EXPORTED_COLLECTIONS = tuple(
    c
    for c in PHASE1_COLLECTIONS + PHASE2_COLLECTIONS + PHASE3_COLLECTIONS + PHASE45_COLLECTIONS
    if c not in {"confirm_replays", "sync", "monitoring_deadlines", "artifact_stages"}
)


def checked(collection: str) -> str:
    if collection not in USER_COLLECTIONS:
        raise ValueError(f"unknown collection {collection!r}")
    return collection
