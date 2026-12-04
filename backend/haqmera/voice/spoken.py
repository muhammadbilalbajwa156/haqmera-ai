"""Speech-only rendering of replies: the screen keeps the full text; the voice skips what reads badly aloud."""

from __future__ import annotations

from haqmera.automation.copy3 import pick
from haqmera.core.localization import Locale
from haqmera.rights_copy import rights_text
from haqmera.schemas.envelope import AgentMessageResponse
from haqmera.schemas.rights import RightsAnswer


def without_source_excerpt(text: str, locale: Locale) -> str:
    quote = rights_text(locale, "source_quote")
    lines = []
    for line in text.splitlines():
        if line.lstrip().startswith(quote):
            break
        if line.strip():
            lines.append(line.strip())
    return " ".join(lines)


def spoken_rights(reply: AgentMessageResponse) -> str | None:
    """Speak verified summaries, record facts and guidance; leave original legal excerpts and citation metadata
    (often English statutory text) to the screen, which always shows them in full."""
    locale = Locale(reply.language, reply.script)
    spoken, found = [], False
    for result in reply.results:
        if isinstance(result.data, dict) and result.data.get("library") is not None:
            # Library replies already carry a localized summary or referral; quotes stay on screen.
            spoken.append(result.user_message)
            found = True
            continue
        raw = result.data.get("answer") if isinstance(result.data, dict) else None
        if not isinstance(raw, dict):
            spoken.append(result.user_message)
            continue
        try:
            answer = RightsAnswer.model_validate(raw)
        except ValueError:
            return None
        parts = [text for claim in answer.claims if (text := without_source_excerpt(claim.text, locale))]
        if any(claim.citations for claim in answer.claims):
            parts.append(rights_text(locale, "source_open"))
        spoken.append("\n".join([*parts, answer.disclaimer]))
        found = True
    # Mixed replies speak every result's own message, so nothing but the excerpts is dropped.
    return "\n".join(part for part in spoken if part) if found else None


# New copy (Phase 7): pending native-speaker review alongside the other unreviewed lines.
_NO_SPEECH = (
    "آواز صاف سنائی نہیں دی۔ دوبارہ بولیں یا لکھ دیں۔",
    "Awaz saaf sunai nahi di. Dobara bolein ya likh dein.",
    "آواز صاف سنائی نئیں دتی۔ فیر بولو یا لکھ دیو۔",
    "I couldn't hear that clearly. Please say it again or type it.",
)

_SPEECH_UNAVAILABLE = (
    "آواز کو تحریر میں بدلنے میں مسئلہ ہوا۔ دوبارہ کوشش کریں یا اپنا پیغام لکھیں۔",
    "Awaz ko tehreer mein badalne mein masla hua. Dobara koshish karein ya apna paigham likhein.",
    "آواز لکھن وچ مسئلہ ہویا اے۔ فیر کوشش کرو یا اپنا سنیہا لکھو۔",
    "We couldn't transcribe the recording. Try again or type your message.",
)


def no_speech_prompt(locale: Locale) -> str:
    """Spoken retry prompt when recognition heard nothing, so the worker is never met with silence."""
    return pick(_NO_SPEECH, locale)


def speech_unavailable(locale: Locale) -> str:
    return pick(_SPEECH_UNAVAILABLE, locale)
