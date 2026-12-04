"""Validated personalisation config. Kept in sync with the Phase 1 profile (language, script, UI) so the
orchestrator and every endpoint answer in the worker's chosen language."""

from __future__ import annotations

from haqmera.assistant import store
from haqmera.core.interfaces import Repository
from haqmera.core.localization import Locale
from haqmera.runtime.errors import Unavailable
from haqmera.schemas.assistant import Preferences, PreferencesPatch
from haqmera.schemas.common import utcnow
from haqmera.schemas.domain import ProfilePatch, WorkerProfile
from haqmera.storage.diary import DiaryRepository, _Transaction
from haqmera.storage.records import with_patch, with_version

DOC = "current"


async def get_preferences(repo: Repository, user_id: str) -> Preferences:
    prefs = await store.load(repo, user_id, "preferences", DOC, Preferences)
    profile = await repo.get_profile(user_id)
    return effective_preferences(prefs, profile)


def effective_preferences(prefs: Preferences | None, profile: WorkerProfile | None) -> Preferences:
    if profile is None:
        return prefs or Preferences()
    return Preferences.model_validate(
        {
            **(prefs.model_dump() if prefs else {"updated_at": profile.updated_at}),
            "language": profile.preferred_language,
            "script": profile.preferred_script,
            "language_confirmed": profile.language_confirmed,
            "accessibility_mode": profile.ui.accessibility_mode,
            "text_size": profile.ui.text_size,
            "voice_first": profile.ui.voice_first,
        }
    )


def recommend_features(prefs: Preferences, *, onboarded: bool) -> list[str]:
    """Deterministic recommendations from the closed feature set (never generated UI)."""
    features = ["record_wage", "wage_history", "wage_check"]
    if not onboarded:
        features.insert(0, "tour")
    if prefs.voice_first:
        features.append("records")
    return features[:8]


async def patch_preferences(repo: Repository, user_id: str, patch: PreferencesPatch) -> Preferences:
    async def apply(tx: _Transaction) -> Preferences:
        raw_profile = await tx.read("profile", DOC)
        raw_prefs = await tx.read("preferences", DOC)
        profile = WorkerProfile.model_validate(raw_profile) if raw_profile else WorkerProfile(user_id=user_id)
        current = effective_preferences(
            Preferences.model_validate(raw_prefs) if raw_prefs else None, profile if raw_profile else None
        )
        changes = patch.model_dump(exclude_unset=True, exclude_none=True)
        language_changed = "language" in changes or "script" in changes
        if "language" in changes:
            changes["language_confirmed"] = True
        updated = Preferences.model_validate({**current.model_dump(), **changes, "updated_at": utcnow()})
        updated.recommended_features = recommend_features(updated, onboarded=profile.onboarding_completed)
        ui = profile.ui.model_copy(
            update={
                "language": updated.language,
                "script": updated.script,
                "direction": Locale(updated.language, updated.script).direction,
                "text_size": updated.text_size,
                "accessibility_mode": updated.accessibility_mode,
                "voice_first": updated.voice_first,
            }
        )
        profile_patch = ProfilePatch(
            preferred_language=updated.language if language_changed else None,
            preferred_script=updated.script if language_changed else None,
            ui=ui,
        )
        saved_profile = with_patch(profile, profile_patch).model_copy(
            update={"language_confirmed": updated.language_confirmed}
        )
        tx.write("profile", DOC, with_version(saved_profile, profile.version + 1))
        tx.write("preferences", DOC, updated)
        return updated

    updated = await DiaryRepository(getattr(repo, "diary_backend", repo))._atomic(user_id, apply)
    try:
        await store.record_activity(repo, user_id, "preferences_updated")
    except Unavailable:
        pass
    return updated
