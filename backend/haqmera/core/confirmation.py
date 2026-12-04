"""Optional bridge to the Runtime team's request-local approval proof."""

from contextlib import AbstractContextManager, nullcontext

from haqmera.schemas.envelope import PendingConfirmation


def approval_scope(pending: PendingConfirmation, request_id: str) -> AbstractContextManager[None]:
    try:
        from haqmera.runtime.approval import approved_confirmation, current_approval
    except ModuleNotFoundError as exc:
        if exc.name != "haqmera.runtime.approval":
            raise
        # Standalone Protocol fakes do not need the production applier's approval proof.
        return nullcontext()
    if current_approval.get() is not None:
        return nullcontext()
    return approved_confirmation(pending, request_id)
