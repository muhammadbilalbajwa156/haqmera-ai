"""Rewrite Devanagari or Gurmukhi speech transcripts in Urdu (Perso-Arabic) script.

Gemini Live often transcribes spoken Urdu in Devanagari and Punjabi in Gurmukhi. The answer bank is written in
Urdu and Shahmukhi script, so a transcript is converted letter by letter before it is matched. The result is only
used to look up reviewed answers, never shown to the worker, so an approximate spelling is enough.
"""

import unicodedata

_CONSONANTS = {
    # Devanagari
    "क": "ک", "ख": "کھ", "ग": "گ", "घ": "گھ", "ङ": "ن", "च": "چ", "छ": "چھ", "ज": "ج", "झ": "جھ", "ञ": "ن",
    "ट": "ٹ", "ठ": "ٹھ", "ड": "ڈ", "ढ": "ڈھ", "ण": "ن", "त": "ت", "थ": "تھ", "द": "د", "ध": "دھ", "न": "ن",
    "प": "پ", "फ": "پھ", "ब": "ب", "भ": "بھ", "म": "م", "य": "ی", "र": "ر", "ल": "ل", "व": "و", "श": "ش",
    "ष": "ش", "स": "س", "ह": "ہ", "क़": "ق", "ख़": "خ", "ग़": "غ", "ज़": "ز", "फ़": "ف", "ड़": "ڑ", "ढ़": "ڑھ",
    "ऱ": "ر", "ळ": "ل", "य़": "ی",
    # Gurmukhi
    "ਕ": "ک", "ਖ": "کھ", "ਗ": "گ", "ਘ": "گھ", "ਙ": "ن", "ਚ": "چ", "ਛ": "چھ", "ਜ": "ج", "ਝ": "جھ", "ਞ": "ن",
    "ਟ": "ٹ", "ਠ": "ٹھ", "ਡ": "ڈ", "ਢ": "ڈھ", "ਣ": "ن", "ਤ": "ت", "ਥ": "تھ", "ਦ": "د", "ਧ": "دھ", "ਨ": "ن",
    "ਪ": "پ", "ਫ": "پھ", "ਬ": "ب", "ਭ": "بھ", "ਮ": "م", "ਯ": "ی", "ਰ": "ر", "ਲ": "ل", "ਵ": "و", "ਸ਼": "ش",
    "ਸ": "س", "ਹ": "ہ", "ੜ": "ڑ", "ਖ਼": "خ", "ਗ਼": "غ", "ਜ਼": "ز", "ਫ਼": "ف", "ਲ਼": "ل",
}
_INDEPENDENT = {
    "अ": "ا", "आ": "آ", "इ": "ا", "ई": "ای", "उ": "ا", "ऊ": "او", "ए": "اے", "ऐ": "اے", "ओ": "او", "औ": "او",
    "ऋ": "ر", "ਅ": "ا", "ਆ": "آ", "ਇ": "ا", "ਈ": "ای", "ਉ": "ا", "ਊ": "او", "ਏ": "اے", "ਐ": "اے", "ਓ": "او",
    "ਔ": "او",
}
# Vowel signs: (inside a word, at the end of a word)
_SIGNS = {
    "ा": ("ا", "ا"), "ि": ("", "ی"), "ी": ("ی", "ی"), "ु": ("", ""), "ू": ("و", "و"), "े": ("ی", "ے"),
    "ै": ("ی", "ے"), "ो": ("و", "و"), "ौ": ("و", "و"), "ृ": ("ر", "ر"),
    "ਾ": ("ا", "ا"), "ਿ": ("", "ی"), "ੀ": ("ی", "ی"), "ੁ": ("", ""), "ੂ": ("و", "و"), "ੇ": ("ی", "ے"),
    "ੈ": ("ی", "ے"), "ੋ": ("و", "و"), "ੌ": ("و", "و"),
}
_NASAL = {"ं", "ँ", "ਂ", "ੰ", "ঁ"}
_SILENT = {"्", "਼", "़", "ੱ", "ः", "ੑ", "‌", "‍"}
_PUNCT = {"?": "؟", ",": "،", "।": "۔", "॥": "۔"}


def _is_indic(char: str) -> bool:
    return "ऀ" <= char <= "ॿ" or "਀" <= char <= "੿"


def has_devanagari_or_gurmukhi(text: str) -> bool:
    return any(_is_indic(char) for char in text)


def to_urdu_script(text: str) -> str:
    """Letter-by-letter Perso-Arabic spelling of Devanagari or Gurmukhi text; other characters pass through."""
    text = unicodedata.normalize("NFD", text)
    out: list[str] = []
    i = 0
    while i < len(text):
        char = text[i]
        pair = text[i : i + 2]
        end = i + 1 >= len(text) or not _is_indic(text[i + 1])
        if pair in _CONSONANTS:  # consonant + nukta
            out.append(_CONSONANTS[pair])
            i += 2
            continue
        if char in _CONSONANTS:
            out.append(_CONSONANTS[char])
        elif char in _INDEPENDENT:
            out.append(_INDEPENDENT[char])
        elif char in _SIGNS:
            middle, final = _SIGNS[char]
            out.append(final if end else middle)
        elif char in _NASAL:
            following = text[i + 1] if i + 1 < len(text) else ""
            if end:
                out.append("ں")
            elif following not in {"न", "ਨ", "म", "ਮ"}:  # a doubled n or m is spelled once in Urdu
                out.append("ن")
        elif char in _SILENT:
            pass
        else:
            out.append(_PUNCT.get(char, char))
        i += 1
    return unicodedata.normalize("NFC", "".join(out))
