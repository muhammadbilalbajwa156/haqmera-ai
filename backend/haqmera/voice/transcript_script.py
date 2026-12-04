"""Validate the script of provider-generated captions."""

import unicodedata

from haqmera.schemas.common import Language


def caption_script_matches(text: str, language: Language) -> bool:
    text = unicodedata.normalize("NFKC", text)
    if has_indic_script(text):
        return False
    scripts = {
        unicodedata.name(char, "").split(" ", 1)[0]
        for char in text
        if unicodedata.category(char)[0] in {"L", "M"} and char not in "\u200c\u200d"
    }
    scripts.discard("COMBINING")  # Latin or Arabic accents after Unicode normalization.
    if language == Language.ENGLISH:
        return scripts <= {"LATIN"}
    # Keep mixed-script code-switching, provided there is an Arabic-script anchor.
    return scripts <= {"ARABIC", "LATIN"} and ("ARABIC" in scripts or not scripts)


def has_indic_script(text: str) -> bool:
    for char in unicodedata.normalize("NFKC", text):
        code = ord(char)
        if (
            0x0900 <= code <= 0x097F
            or 0x0A00 <= code <= 0x0A7F
            or 0xA8E0 <= code <= 0xA8FF
            or 0x11B00 <= code <= 0x11B5F
        ):
            return True
    return False
