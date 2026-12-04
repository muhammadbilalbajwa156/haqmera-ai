# HaqMera AI — orchestration architecture

HaqMera's backend uses deterministic workflows and consults Gemini for language understanding, receipt extraction
and optional Live speech. Code validates results, checks permissions, calculates amounts, and applies approved
changes. A natural-language turn that needs the router uses one logical classification. Each provider transport
attempt counts towards the request budget, with one transient retry allowed by default. Explicit assistant actions
take a deterministic route with zero model attempts.

## Request flow

```mermaid
flowchart LR
    Worker["Worker"] --> App["Expo app"]
    App --> Proxy["Same-origin HTTP / WebSocket proxy"]
    Proxy --> API["FastAPI · request boundary"]
    App --> Auth["Firebase Authentication"]
    Auth -. ID token .-> API
    API --> Core["HaqMeraCore · router, planner and policy"]
    Core --> Personal["PersonalAssistantAgent"]
    Core --> Rights["RightsResolutionAgent"]
    Core --> Tools["Validated tools and backend workflows"]
    Personal --> Tools
    Rights --> Tools
    Tools --> Data["Firestore · private Cloud Storage"]
    Tools --> Registry["Bundled legal and office registries"]
    Tools --> Gemini["Gemini · Vertex AI"]
    Tools --> Maps["Optional Google Maps Platform"]
    Core -. structured classification .-> Gemini
    API --> Voice["Turn-based speech and Live bridge"]
    Voice --> Speech["Cloud Speech-to-Text · Text-to-Speech"]
    Voice --> Gemini
    Voice --> Core
```

`HaqMeraCore` contains the router and invokes the two registered specialists through Google ADK. The root
can handle clarification and unsupported requests itself. The FastAPI voice and dedicated workflow endpoints can
also call backend services directly. [Agent registry](AGENT_REGISTRY.md) · [Frontend integration](FRONTEND_INTEGRATION.md)

```
Worker (voice transcript / text / button)          Frontend (Expo app)
        │  Firebase ID token                                   │
        ▼                                                      ▼
FastAPI  /api/v1/agent/message ──► RequestBoundary middleware: request ID, body limit, rate limit, auth → Principal
        │                                                     (user_id ONLY from the verified token)
        ▼
RequestExecutionContext  — hard budget: model calls, tool calls, USD cost, deadline (enforced in code)
        │
        ▼
HaqMeraCore (backend/haqmera/core/orchestrator.py)
   1 normalise input           2 resolve language + script (confirmed preference > client > detected > Urdu)
   3 load permitted context    4 ROUTE:
        ├─ clear emergency signal (ur/pa/en, both scripts) ► WORKER_SAFETY, 0 model calls, works with Gemini down
        ├─ explicit UI action ─────────────────────────────► deterministic, 0 model calls
        ├─ language pick / wage form amount / common tracking or referral phrase → deterministic, 0 model calls
        └─ otherwise: one structured Gemini classification (router.v7) → RoutingDecision (Pydantic-validated)
              • invalid output → clarification, never a crash
              • model down + injury words → safety workflow (fail-safe)
   5 plan (compound intents ordered, deduped, capped at four steps, no recursion)
   6 permission check vs agent registration (deterministic policy table)
   7 build TaskEnvelope (bounded objective, untrusted input kept separate, only task-relevant context)
   8 run specialist agent ──► AgentResult (validated agent/intent match, ≤1 proposal per step, schema-checked payload)
   9 proposal requiring approval? ──► PendingConfirmation (single-use, expiring, user+session scoped, locale remembered)
  10 /agent/confirm ──► StateChangeApplier → consent check → idempotent write → follow-ups
  11 localized reply from templates (4 locales)  12 sanitised telemetry (OpenTelemetry + execution record)
```

The state change applier handles mutations proposed through the agent runtime. Explicit language selection can
take effect immediately. Dedicated features such as onboarding and complaint approval have their own
review endpoints. [API contract](API_CONTRACT.md) · [Orchestrator source](../backend/haqmera/core/orchestrator.py)

## Phase 1 specialist agents (historical, 2026-11-29)

This table describes the Phase 1 arrangement. The current runtime uses three agents (`HaqMeraCore`,
`PersonalAssistantAgent` and `RightsResolutionAgent`). Wage management and monitoring use Personal Assistant
skills and deterministic workflows. [Phase 3 brief](PHASE3_BRIEF.md) · [Agent registry](AGENT_REGISTRY.md)

| Agent | Phase 1 status | Model use |
|---|---|---|
| ProfileAgent | **Working**: language/script, UI prefs, occupation, pay basis, rate, hours, location | none (router slots) |
| WageAgent | **Working**: record (confirm-first), history, wage & overtime analysis | 0–1 lightweight call, only if the amount is ambiguous |
| SafetyAgent | **Working**: deterministic emergency guidance (15 police, 1122 rescue), CONTACT_HUMAN | none |
| RightsAgent, EvidenceAgent, ComplaintAgent, NavigationAgent | Registered, typed, return `FEATURE_NOT_IMPLEMENTED` honestly | — |

The current specialists are wrapped as Google ADK `BaseAgent` instances so the root can control invocation and
validate their results. Policy, budgets and state transitions run in backend code. [ADK adapter](../backend/haqmera/agents/adk.py)

