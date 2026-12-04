"""Shared record encoding and profile update semantics for storage adapters."""

import base64
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from typing import Any
from zoneinfo import ZoneInfo

from pydantic_core import to_jsonable_python

from haqmera.schemas.common import Language, Script, text_direction, utcnow
from haqmera.schemas.domain import ProfilePatch, WageEntry, WorkerProfile

DEFAULT_EMPLOYMENT_ID = "primary-job"
CONFIRMATION_JOURNAL_FIELDS = frozenset({"approved_operation", "approved_profile"})


def document_id(value: str) -> str:
    # Keep ordinary IDs readable, and encode reserved segments injectively.
    if value and len(value.encode()) <= 1500 and "/" not in value and value not in {".", ".."}:
        if not value.startswith("~") and not (value.startswith("__") and value.endswith("__")):
            return value
    return "~" + base64.urlsafe_b64encode(value.encode()).decode("ascii")


def key_digest(key: str) -> str:
    return sha256(key.encode()).hexdigest()


def encode(data: Any) -> Any:
    return to_jsonable_python(data)


def export_records(collection: str, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if collection == "confirmations":
        return [
            {
                key: value
                for key, value in row.items()
                if key not in CONFIRMATION_JOURNAL_FIELDS and key != "submission_fingerprint"
            }
            for row in records
        ]
    return records


def with_patch(profile: WorkerProfile, patch: ProfilePatch) -> WorkerProfile:
    changes = patch.model_dump(exclude_unset=True)
    changes = {key: value for key, value in changes.items() if value is not None or key == "display_name"}
    language = patch.preferred_language or profile.preferred_language
    script = patch.preferred_script or profile.preferred_script
    if language in {Language.PUNJABI, Language.ENGLISH}:
        script = Script.NATIVE
    if patch.preferred_language is not None or patch.preferred_script is not None:
        changes["language_confirmed"] = True
    if patch.preferred_language is not None or patch.preferred_script is not None or "ui" in changes:
        changes["preferred_script"] = script
        changes["ui"] = {
            **(changes.get("ui") or profile.ui.model_dump()),
            "language": language,
            "script": script,
            "direction": text_direction(language, script),
        }
    return WorkerProfile.model_validate({**profile.model_dump(), **changes})


def with_version(profile: WorkerProfile, version: int) -> WorkerProfile:
    return profile.model_copy(update={"version": version, "updated_at": utcnow()})


def wage_in_window(entry: WageEntry, start: date | None, end: date | None) -> bool:
    return (start is None or entry.work_date >= start) and (end is None or entry.work_date <= end)


def is_expired(expires_at: datetime) -> bool:
    return expires_at.tzinfo is None or expires_at <= utcnow()


def wage_with_history_scope(entry: WageEntry) -> WageEntry:
    if entry.employment_id is None:
        return entry.model_copy(update={"employment_id": DEFAULT_EMPLOYMENT_ID})
    return entry


def primary_employment_id(records: list[dict[str, Any]], user_id: str) -> str:
    return next(
        (row["employment_id"] for row in records if row.get("user_id") == user_id and row.get("is_primary")),
        DEFAULT_EMPLOYMENT_ID,
    )


def next_monitoring_run(now: datetime) -> datetime:
    pakistan = ZoneInfo("Asia/Karachi")
    day = now.astimezone(pakistan).date() + timedelta(days=1)
    return datetime.combine(day, time.min, pakistan).astimezone(UTC)
