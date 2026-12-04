"""Consent checks shared by direct writes, agent proposals, and session memory."""

from enum import StrEnum

from pydantic import ValidationError

from haqmera.core.interfaces import Repository
from haqmera.runtime.errors import ConsentRequired, InvalidRequest
from haqmera.schemas.domain import ProfilePatch, WageEntryDraft, WorkerProfile
from haqmera.schemas.envelope import PendingConfirmation, StateChangeKind


class Consent(StrEnum):
    WAGE_RECORDS = "store_wage_records"
    PROFILE_DETAILS = "store_profile_details"
    EMPLOYMENT_DETAILS = "store_employment_details"
    CONVERSATION_HISTORY = "store_conversation_history"


def allows(profile: WorkerProfile | None, category: Consent) -> bool:
    return profile is not None and profile.consents.get(category) is True


async def require_consent(repo: Repository, user_id: str, category: Consent) -> None:
    if not allows(await repo.get_profile(user_id), category):
        raise ConsentRequired()


def check_profile_patch(profile: WorkerProfile | None, patch: ProfilePatch) -> None:
    if patch.display_name is not None and not allows(profile, Consent.PROFILE_DETAILS):
        raise ConsentRequired()
    if patch.employment is not None and not allows(profile, Consent.EMPLOYMENT_DETAILS):
        raise ConsentRequired()


def check_pending(profile: WorkerProfile | None, pending: PendingConfirmation) -> None:
    """A preview can contain sensitive fields before its proposed write is authorized."""
    try:
        if pending.change.kind == StateChangeKind.WAGE_RECORD_CREATE:
            WageEntryDraft.model_validate(pending.change.payload)
            if not allows(profile, Consent.WAGE_RECORDS):
                raise ConsentRequired()
        elif pending.change.kind == StateChangeKind.PROFILE_UPDATE:
            check_profile_patch(profile, ProfilePatch.model_validate(pending.change.payload))
    except ValidationError:
        raise InvalidRequest() from None
