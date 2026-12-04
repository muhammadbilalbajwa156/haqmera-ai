# HaqMera AI — Phase 8 brief: frontend–backend integration

Received from the owner on 2026-12-02. Phase 8 starts only after Phases 1–7 pass the backend audit (`docs/AUDIT_PHASES_1-7.md`). This file keeps the owner's requirements in condensed form. Each section number matches the owner's prompt.

## 1. Repository audit (mandatory first step)
- Inspect the frontend and backend repositories.
- Verify the real status of Phases 1–7. Do not assume a phase is done because its prompt was run.
- List screens, routes, components, endpoints, services and data models.
- Find mock functionality and incomplete integrations.
- Review auth, responsive layouts, and the voice, Maps, wage, rights, complaint and case features.
- Produce a **screen-to-API integration matrix**.
- Preserve working implementations and the approved HaqMera visual identity.

## 2. Architecture
- Exactly three production agents: Core Orchestrator, Personal Assistant, Rights & Resolution. Never add a fourth.
- The frontend uses only documented, authenticated APIs through a centralized API client with:
  - environment-based config
  - secure auth and session management
  - typed requests and responses
  - standard errors, loading and retry
  - request cancellation
  - secure uploads
  - real-time updates where supported
- No private keys or service-account credentials in frontend code.

## 3. The 13 screens (no decorative buttons)
1. **Welcome & language.** Urdu welcome. ur/en/pa selection, including speak-to-select. Login and registration. Language persists. First-visit onboarding and tour. Correct RTL.
2. **Onboarding** (Personal Assistant). Collects name, occupation, location, employment type, daily or monthly wage, hours and payment schedule. Supports voice entry, manual edit, validation, saved progress and resume, confirm, tour, and consent and privacy settings. Only necessary data.
3. **Dashboard.** Shows a personalized greeting, today's and this month's received pay, outstanding wages, recent activity, alerts and case updates. Actions:
   - Speak
   - Record today's wage
   - Work Records
   - My Rights
   - File Complaint
   - Find Nearby Help

   The greeting uses real confirmed data and respects voice preferences and quiet mode.
4. **Live AI assistant** (Phase 6). Real-time voice in ur/en/pa with a live transcript. Start, stop, interrupt and mute controls. Text mode, repeat, document upload, connection status and error handling. Every action is a real backend workflow, with no fake success.
5. **HaqDiary & wages** (Phase 3). Daily records, attendance, hours, expected vs received, monthly history and overtime. Partial payments, deductions, underpayment alerts and editing. Voice recording, receipt upload and reports. All figures come from the backend. Duplicate prevention, and confirmation of uncertain information.
6. **Rights & employment** (Phase 4). Personalized rights and verified minimum wage. Hours, overtime and safety guidance. Legal sources and assessments. Contract generation, editing and PDF download. Protection resources. Verified and uncertain information is marked.
7. **Complaint & evidence** (Phases 4–5). Voice complaint description. Evidence upload, review and confirmation of extracted fields. Dispute investigation, wage calculations and legal references. Complaint generation, edit and approval, with PDF download. Official authority information and external handoff. Nothing is sent or disclosed without explicit approval.
8. **My Cases** (Phase 5). Active and resolved cases. The internal reference, plus the official reference where one exists. Complaint details, timeline, evidence, follow-up reminders, notes and resolution. Never invent official progress.
9. **HaqMera Maps** (Phase 7). Interactive Google Map. Labour offices, legal aid and worker organisations. Search, category filters and destination details. Verified contacts, directions and an "open in Google Maps" link. Voice and manual destination search. Respects location permission.
10. **Profile & settings.** Personal and employment info, language, assistant voice, auto-greeting, accessibility, privacy and quiet mode. Edit, change language, replay the tour, export data, delete data and log out. Settings persist.
11. **Login & registration.** Secure registration and login. Phone or email verification per the provider. Google sign-in where configured, and password recovery. Session persistence and logout. Auth errors handled, and protected routes.
12. **Notifications & alerts.** Underpayment, salary reminders, complaint updates, case follow-ups, missing evidence and employment notices. Mark read, dismiss, view details and deep links. Language-aware, with quiet mode and preferences. No duplicates.
13. **Agent Observatory** (admin or judges only). For the three agents: availability, request counts, tool history, model usage, tokens, estimated cost, latency, success and failure rates, and recent errors. Real metrics only. No secrets, no unnecessary personal data, and no other users' evidence or conversations.

## 4–11. Navigation, design, data, state, files, real time, performance, security
- **Navigation:** primary tabs Home, Diary, Speak, Cases, Maps. Deep links and protected routes. No dead ends.
- **Design:** keep the approved HaqMera design. Mobile-first with large touch targets. Correct RTL for Urdu and Shahmukhi. Same structure in every language.
- **Data:** real data only, with clear unavailable and retry states. Never invent earnings, laws, case updates, locations or evidence.
- **State:**
  - Consistent auth.
  - Settings persist.
  - Wage, complaint, evidence and notification changes refresh their dependent screens.
  - Logout clears protected state.
  - Optimistic updates only with rollback.
- **Files:** upload progress, validation, cancel and retry, previews, and secure downloads. No public permanent URLs for evidence.
- **Real time:** use the existing technology, with polling or refresh fallbacks.
- **Performance:** lazy loading, code splitting, request deduplication, pagination and network recovery. Never imply an offline save without a durable queue.
- **Security:**
  - Backend authorization is the boundary, never frontend hiding.
  - Ownership checks and admin-only observability.
  - Consent-aware microphone and location access.
  - No secrets or sensitive data in frontend logs.

## 12–15. Testing, acceptance, report
- **At least 150 meaningful automated scenarios** across frontend, integration and workflows, plus browser-level journeys. They cover:
  - auth, onboarding, dashboard and voice
  - wages, rights and complaints
  - cases, maps, settings, notifications and security
- **End-to-end acceptance:** new worker → language → register and onboard → tour → dashboard → voice wage → review → monthly earnings → rights question with legal references → evidence upload → extraction review → investigation → complaint generate, review and approve → PDF → verified authority → official portal → record the official reference → track the case → notifications → settings and privacy. All on real backend functionality.
- **Final report:**
  - audit findings and the Phase 1–7 status
  - the screen-to-API matrix, with screens marked full or partial
  - APIs connected and placeholders removed
  - files changed, state, mobile and accessibility work
  - security findings
  - real test and build results, limitations, and run instructions
