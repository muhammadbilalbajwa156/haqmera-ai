"""Structured localisation for the frontend (language, script, direction, font, honest voice status)."""

from __future__ import annotations

from haqmera.core.localization import Locale
from haqmera.schemas.assistant import LocalisationView, Preferences, VoiceCapability, VoiceSupport
from haqmera.schemas.common import Language, Script

# Status reflects what was verified in this project (see docs/TEST_RESULTS.md, speech section).
# Speech input is the device recogniser in Phase 2; server speech (Gemini Live) is Phase 6.
VOICE: dict[Language, VoiceCapability] = {
    Language.URDU: VoiceCapability(
        language=Language.URDU,
        speech_output=VoiceSupport.AVAILABLE,
        speech_input=VoiceSupport.EXPERIMENTAL,
        note="Cloud Text-to-Speech ur-IN Chirp 3 HD voice (verified by round-trip transcription).",
    ),
    Language.ENGLISH: VoiceCapability(
        language=Language.ENGLISH,
        speech_output=VoiceSupport.AVAILABLE,
        speech_input=VoiceSupport.EXPERIMENTAL,
        note="Cloud Text-to-Speech en-IN Chirp 3 HD voice.",
    ),
    Language.PUNJABI: VoiceCapability(
        language=Language.PUNJABI,
        speech_output=VoiceSupport.EXPERIMENTAL,
        speech_input=VoiceSupport.EXPERIMENTAL,
        note="No Shahmukhi (Pakistani Punjabi) voice exists; pa-IN is Gurmukhi-oriented Preview. Not reliable.",
    ),
}


def localisation(language: Language, script: Script = Script.NATIVE) -> LocalisationView:
    locale = Locale(language, script)
    native = locale.script == Script.NATIVE and language != Language.ENGLISH
    return LocalisationView(
        language=language,
        script=locale.script,
        direction="rtl" if locale.direction == "rtl" else "ltr",
        font_hint="nastaliq" if native else "latin",
        voice=VOICE[language],
    )


def from_preferences(prefs: Preferences) -> LocalisationView:
    return localisation(prefs.language, prefs.script)
