"""A short-lived, user-scoped marker for an open wage capture form."""

from datetime import datetime, timedelta
from typing import Any

from haqmera.core.interfaces import ExecutionContext, Repository
from haqmera.schemas.common import Intent, utcnow

_WAGE_FORMS = ("wage", "wage_record", Intent.DAILY_WAGE_RECORD)
_EXPIRY = "wage_form_expires_at"


def wage_form_open(session: dict[str, Any] | None) -> bool:
    if not session or session.get("active_form") not in _WAGE_FORMS:
        return False
    if _EXPIRY not in session:
        return True
    try:
        expires = datetime.fromisoformat(session[_EXPIRY])
        return expires.tzinfo is not None and expires > utcnow()
    except (TypeError, ValueError):
        return False


async def set_wage_form(
    repo: Repository,
    ctx: ExecutionContext,
    session_id: str,
    *,
    ttl_seconds: int,
    close_snapshot: dict[str, Any] | None = None,
) -> None:
    def update(session: dict[str, Any]) -> dict[str, Any]:
        if close_snapshot is None:
            return {
                **session,
                "active_form": "wage_record",
                _EXPIRY: (utcnow() + timedelta(seconds=ttl_seconds)).isoformat(),
            }
        if session.get("active_form") in _WAGE_FORMS and session.get(_EXPIRY) == close_snapshot.get(_EXPIRY):
            return {key: value for key, value in session.items() if key not in {"active_form", _EXPIRY}}
        return session

    user_id = ctx.principal.user_id
    if atomic_update := getattr(repo, "update_session", None):
        ctx.charge_tool("update_session")
        await atomic_update(user_id, session_id, update)
    else:
        ctx.charge_tool("get_session")
        session = await repo.get_session(user_id, session_id)
        if session is not None:
            ctx.charge_tool("save_session")
            await repo.save_session(user_id, session_id, update(session))
