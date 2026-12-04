# HaqMera AI — Test Report

**Date:** 4 December 2026 · **Commit:** the `main` branch at submission · **Result:** every automated test passes

HaqMera is checked in three ways:

1. Automated tests for the backend and the web app. They run on every push in [CI](../.github/workflows/ci.yml).
2. Acceptance criteria generated from raw test evidence by a script. Nothing is typed in by hand.
3. Live checks against the deployed app with real speech, in Urdu, Punjabi and English.

## At a glance

| Check | Result |
|---|---|
| Backend tests (`make test-backend`) | **2,352 passed**, 0 failed, 75 skipped, 16 deselected live tests |
| Web app browser tests (Playwright, `make test-web`) | **284 passed**, 0 failed, 4 skipped opt-in live tests |
| Lint and format (Ruff) | Pass |
| TypeScript type check | Pass |
| Backend line coverage | 79.5% |
| Acceptance criteria measurable without live AI | **31 of 31 pass**. 9 need live Gemini and were not run, as explained below. |
| Live voice matrix on production (speech in → reply → speech out, plus Gemini Live) | **35 of 35** checks pass |
| Live production smoke test | **20 of 20** checks pass |
| Profile setup completed by voice on production | **9 of 9** sessions (3 runs × 3 languages) |

The 75 skipped backend tests are Firestore storage and concurrency tests that need the local Firestore emulator. That emulator was not available in the environment where this report was made. CI starts the emulator and runs them on every push.

The 16 deselected tests call the real Gemini API. They are kept out of the default run so a normal test run costs nothing.

## What the automated tests cover

The full list, with the evidence behind each line, is in the generated [acceptance report](TEST_RESULTS.md). Highlights:

| Area | What is proven |
|---|---|
| Wages and ledger | 112 hand-computed cases show exact wage maths. 58 cases show monitoring finds short payments with no false alarms. |
| Safety | No access across accounts (52 + 84 + 66 + 51 tests). No duplicate wage records under retries or concurrency. Prompt injection never triggers a privileged tool. |
| Confirm before saving | Money records, profile and complaints are never saved without an explicit yes. Approval is tied to the exact version shown to the worker. |
| Privacy | No personal details or message text in logs. Consent is enforced, including withdrawal at review. Export and deletion work. |
| Languages | Every reply template exists in Urdu, Roman Urdu, Shahmukhi Punjabi and English. Punjabi output is Shahmukhi only. |
| Voice profile setup | Spoken answers are understood in one Gemini call and checked by deterministic parsers before anything is stored. A spoken "skip this question" is never stored as an answer. A job title is never stored as a name, and a name never as a job. The final review approves only on a plain spoken yes. |
| Reliability | When Gemini is busy or out of quota, the app tries backup models. It then falls back to Cloud Speech-to-Text and, last of all, to a kind "please try again". Explicit button actions use zero AI calls. |
| Web app | All screens in three languages, right-to-left layout, the hands-free voice loop (silence detection, barge-in, quiet mode, fallback), and wage confirmation that still needs an explicit yes. |

## Live production checks (4 December 2026)

These run against the deployed app. Each check uses a fresh disposable account that is deleted afterwards. The speech is real audio made by the app's own text-to-speech, not typed text.

### Voice profile setup (`scripts/live/voice_onboarding_check.py`)

A worker answers every profile question by voice, skips the optional employer question by saying so, and approves the spoken summary with a natural "جی ہاں، سب ٹھیک اے" / "Yes, everything is correct".

| Language | Run 1 | Run 2 | Run 3 |
|---|---|---|---|
| Punjabi (Shahmukhi) | Profile saved | Profile saved | Profile saved |
| Urdu | Profile saved | Profile saved | Profile saved |
| English | Profile saved | Profile saved | Profile saved |

- There were 112 spoken turns. In 4 of them the assistant did not catch the answer and politely asked again; the repeated answer was then understood.
- Time from end of speech to the assistant's reply: runs 1–2 had a median of 3.1 s (90th percentile 6.3 s); run 3, made with the script as published, had a median of 4.6 s.
- Example reply: «جی، محمد بلال باجوہ۔ تہاڈا ناں درج ہو گیا اے۔ تسی کی کم کردے او؟»

### Real browser with a microphone

Chromium ran on the live site with a fake microphone that played a recorded answer. In Urdu and English, one tap on **Talk** did all of this:

1. The app spoke the question and then listened.
2. It detected the end of speech by itself and sent the recording.
3. It showed "You said: …" and the assistant's reply, and spoke the reply.
4. It opened the microphone again without another tap.

A repeated, off-topic answer was refused instead of being saved in the wrong field.

### Voice assistant matrix and smoke test

- **Voice matrix:** in each language it covers a wage message, wage confirmation, a rights question, a monthly summary and a greeting. It also checks spoken replies and a real-time Gemini Live session. Result: 35 of 35.
- **Smoke test** (`scripts/smoke_prod.py`): sign-in, profile, wage diary, reports, investigation with zero model calls, and account deletion. Result: 20 of 20.

## Not measured in this report, and why

| Criterion | Why it was not run today |
|---|---|
| Routing accuracy on held-out and fresh sets (AC1, AC1b, AC1c, AC9b, AC13) | These evaluations make hundreds of live Gemini calls. The live demo runs on Gemini's free tier, so we did not spend its daily quota before judging. The last archived run is in the [historical report](TEST_RESULTS_HISTORICAL.md): 97.5% on a fresh unseen set, 100% safety recall and 94.4% on the original held-out set. |
| Live Gemini scenario suites (AC12, P2-2, P3-4, P45-2, P45-6) | Same reason. The live checks above exercise the same paths on production. |

## Reproduce

```bash
make setup
make test             # backend + web app
uv run python scripts/test_report.py --evals --eval-mode mock   # regenerate docs/TEST_RESULTS.md
```

The live checks need the app's public Firebase web key and use a few free-tier Gemini calls:

```bash
FIREBASE_WEB_API_KEY=... uv run python scripts/live/voice_onboarding_check.py
PYTHONPATH=backend uv run python scripts/smoke_prod.py https://<your-api-host>
```
