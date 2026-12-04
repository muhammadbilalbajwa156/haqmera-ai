"""Live check: complete profile setup by voice in Punjabi, Urdu and English.

Creates a disposable Firebase account per language, turns each scripted answer into real speech
with the app's own text-to-speech, sends the recording to POST /onboarding/voice, approves the
spoken review, then deletes the account. After a "please say again" reply it repeats the answer,
as a worker would.

Usage (from the repository root):
    FIREBASE_WEB_API_KEY=<public web key> uv run python scripts/live/voice_onboarding_check.py
    HAQMERA_API=https://your-host uv run python scripts/live/voice_onboarding_check.py

Needs ffmpeg on PATH. Each turn uses a few free-tier Gemini calls on the target deployment.
"""

from __future__ import annotations

import base64
import os
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

IDENTITY = "https://identitytoolkit.googleapis.com/v1/accounts"
API = os.environ.get("HAQMERA_API", "https://haqmera-preview.vercel.app").rstrip("/") + "/api/v1"
MAX_TURNS = 24

ANSWERS = {
    "pa": [
        "میرا ناں محمد بلال باجوہ اے",
        "میں راج مستری آں",
        "پنجاب وچ",
        "لاہور",
        "دیہاڑی تے کم کردا آں",
        "پچھلے مہینے دی پہلی تاریخ توں",
        "روز دے پندرہ سو روپے",
        "اٹھ گھنٹے",
        "ہر ہفتے",
        "اتوار نوں چھٹی ہوندی اے",
    ],
    "ur": [
        "جی میرا نام محمد بلال باجوہ ہے",
        "میں مستری کا کام کرتا ہوں",
        "پنجاب",
        "لاہور",
        "دیہاڑی پر",
        "پچھلے مہینے کی پہلی تاریخ سے",
        "روزانہ بارہ سو روپے",
        "آٹھ گھنٹے",
        "ہر ہفتے",
        "اتوار کو چھٹی ہوتی ہے",
    ],
    "en": [
        "My name is Muhammad Bilal Bajwa",
        "I work as a mason",
        "Punjab",
        "Lahore",
        "daily wage",
        "since the first of last month",
        "1200 rupees a day",
        "8 hours",
        "every week",
        "Sunday is my day off",
    ],
}
SKIP = {"pa": "ایہہ سوال چھڈ دیو", "ur": "یہ سوال چھوڑ دیں", "en": "skip this question"}
YES = {"pa": "جی ہاں، سب ٹھیک اے", "ur": "جی ہاں، سب درست ہے", "en": "Yes, everything is correct"}
CONSENTS = {"store_profile_details": True, "store_employment_details": True}


def etag(response: httpx.Response) -> str:
    # Vercel compression turns the draft revision into a weak ETag; the API expects the strong form.
    return (response.headers.get("ETag") or "").removeprefix("W/")


def to_webm(mp3: bytes) -> bytes:
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "a.mp3"), Path(folder, "a.webm")
        source.write_bytes(mp3)
        command = ["ffmpeg", "-loglevel", "error", "-i", str(source), "-c:a", "libopus", "-b:a", "32k", str(target)]
        subprocess.run(command, check=True)  # noqa: S603 - fixed argument list, no shell
        return target.read_bytes()


def run_language(client: httpx.Client, key: str, language: str, latencies: list[float]) -> tuple[bool, int, int]:
    account = client.post(
        f"{IDENTITY}:signUp",
        params={"key": key},
        json={
            "email": f"e2e-{uuid.uuid4().hex[:8]}@haqmera.invalid",
            "password": "Pw-" + uuid.uuid4().hex,
            "returnSecureToken": True,
        },
    ).json()
    auth = {"Authorization": "Bearer " + account["idToken"]}
    turns = errors = 0
    try:
        client.patch(f"{API}/preferences", headers=auth, json={"language": language})
        session = client.post(f"{API}/voice/session", headers=auth, json={"language": language}).json()
        session_id = session["data"]["session_id"]
        response = client.post(f"{API}/onboarding/start", headers=auth, json={"language": language})
        revision = etag(response)
        turn = response.json()["data"]
        print(f"\n[{language}] {turn['speak_text'][:100]}")
        queue = list(ANSWERS[language])
        for _ in range(MAX_TURNS):
            reviewing = turn["status"] == "awaiting_confirmation"
            said = YES[language] if reviewing else (queue[0] if queue else SKIP[language])
            speech = client.post(
                f"{API}/voice/synthesize",
                headers=auth,
                json={"session_id": session_id, "text": said, "allow_experimental": True},
            ).json()
            audio = to_webm(base64.b64decode(speech["data"]["audio"]["audio_base64"]))
            started = time.monotonic()
            response = client.post(
                f"{API}/onboarding/voice",
                headers={**auth, "If-Match": revision},
                files={"audio": ("answer.webm", audio, "audio/webm")},
            )
            latencies.append(time.monotonic() - started)
            body = response.json()
            if not body.get("ok"):
                print(f"  request failed: {response.status_code} {body.get('error')}")
                return False, turns, errors
            revision, turn = etag(response), body["data"]
            turns += 1
            errors += bool(turn.get("error"))
            print(f"  {latencies[-1]:4.1f}s heard={turn.get('heard')!r} error={turn.get('error')!r}")
            if not turn.get("error") and queue and said == queue[0]:
                queue.pop(0)
            if turn.get("review_decision") == "approve":
                confirm = client.post(
                    f"{API}/onboarding/confirm",
                    headers={**auth, "If-Match": revision},
                    json={"approved": True, "consents": CONSENTS},
                )
                saved = confirm.status_code == 200 and confirm.json().get("ok")
                reply = (confirm.json().get("data") or {}).get("speak_text", "")
                print(f"  confirm {confirm.status_code}: {reply[:90]}")
                return bool(saved), turns, errors
        return False, turns, errors
    finally:
        client.request("DELETE", f"{API}/account", headers=auth, json={"confirmation": "DELETE MY ACCOUNT"})


def main() -> int:
    key = os.environ.get("FIREBASE_WEB_API_KEY")
    if not key:
        print("Set FIREBASE_WEB_API_KEY to the app's public Firebase web key.")
        return 2
    latencies: list[float] = []
    results = {}
    with httpx.Client(timeout=90) as client:
        for language in ANSWERS:
            results[language] = run_language(client, key, language, latencies)
    print()
    for language, (saved, turns, errors) in results.items():
        print(f"{language}: {'profile saved' if saved else 'NOT saved'} · {turns} turns · {errors} asked again")
    if latencies:
        print(f"reply time: median {statistics.median(latencies):.1f}s, max {max(latencies):.1f}s")
    return 0 if all(saved for saved, _, _ in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
