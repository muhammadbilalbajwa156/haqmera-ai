# HaqMera AI — Phase 6 brief: Multilingual Voice Intelligence, Gemini Live & Real-Time Assistant

Historical product requirements for the voice transports.

## Design context at the start of Phase 6
- Audit result (2026-12-01): this repository is **backend only** (no frontend app is checked in). Existing voice pieces:
  `assistant/speech.py` + `POST /assistant/speech` (Cloud Text-to-Speech Chirp 3 HD, Urdu/English verified earlier,
  Punjabi experimental/opt-in), the zero-model returning-user greeting with listening policy (`assistant/greeting.py`,
  `POST /assistant/greeting`), voice transcripts accepted as `source: "voice_transcript"` on `/assistant/message`,
  `for_speech()` normalisation, preferences (quiet mode, autoplay, listening). No speech-to-text, no Gemini Live.
- Frontend: deliver a working **reference web voice client** (static page served by the backend in non-production,
  or under `frontend_reference/`) to prove the end-to-end voice loop, plus integration docs for the real app. Do not
  invent a design system; the real app keeps its approved design.
- Exactly three runtime agents remain (HaqMeraCore, PersonalAssistantAgent, RightsResolutionAgent). Voice is a shared
  transport/intelligence layer: every spoken request flows into the existing orchestrator/tools; actions keep the
  existing confirmation gates, idempotency and deterministic services.
- In cloud deployments, use ADC and keep provider credentials on the server. Live API access goes through a backend proxy.
- Verify every model name/language/format against current official docs and a real call before relying on it; record
  verified facts with dates in docs/VOICE.md.

## Requirements (owner's brief)
1. Repository audit first; don't rebuild or break Phases 1–5.
2. Architecture: three runtime agents only; Core routes; deterministic services for money, DB, confirmations, actions.
3. Languages: Urdu (default), English, Pakistani Punjabi (Shahmukhi); user's selected language; natural speech; Roman
   Urdu expressions; Urdu-English code-switching; preserve employment/financial terms; simple language; change language
   by voice or settings. Never claim Punjabi recognition the provider doesn't support — best verified approach + fallback.
4. Speech-to-text service: recording, recognition (ur, en, pa where supported), mixed language, short/long utterances,
   cancel, interruption, silence detection, noise, network recovery, mic permission. Result: text, language, confidence,
   duration, status, error. Uncertain amount/date/employer → ask to confirm before saving. Never duplicate wage records
   on recognition or network retries.
5. Text-to-speech: Urdu, English, Punjabi where supported; consistent voice; natural speed; pauses; short sentences;
   repeat; stop; mute/unmute; preferences. Short first, "hear more" for detail. On failure show text + retry.
6. Gemini Live: verify current API, models, languages, audio formats, streaming, interruption, tool calling, sessions,
   auth, pricing/limits. Implement real-time audio, streaming responses, user interruption, turn detection, context,
   tool invocation, transcripts, reconnection, termination, voice-to-text fallback. Secure server-side or temporary
   scoped credentials; minimal personal data in model context.
7. Real tasks by voice through existing services: wage recording (transcribe → amount → date → job → prepare →
   read back → confirm → save via deterministic service → confirm only after DB success); rights assistance (route to
   Rights & Resolution, verified sources, essential follow-ups, options in language); complaint assistance (describe,
   review discrepancies, investigate, missing evidence, draft, review, explain approval — never submit without explicit
   approval); case tracking from real backend data, never invented.
8. Returning-user voice briefing: opt-in, quiet mode, permissions, real confirmed records, deterministic summary, speak
   in language, listen briefly if enabled, stop after silence; cache, no Gemini for earnings; no camera/sensors;
   explain mic permission; respect autoplay; visible manual start.
9. Voice-first frontend: large mic, listening/speaking/processing indicators, live transcript, responses, start/stop,
   interrupt, mute, repeat, switch to text, upload document, connection status, permission errors, retry, end; simple,
   accessible, RTL-correct Urdu, mobile-friendly; existing design system.
10. Sessions: authenticated, history where appropriate, language, expiry, reconnection, termination, context limits,
    user-controlled history; no unnecessary raw audio retention (if retained: disclose, consent, deletion); isolation.
11. APIs (reuse existing; don't duplicate): POST /voice/session, /voice/transcribe, /voice/synthesize, /voice/message,
    /voice/interrupt, /voice/end, GET/PATCH /voice/preferences, GET /voice/greeting, POST /voice/confirm-action — auth,
    authorization, validation, structured responses, errors, logging, rate limits.
12. Cost/performance: deterministic tasks, efficient streaming, session limits, token + audio usage tracking, retry
    limits, timeouts, caching, model by task complexity, fallback providers. Track model, tokens, audio duration, cost,
    latency, tool calls, session duration, failures/retries. No Gemini for wage maths, summaries, DB reads, case status,
    simple confirmations, notifications.
13. Errors/fallbacks: mic denied, unsupported browser, offline, audio interruptions, Gemini down, STT/TTS failure,
    unsupported language, invalid transcription, session expiry, tool failure — always a text alternative; never claim
    an action succeeded when the backend failed.
14. ≥100 meaningful automated scenarios (ur/en/pa/mixed/Roman, wrong amounts, dates, confirmation, duplicates,
    interruption, streaming, recovery, permissions, autoplay, quiet mode, greeting, real wage/case data, rights routing,
    complaint approval, auth, isolation, cost tracking, API failures). Mocked vs real integration reported separately.
15. Acceptance: all of the above verified; Phases 1–5 still pass.
16. Final report (existing voice found, features, Google APIs/models, languages + limits, files, APIs, frontend,
    security, tests + real results, real API integration results, cost/performance, env vars, deployment, limitations).
