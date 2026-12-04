"""Phase 6 defaults layered onto the existing worker preferences."""

from pydantic import Field, StrictBool, model_validator

from haqmera.assistant import store
from haqmera.assistant.preferences import DOC, get_preferences, patch_preferences
from haqmera.core.interfaces import Repository
from haqmera.core.localization import Locale
from haqmera.runtime.errors import Forbidden
from haqmera.schemas.assistant import Preferences, PreferencesPatch
from haqmera.schemas.common import Language, StrictModel
from haqmera.voice.persona import VoicePersona, voice_persona

_EXTRA_DOC = "voice"


class VoiceExtras(StrictModel):
    spoken_greeting_opt_in: StrictBool = False
    autoplay: StrictBool = True  # replies to spoken turns are spoken; quiet mode still silences everything
    speaking_rate: float = Field(default=0.95, ge=0.75, le=1.25)


class VoicePreferences(VoiceExtras):
    preferences: Preferences
    active_voice: VoicePersona
    voices: dict[Language, VoicePersona]


class VoicePreferencesPatch(PreferencesPatch):
    spoken_greeting_opt_in: StrictBool | None = None
    autoplay: StrictBool | None = None
    speaking_rate: float | None = Field(default=None, ge=0.75, le=1.25)

    @model_validator(mode="after")
    def consistent_greeting_opt_in(self) -> "VoicePreferencesPatch":
        if (
            self.auto_greeting is not None
            and self.spoken_greeting_opt_in is not None
            and self.auto_greeting != self.spoken_greeting_opt_in
        ):
            raise ValueError("The greeting settings must agree.")
        return self


async def effective_preferences(repo: Repository, uid: str) -> Preferences:
    prefs = await get_preferences(repo, uid)
    profile = await repo.get_profile(uid)
    if profile is not None and profile.user_id != uid:
        raise Forbidden()
    if profile is not None and profile.language_confirmed:
        # The existing language action updates the profile. Use it for new sessions and greetings too.
        prefs = Preferences.model_validate(
            prefs.model_dump()
            | {"language": profile.preferred_language, "script": profile.preferred_script, "language_confirmed": True}
        )
    return prefs


async def effective_locale(repo: Repository, uid: str) -> Locale:
    prefs = await effective_preferences(repo, uid)
    return Locale(prefs.language, prefs.script)


async def load_preferences(repo: Repository, uid: str) -> VoicePreferences:
    prefs = await effective_preferences(repo, uid)
    extras = await store.load(repo, uid, "preferences", _EXTRA_DOC, VoiceExtras) or VoiceExtras()
    return VoicePreferences(
        preferences=prefs,
        active_voice=voice_persona(prefs.language, prefs.assistant_voice),
        voices={language: voice_persona(language, prefs.assistant_voice) for language in Language},
        **extras.model_dump(exclude={"spoken_greeting_opt_in"}),
        spoken_greeting_opt_in=extras.spoken_greeting_opt_in and prefs.auto_greeting,
    )


async def update_preferences(repo: Repository, uid: str, patch: VoicePreferencesPatch) -> VoicePreferences:
    changes = patch.model_dump(exclude_none=True)
    extra_changes = {key: changes.pop(key) for key in VoiceExtras.model_fields.keys() & changes.keys()}
    opt_in = extra_changes.get("spoken_greeting_opt_in", changes.get("auto_greeting"))
    if opt_in is not None:
        changes["auto_greeting"] = extra_changes["spoken_greeting_opt_in"] = opt_in
    if changes:
        await patch_preferences(repo, uid, PreferencesPatch.model_validate(changes))
    if extra_changes:
        current = await store.load(repo, uid, "preferences", _EXTRA_DOC, VoiceExtras) or VoiceExtras()
        await store.save(
            repo,
            uid,
            "preferences",
            _EXTRA_DOC,
            VoiceExtras.model_validate(
                current.model_dump() | extra_changes,
            ),
        )
    return await load_preferences(repo, uid)


class GreetingPreferencesOverlay:
    """Pass effective voice opt-in to the existing greeting service before it counts a greeting as spoken."""

    def __init__(self, repo: Repository, uid: str, prefs: VoicePreferences) -> None:
        self.repo, self.uid, self.prefs = repo, uid, prefs
        self.diary_backend = getattr(repo, "diary_backend", repo)

    async def get_doc(self, uid: str, collection: str, doc_id: str) -> dict | None:
        if (uid, collection, doc_id) == (self.uid, "preferences", DOC):
            return self.prefs.preferences.model_dump(mode="json") | {"auto_greeting": self.prefs.spoken_greeting_opt_in}
        return await self.repo.get_doc(uid, collection, doc_id)

    def __getattr__(self, name: str):
        return getattr(self.repo, name)
