"""Typed access to the Phase 2 per-user documents. The only way assistant services touch storage."""

from __future__ import annotations

from typing import TypeVar
from uuid import uuid4

from pydantic import BaseModel

from haqmera.core.interfaces import Repository
from haqmera.schemas.assistant import ActivityEvent, ConfirmedFact, ConsentRecord

M = TypeVar("M", bound=BaseModel)


async def load[M: BaseModel](repo: Repository, user_id: str, collection: str, doc_id: str, model: type[M]) -> M | None:
    data = await repo.get_doc(user_id, collection, doc_id)
    return model.model_validate(data) if data is not None else None


async def save(repo: Repository, user_id: str, collection: str, doc_id: str, value: BaseModel) -> None:
    await repo.put_doc(user_id, collection, doc_id, value.model_dump(mode="json"))


async def record_activity(repo: Repository, user_id: str, kind: str) -> None:
    event = ActivityEvent(event_id=uuid4().hex, user_id=user_id, kind=kind)  # type: ignore[arg-type]
    await save(repo, user_id, "activity", event.event_id, event)


async def record_consents(repo: Repository, user_id: str, consents: dict[str, bool], source: str) -> None:
    for consent, granted in consents.items():
        rec = ConsentRecord(
            record_id=uuid4().hex,
            user_id=user_id,
            consent=consent,
            granted=granted,
            source=source,  # type: ignore[arg-type]
        )
        await save(repo, user_id, "consent_records", rec.record_id, rec)


async def record_fact(repo: Repository, user_id: str, key: str, value: str, source: str) -> None:
    """Confirmed facts are append-only: a correction supersedes, never silently overwrites, the old fact."""
    current = await load(repo, user_id, "facts", f"current-{key}", ConfirmedFact)
    if current is not None and current.value == value:
        return
    fact = ConfirmedFact(fact_id=uuid4().hex, user_id=user_id, key=key, value=value[:200], source=source)  # type: ignore[arg-type]
    if current is not None:
        await save(repo, user_id, "facts", current.fact_id, current.model_copy(update={"superseded_by": fact.fact_id}))
    await save(repo, user_id, "facts", f"current-{key}", fact)