## Languages

Replies use **native Urdu, Roman Urdu, Shahmukhi Punjabi, or English**. Workers can enter
Roman Punjabi and receive Shahmukhi replies. `Language` (ur/pa/en) and `Script` (native/roman) are separate fields.
Code normalizes Punjabi replies to `script=native` and computes RTL for Shahmukhi and native Urdu. Pakistani
number words and formats are parsed deterministically, including Roman spellings and Eastern Arabic digits.

## Model usage

- The default router uses `gemini-3.5-flash-lite` with minimal thinking and JSON-schema output. The active prompt
  is `router.v7`. The Phase 1 comparison on 2026-11-29 used `router.v2` to compare Flash-Lite and
  `gemini-3.8-flash`. The subsequent Phase 1 release results used `router.v3`, and `router.v6` has no recorded
  live measurement. Later results include the archived `router.v7` evaluations and the December 2 production
  audit. [Model configuration](MODEL_CONFIGURATION.md) · [Test report](TESTING.md) · [Audit](AUDIT_PHASES_1-7.md)
- Deterministic actions and wage calculations use zero provider attempts.
- Static instructions precede separately serialized data. The runtime bounds consent-gated history, transport
  attempts and request spend.

## Data & security

- Worker records use the Firestore layout `users/{uid}/...`. Reads and writes of these records are scoped to the
  verified worker identity.
- Wage writes are idempotent on (uid, idempotency key) and enforced atomically in storage. Confirmations are
  resolved in a transaction for single use.
- Consent per data category (`store_wage_records`, …) checked in the applier **and** atomically in storage.
- Logs/telemetry carry no message text, names, phone/CNIC numbers or locations (redaction filter + tests).
- Production refuses to start with local storage, dev auth or dev endpoints. Private evidence and reports use
  the object store. Daily limits on paid requests, voice requests and Live sessions reset at Pakistan midnight.
  [Daily limits](SECURITY.md#per-user-daily-limits-added-2026-12-02)

[Security](SECURITY.md) · [API contract](API_CONTRACT.md) · [Agent registry](AGENT_REGISTRY.md) ·
[Model configuration](MODEL_CONFIGURATION.md) · [Cloud usage](CLOUD_USAGE.md) · [Evaluation](EVALUATION.md)

## Phase 4/5 rights and resolution (2026-11-30)

HaqMeraCore, PersonalAssistantAgent and RightsResolutionAgent are the three runtime agents. The dedicated rights ask route enters HaqMeraCore with a fixed rights intent and checks safety before it delegates. RightsResolutionAgent scopes employment and wage data by consent, retrieves applicable verified provisions from the bundled legal registry, and can call Gemini once for sourced phrasing. The validator checks cited source and provision IDs against retrieval. Missing verification produces localized general guidance. Protection triage and employment checks use deterministic code.

```text
Bearer-authenticated FastAPI request → verified Principal → owned records and consent
  Rights ask → HaqMeraCore → RightsResolutionAgent → legal registry → optional Gemini → validated claims
  Wages and employment → versioned terms + diary and wage records → Decimal ledger → assessment
  Receipt → private object store and vault → one Gemini extraction → proposed fields → worker review
  Ledger + terms + reviewed evidence + verified legal sources → investigation
  Investigation → complaint versions → worker approves current version and digest → case
  Approved complaint → Urdu/English PDF → worker reports external action → case timeline
  Owned store → in-app reminders, JSON/ZIP export and deletion
```

Contract generation, reviews, investigation, complaint lifecycle, handoff recording, case tracking and PDF rendering use zero calls. The model sees separately delimited input and has no write access. A wage discrepancy is calculated from the agreement and worker records. Reviewed extractions retain their document provenance. The API records portal actions and explicit worker reports of submission and reference. Case internal status and worker-reported external status are independent.

Local and Firestore adapters share the transactional Phase 4/5 store. Private bytes use the object-store interface. PDF attachments use embedded fonts and HarfBuzz shaping. Urdu and English are document languages. Screen explanations also support Roman Urdu and Shahmukhi Punjabi. The local demo exercises the real services, registry and renderer with a recorded Gemini SDK response and local object storage. [Demo](DEMO_PHASE45.md)

## Voice, referrals and optional services

- Turn-based voice sends audio or device transcripts through the assistant runtime. The backend supplies a
  localized readback and uses a voice-specific confirmation route for voice proposals. [Turn-based voice](VOICE.md)
- The authenticated Gemini Live bridge validates named tools and calls scoped Core or backend workflows. It holds
  model audio for a bounded interval while the output gate checks the provider transcript against tool facts.
  Detected violations trigger a localized fallback. Late transcripts and lexical detection limit coverage.
  [Live voice protocol and safety gate](VOICE_LIVE.md#output-safety-gate-o01)
- Help nearby starts with verified government office records. Optional Maps services add place lookup or
  estimated driving distances when configured. The worker explicitly shares location for distance estimates.
  [Places](PLACES.md)
- Optional integrations add Vertex AI Search for the legal library, scheduled jobs for reminders and monitoring,
  and Firebase Cloud Messaging for push. The setup wizard checks provider connectivity and the admin console
  exposes feature switches for an installation. [Deployment](DEPLOY.md#optional-services-and-operation) ·
  [Setup wizard](SETUP_WIZARD.md)
