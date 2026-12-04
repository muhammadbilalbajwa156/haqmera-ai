"""Bounded conversation memory with a deterministic, text-free rollover summary."""

from collections import Counter
from collections.abc import Callable
from typing import Any, Literal

from pydantic import Field, ValidationError

from haqmera.core.interfaces import Repository
from haqmera.schemas.common import Intent, StrictModel, utcnow
from haqmera.security.consent import Consent, allows

_MAX_RECORDED_MESSAGES = 30
_HISTORY_FIELDS = (
    "history_summary",
    "history_messages",
    "history_rollover",
    "history_intents",
    "recent_messages",
    "rights_contract_draft",
)


class SessionMessage(StrictModel):
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=4000)


class SessionView(StrictModel):
    session_id: str
    created_at: str | None = None
    updated_at: str | None = None
    summary: str = ""
    messages: list[SessionMessage] = Field(default_factory=list, max_length=_MAX_RECORDED_MESSAGES)


def conversation(session_id: str, data: dict[str, Any], *, include_history: bool) -> SessionView:
    fields: dict[str, Any] = {}
    if include_history:
        fields = {"summary": data.get("history_summary", ""), "messages": data.get("history_messages", [])}
    return SessionView(
        session_id=session_id, created_at=data.get("created_at"), updated_at=data.get("updated_at"), **fields
    )


async def write_turn(
    repo: Repository,
    user_id: str,
    session_id: str,
    *,
    user_text: str | None,
    answer: str,
    intents: list[Intent],
    pending_id: str | None,
    max_messages: int,
) -> None:
    messages: list[SessionMessage] = []
    if max_messages > 0:
        if user_text:
            messages.append(SessionMessage(role="user", text=user_text))
        if answer.strip():
            messages.append(SessionMessage(role="assistant", text=answer[:4000]))

    def update_metadata(data: dict[str, Any]) -> None:
        data["updated_at"] = utcnow().isoformat()
        if pending_id is not None:
            data["pending_confirmation_id"] = pending_id

    def without_history(data: dict[str, Any]) -> dict[str, Any]:
        update_metadata(data)
        for key in _HISTORY_FIELDS:
            data.pop(key, None)
        return data

    def update(data: dict[str, Any]) -> dict[str, Any]:
        if max_messages <= 0:
            return without_history(data)
        update_metadata(data)
        try:
            previous = conversation(session_id, data, include_history=True).messages
        except ValidationError:
            previous = []
        combined = previous + messages
        keep = min(max_messages, _MAX_RECORDED_MESSAGES)
        cutoff = max(0, len(combined) - keep)
        counts = Counter(data.get("history_rollover", {}))
        counts.update(message.role for message in combined[:cutoff])
        recent_intents = list(dict.fromkeys([*intents, *data.get("history_intents", [])]))[:6]
        data.update(
            history_messages=[message.model_dump() for message in combined[cutoff:]],
            recent_messages=[message.text for message in combined[cutoff:] if message.role == "user"],
            history_rollover=dict(counts),
            history_intents=recent_intents,
            history_summary=(
                f"Earlier messages: {counts['user']} from worker, {counts['assistant']} from assistant. "
                f"Recent intents: {', '.join(recent_intents)}."
            ),
        )
        return data

    mutate: Callable[..., Any] | None = getattr(repo, "update_session", None)
    if mutate is not None:
        await mutate(user_id, session_id, update, without_history=without_history)
        return
    session = await repo.get_session(user_id, session_id)
    if session is not None:
        profile = await repo.get_profile(user_id)
        transform = update if allows(profile, Consent.CONVERSATION_HISTORY) else without_history
        await repo.save_session(user_id, session_id, transform(session))
