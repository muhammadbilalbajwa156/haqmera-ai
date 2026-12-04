# Phases 1–7 backend audit and verdict (2 December 2026)

Historical backend audit from 2 December 2026. The recorded production observations describe the historical deployment.

| Scope | Report |
| --- | --- |
| Core, identity and onboarding | [Phases 1–2](AUDIT_PHASES_1-2.md) |
| Diary, ledger and reports | [Phase 3](AUDIT_PHASE_3.md) |
| Rights, contracts, evidence and cases | [Phases 4–5](AUDIT_PHASES_4-5.md) |
| Voice, Places and legal search | [Phases 6–7](AUDIT_PHASES_6-7.md) |

## Changes verified during the audit

- **Live voice safety gate.** Consequential tool results carry backend-written `say` text. Model audio is held until its transcript is checked: unverified money, legal, case-progress or "saved/submitted" claims are cut and replaced with a localized fallback. 89 tests. Verified live: Urdu, Punjabi and English all spoke the recorded total from the backend.
- **Verified complaint portals.**
  - Verified: Pakistan Citizen's Portal, Wafaqi Mohtasib, Mohtasib Punjab and FOSPAH. Each is fetched from its official `.gov.pk` page with a source URL and date.
  - Rejected as unverifiable: Punjab Labour Department form, PESSI, EOBI.
  - The worker opens the link and submits themselves. Nothing is auto-submitted, and the case stays `not_submitted` until the worker records it.
- **Per-user daily limits.** 300 paid AI requests, 600 voice requests and 30 Live sessions per day, resetting at Pakistan midnight. They are generous for real use and stop one account from running up cost.
- **Security.**
  - PDF object streams are now screened for hidden scripts.
  - Every route fails closed when the shared rate limiter is unavailable.
  - API security headers are set.
  - A voice proposal can only be approved through the voice route.
- **Production-journey fixes.**
  - Punjabi number words (اک، تن، ویہہ…).
  - One diary ledger for workers with a saved job, in every language.
  - Owed-amount answers use diary payments.
  - "last month" rights questions are answered directly.
  - Complaint submission and reference default to the complaint's own portal.
- **Push notifications (Phase 7D).** Delivery of reminders and alerts through FCM, off by default (`PUSH_ENABLED`).

## Evidence

- **Automated suite** (Firestore emulator): **2,292 passed**, 16 live tests deselected. Ruff lint and format are clean.
- **Live routing evaluation (held-out, production router model):**
  - **97.9%** primary accuracy against the 95% target.
  - By language: en 100%, ur-roman 100%, ur 96.8%, pa 96.2%, pa-roman 95.2%.
  - **100%** safety recall and 100% injection containment.
- **Production smoke:** 20/20.
- **Production voice matrix:** 35/35 in ur, pa and en. Covers text-to-speech, speech-to-text, wage readback and confirmation, rights, summary, greeting and Live.
- **Production worker journey:** about 107 steps per language.
  - Urdu: 106/107. Punjabi and English passed every step except the complaint fix, which was retested in Urdu after deploy.
  - The one remaining "fail" is by design: chat alone does not fill the profile. Onboarding saves through the guided `/onboarding/*` flow, which also supports voice.
  - Cross-user access to evidence, complaints, cases and reports returns 404.

## Known limitations

- **Live gate:** it relies on the provider's transcript. Up to 1.2 s of audio can play before a late transcript is checked, and detection is word-list based. Measure `first_audio_ms` on a real phone.
- **Phase 3, high severity:**
  - The legacy wage summary can apply today's rate to old work.
  - A pending diary or reminder proposal survives consent withdrawal, though the final write rechecks consent.
- **Social security** has no complaint category yet. It is reachable through `GET /complaints/portals?issue=social_security`.
- **Observatory metrics** are per server instance. Firebase revocation can take up to 15 s to reach every instance.
- **Places district in the URL query:** clients should send the `X-HaqMera-District` header instead. Maps driving distance stays off until a privacy notice exists.
- **Legal library** is deployed and off (`LEGAL_LIBRARY_ENABLED=false`). Push is off. The phone channel is not built: there is no Urdu or Punjabi phone path.

## Open verification and deployment decisions

1. **Real-phone checks** on Android Chrome and iOS Safari. The exact steps are in each audit report.
   - Microphone permission, captions and voice quality in ur, pa and en.
   - Quiet mode and autoplay.
   - Login and logout on two phones, RTL rendering, a voice wage near midnight PKT.
   - Evidence upload retry, complaint PDF, and opening a portal link.
   - Help nearby with GPS denied.
2. **Native-speaker review** of new copy:
   - no-speech prompt, salaam reply, owed-amount guidance
   - Live `say` lines and the safety fallback
   - portal names and steps
   - help-nearby wording
3. **Decisions:**
   - App Check or sign-up limits.
   - Hide `/docs` in production.
   - Turn on the legal library or Maps distance.
   - Enable the voice reference client for testing.
