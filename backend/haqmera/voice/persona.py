"""The same two Google prebuilt voice names across voice transports."""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from haqmera.schemas.assistant import AssistantVoice
from haqmera.schemas.common import Language, StrictModel

PERSONAS = {AssistantVoice.FEMALE: "Achernar", AssistantVoice.MALE: "Achird"}
CHIRP_LOCALES = {Language.URDU: "ur-IN", Language.PUNJABI: "pa-IN", Language.ENGLISH: "en-IN"}


class VoicePersona(StrictModel):
    name: str
    persona: AssistantVoice
    language: Language
    tts_locale: str
    tts_voice: str
    experimental: bool


def voice_persona(language: Language, persona: AssistantVoice) -> VoicePersona:
    # One constant male voice for every worker, matching the product video. A stored "female" choice from
    # an earlier version is ignored so the app never switches voice mid-conversation.
    persona = AssistantVoice.MALE
    locale = CHIRP_LOCALES[language]
    name = PERSONAS[persona]
    return VoicePersona(
        name=name,
        persona=persona,
        language=language,
        tts_locale=locale,
        tts_voice=f"{locale}-Chirp3-HD-{name}",
        experimental=language == Language.PUNJABI,
    )


class CustomVoiceSettings(BaseSettings):
    """Server-only provisioning settings for a future consented voice rollout."""

    model_config = SettingsConfigDict(env_prefix="VOICE_CUSTOM_VOICE_", extra="ignore", hide_input_in_errors=True)

    consent_verified: bool = False
    chirp_key: SecretStr | None = None
    gemini_voice: SecretStr | None = None
    live_sample_path: str | None = None
    live_consent_path: str | None = None
