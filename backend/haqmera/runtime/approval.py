"""Request-local proof binding an approved confirmation to its original stored proposal."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from haqmera.schemas.common import ErrorCode
from haqmera.schemas.envelope import PendingConfirmation, StateChangeKind
from haqmera.storage.records import key_digest


@dataclass(slots=True)
class Approval:
    pending: PendingConfirmation
    request_id: str
    replay_key: str | None = None
    resumed: bool = False
    resolved_here: bool = False
    used: bool = False


SUBMISSION_KEYED = frozenset(
    {
        StateChangeKind.WAGE_RECORD_CREATE,
        StateChangeKind.DIARY_RECORD_CREATE,
        StateChangeKind.REMINDER_SET,
    }
)
RECOVERABLE = SUBMISSION_KEYED | {StateChangeKind.PROFILE_UPDATE, StateChangeKind.LANGUAGE_SET}
RETRYABLE_APPROVAL_ERRORS = frozenset({ErrorCode.STORAGE_UNAVAILABLE, ErrorCode.TIMEOUT})


current_approval: ContextVar[Approval | None] = ContextVar("current_approval", default=None)


def profile_revision(change_id: str) -> int | None:
    version, separator, _ = change_id.partition("-")
    return int(version) if separator and version.isdecimal() else None


@contextmanager
def approved_confirmation(
    pending: PendingConfirmation, request_id: str, *, replay_key: str | None = None
) -> Iterator[None]:
    token = current_approval.set(Approval(pending.model_copy(deep=True), request_id, replay_key))
    try:
        yield
    finally:
        current_approval.reset(token)


def journal_key(pending: PendingConfirmation) -> str | None:
    approval = current_approval.get()
    if approval is None or pending.change.kind not in RECOVERABLE:
        return None
    if (approval.pending.user_id, approval.pending.confirmation_id) != (pending.user_id, pending.confirmation_id):
        return None
    return approval.replay_key or key_digest(approval.request_id)


def note_resolution(user_id: str, confirmation_id: str, *, resumed: bool = False) -> None:
    approval = current_approval.get()
    if approval and (user_id, confirmation_id) == (approval.pending.user_id, approval.pending.confirmation_id):
        approval.resolved_here = True
        approval.resumed = resumed
