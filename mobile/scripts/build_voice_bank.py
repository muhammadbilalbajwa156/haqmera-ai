"""Record reviewed, fixed HaqMera speech as mono MP3s without an app account.

From the backend repo, with event-project credentials:
    ACCESS_TOKEN=$(gcloud auth print-access-token) PROJECT=your-gcp-project \
        uv run python ../haqmera-private-/mobile/scripts/build_voice_bank.py

Requires ffmpeg. Existing clips and their index entries are preserved. The run stops after 2,500
new clips at most. Resume with the same command if it is interrupted.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import subprocess
import sys
from itertools import islice
from pathlib import Path

import httpx

SCRIPT = Path(__file__).resolve()
OUT = SCRIPT.parent.parent / "public" / "voice" / "bank"
BACKEND = SCRIPT.parents[3] / "haqmera-private" / "backend"
SPLIT = re.compile(r"(?<=[۔؟?!.])\s+")
COLUMNS = {"ur": 0, "pa": 2, "en": 3}
MAX_NEW = 2500
APP_SENTENCES = {
    "ur": "بدلنا ہو تو نیا جواب دیں، ورنہ بتائیں میں اور کیا مدد کروں۔",
    "pa": "بدلنا ہووے تے نواں جواب دیو، نہیں تے دسو میں ہور کی مدد کراں۔",
    "en": "Give a new answer to change it, or tell me what else I can help with.",
}
ACKNOWLEDGEMENTS = {
    "ur": ("جی، ایک لمحہ۔", "جی، دیکھتا ہوں۔", "ذرا سا وقت دیں۔"),
    "pa": ("جی، اک پل۔", "جی، ویکھدا آں۔", "بس اک پل دیو۔"),
    "en": ("One moment.", "Let me check.", "Just a second."),
}


def catalogue() -> dict[str, dict[str, None]]:
    from haqmera.assistant import copy
    from haqmera.assistant.knowledge import knowledge_base

    # Give acknowledgements priority if a recording run stops partway through.
    out = {language: dict.fromkeys(ACKNOWLEDGEMENTS[language]) for language in COLUMNS}

    def add(language: str, text: str) -> None:
        if "{" not in text and (normalized := " ".join(text.split())):
            out[language].setdefault(normalized)

    def add_copy(entry: tuple[str, str, str, str]) -> None:
        for language, column in COLUMNS.items():
            for part in SPLIT.split(" ".join(entry[column].split())):
                add(language, part)

    for table in (
        "QUESTIONS",
        "VOICE_ACKNOWLEDGEMENTS",
        "ACKNOWLEDGEMENTS",
        "ERRORS",
        "GREETING",
        "ACTION_LABELS",
    ):
        for entry in getattr(copy, table).values():
            add_copy(entry)
    for row in copy.TOUR:
        add_copy(row[2])
        add_copy(row[3])
    for language, text in APP_SENTENCES.items():
        add(language, text)
    for entry in knowledge_base().entries:
        for language in COLUMNS:
            # One clip per complete answer keeps the reviewed pauses and avoids a fetch per sentence.
            add(language, entry.say[language])
    return out


def clip_name(language: str, text: str) -> str:
    digest = hashlib.sha1(f"{language}|{text}".encode(), usedforsecurity=False).hexdigest()[:10]
    return f"{language}-{digest}.mp3"


def as_mono_mp3(audio: bytes) -> bytes:
    return subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-ac",
            "1",
            "-ar",
            "24000",
            "-codec:a",
            "libmp3lame",
            "-b:a",
            "32k",
            "-f",
            "mp3",
            "pipe:1",
        ],
        input=audio,
        capture_output=True,
        check=True,
    ).stdout


def record(languages: list[str], texts: dict[str, dict[str, None]], limit: int) -> None:
    from haqmera.assistant.speech import ENDPOINT
    from haqmera.core.localization import for_speech
    from haqmera.schemas.assistant import AssistantVoice
    from haqmera.schemas.common import Language
    from haqmera.voice.persona import voice_persona
    from haqmera.voice.preferences import VoiceExtras

    missing = (
        (language, text)
        for group in ({language: ACKNOWLEDGEMENTS[language] for language in languages}, texts)
        for language in languages
        for text in group[language]
        if not (OUT / clip_name(language, text)).is_file()
    )
    # Generating resumes from any completed clips. Do not read credentials when nothing needs recording.
    todo = list(islice(dict.fromkeys(missing), limit))
    if not todo:
        return
    headers = {
        "Authorization": f"Bearer {os.environ['ACCESS_TOKEN']}",
        "x-goog-user-project": os.environ["PROJECT"],
    }
    rate = VoiceExtras().speaking_rate
    with httpx.Client(timeout=30, headers=headers) as client:
        for count, (language, text) in enumerate(todo, 1):
            voice = voice_persona(Language(language), AssistantVoice.MALE)
            response = client.post(
                ENDPOINT,
                json={
                    "input": {"text": for_speech(text)},
                    "voice": {"languageCode": voice.tts_locale, "name": voice.tts_voice},
                    "audioConfig": {"audioEncoding": "MP3", "speakingRate": rate},
                },
            )
            response.raise_for_status()
            audio = as_mono_mp3(base64.b64decode(response.json()["audioContent"], validate=True))
            target = OUT / clip_name(language, text)
            temp = target.with_suffix(".part")
            temp.write_bytes(audio)
            temp.replace(target)
            if count <= len(ACKNOWLEDGEMENTS) * 3 or count % 25 == 0 or count == len(todo):
                print(f"Recorded {count}/{len(todo)}", flush=True)


def write_index(texts: dict[str, dict[str, None]]) -> None:
    index = OUT / "index.json"
    previous = json.loads(index.read_text(encoding="utf-8")) if index.exists() else {}
    clips = {language: entries.copy() for language, entries in previous.get("clips", {}).items()}
    for language, answers in texts.items():
        known = clips.setdefault(language, {})
        for text in answers:
            name = clip_name(language, text)
            if (OUT / name).is_file():
                known[text] = name
    acknowledgements = {
        language: [clips[language][text] for text in phrases if text in clips[language]]
        for language, phrases in ACKNOWLEDGEMENTS.items()
    }
    updated = {"version": 1, **previous, "clips": clips}
    if any(acknowledgements.values()):
        updated["acknowledgements"] = acknowledgements
    if updated != previous:
        temp = index.with_suffix(".part")
        temp.write_text(
            json.dumps(updated, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
        )
        temp.replace(index)
    print({language: len(entries) for language, entries in clips.items()})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("languages", nargs="*", metavar="LANGUAGE")
    parser.add_argument("--max-new-clips", type=int, default=MAX_NEW)
    args = parser.parse_args()
    if set(args.languages) - COLUMNS.keys() or not 1 <= args.max_new_clips <= MAX_NEW:
        parser.error("Use languages ur, pa, en and a clip limit between 1 and 2,500.")
    sys.path.insert(0, os.environ.get("HAQMERA_BACKEND", str(BACKEND)))
    OUT.mkdir(parents=True, exist_ok=True)
    texts = catalogue()
    try:
        record(args.languages or list(COLUMNS), texts, args.max_new_clips)
    finally:
        write_index(texts)


if __name__ == "__main__":
    main()
