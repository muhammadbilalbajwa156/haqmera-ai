"""Retrieve only the context categories used by an intent."""

from datetime import date, timedelta
from typing import Any

from haqmera.core.interfaces import Repository
from haqmera.memory.sessions import conversation
from haqmera.schemas.common import Intent, pakistan_today
from haqmera.security.consent import Consent, allows
from haqmera.storage.records import is_expired

_PROFILE = frozenset({Intent.ONBOARDING, Intent.PROFILE_UPDATE, Intent.APP_TOUR})
_EMPLOYMENT = frozenset({Intent.WAGE_ANALYSIS, Intent.OVERTIME_ANALYSIS, Intent.EMPLOYMENT_CONTRACT})
_WAGES = frozenset({Intent.WAGE_HISTORY, Intent.WAGE_ANALYSIS, Intent.OVERTIME_ANALYSIS})
_SESSION = frozenset({Intent.DAILY_WAGE_RECORD, Intent.PROFILE_UPDATE, Intent.CLARIFICATION_REQUIRED})


async def retrieve_context(
    repo: Repository,
    user_id: str,
    session_id: str,
    intent: Intent,
    *,
    history_max_messages: int = 6,
    wage_days: int = 30,
    today: date | None = None,
) -> dict[str, Any]:
    profile = await repo.get_profile(user_id)
    result: dict[str, Any] = {}
    if profile is not None:
        result["language"] = {"preferred": profile.preferred_language, "confirmed": profile.language_confirmed}
        if intent in _PROFILE:
            result["profile"] = profile.model_dump(mode="json", include={"ui", "onboarding_completed"})
            if allows(profile, Consent.PROFILE_DETAILS):
                result["profile"]["display_name"] = profile.display_name
        if intent in _EMPLOYMENT and allows(profile, Consent.EMPLOYMENT_DETAILS):
            result["employment"] = profile.employment.model_dump(
                mode="json", include={"pay_basis", "agreed_rate_pkr", "standard_hours_per_day", "overtime_multiplier"}
            )
    if intent in _WAGES and allows(profile, Consent.WAGE_RECORDS):
        end = today or pakistan_today()
        start = end - timedelta(days=max(1, min(wage_days, 90)) - 1)
        entries = await repo.list_wage_entries(user_id, start=start, end=end, limit=100)
        fields = {"work_date", "amount_received_pkr", "hours_worked", "currency"}
        result["wage_records"] = [entry.model_dump(mode="json", include=fields) for entry in entries]
    if intent in _SESSION:
        session = await repo.get_session(user_id, session_id)
        if session is not None:
            pending_id = session.get("pending_confirmation_id")
            if isinstance(pending_id, str):
                pending = await repo.get_confirmation(user_id, pending_id)
                if (
                    pending
                    and pending.session_id == session_id
                    and not pending.resolved
                    and not is_expired(pending.expires_at)
                ):
                    result["pending_confirmations"] = [{"confirmation_id": pending_id, "kind": pending.change.kind}]
            if history_max_messages > 0 and allows(profile, Consent.CONVERSATION_HISTORY):
                view = conversation(session_id, session, include_history=True)
                result["conversation_summary"] = view.summary
                result["recent_messages"] = [
                    entry.model_dump() for entry in view.messages[-min(history_max_messages, 30) :]
                ]
    return result
