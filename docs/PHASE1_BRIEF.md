# Phase 1 architecture goals

HaqMera’s initial backend design established a typed orchestrator, deterministic wage tools and a runtime that confirms sensitive changes before persistence. This historical brief describes scope and acceptance goals at the start of development. See the [current architecture](ARCHITECTURE.md) and [model configuration](MODEL_CONFIGURATION.md) for implementation details.

HaqMera supports Urdu, Pakistani Punjabi (Shahmukhi), and English. Roman Urdu and Roman Punjabi are supported as input scripts. Worker-selected language and script preferences govern localized responses where templates exist.

## Engineering requirements
1. *Zero-model fast path*: explicit UI actions and high-confidence deterministic patterns (e.g. a bare language pick,
   "800" typed into an open wage form) never call a model.
2. *One-call router*: a single structured call returns intents + slots (amount, date, hours) + language + urgency,
   so the WageAgent usually needs no second call. Parse Pakistani numbers deterministically after the model:
   "آٹھ سو", "800", "٨٠٠", "1,200", "1.2k", "baara sau", "dedh hazar" -> Decimal.
3. *Static system prompt first, dynamic data last*, so implicit context caching can apply; keep prompts compact.
4. *Safety short-circuit*: obvious danger keywords (multilingual) escalate to WORKER_SAFETY even if the model is
   down; emergency responses include a human-help next action (Pakistan emergency numbers 15 / 1122 — verify).
5. *Graceful degradation*: if the model is unavailable or credits are exhausted, explicit actions and wage
   recording via the structured API still work; the user gets a clear localized message; confirmed records are never lost.
6. *Localized, short, low-literacy-friendly replies* in the worker's language (Urdu default), via templates for
   deterministic outcomes (no model call needed just to say "saved").

**2. Technology.** Python 3.12, FastAPI + Uvicorn, Google ADK, Google Gen AI SDK, Pydantic, Firebase Admin SDK +
Firestore adapters, OpenTelemetry, Pytest, Ruff, uv, Docker. Maintained, compatible,
pinned and locked versions. Prefer established ADK primitives over custom abstractions. Review licenses, document
third-party deps. Do not install untrusted repos or run arbitrary third-party scripts.

**3. Models.** Preferred: orchestrator gemini-3.8-flash; lightweight gemini-3.5-flash-lite; complex reasoning
gemini-3.8-flash; future live voice "Gemini 3.8 Live" (verified ID required). Preferences, not hard-coded
assumptions. Config via ROUTER_MODEL, LIGHTWEIGHT_MODEL, REASONING_MODEL, LIVE_MODEL, GEMINI_API_KEY,
GOOGLE_CLOUD_PROJECT, GOOGLE_CLOUD_LOCATION, AI_PROVIDER, MAX_MODEL_CALLS_PER_REQUEST, MAX_TOOL_CALLS_PER_REQUEST,
REQUEST_COST_LIMIT_USD. Support Vertex (Cloud-authenticated) and Gemini Developer API via explicit provider config.
Never silently switch provider/account when credits expire; report auth/quota/billing failures clearly. Real model
connectivity diagnostic reporting availability, status, latency, without exposing credentials. Never commit secrets.

**4. Orchestrator (HaqMeraCore) pipeline:** 1 receive authenticated request; 2 normalise input; 3 resolve preferred
language; 4 retrieve permitted user/session context; 5 identify intent, missing info, urgency; 6 build validated
execution plan; 7 check permissions and required confirmations; 8 select specialist agent; 9 generate structured task
envelope; 10 execute agent or deterministic tool; 11 validate response; 12 produce final user-facing answer;
13 persist authorised changes; 14 record sanitised telemetry. Support conversational requests and internal app
events. Model-driven semantic routing for NL intent; deterministic enforcement of permissions, calculations,
execution limits, state transitions. The LLM never has unrestricted authority to modify state.

**5. Intents:** LANGUAGE_SELECTION, ONBOARDING, PROFILE_UPDATE, APP_TOUR, DAILY_WAGE_RECORD, ATTENDANCE_RECORD,
WAGE_HISTORY, WAGE_ANALYSIS, OVERTIME_ANALYSIS, EMPLOYMENT_CONTRACT, LABOUR_RIGHTS, EVIDENCE_UPLOAD,
EVIDENCE_ANALYSIS, COMPLAINT_PREPARATION, COMPLAINT_TRACKING, SUPPORT_CENTRE_SEARCH, NAVIGATION, WORKER_SAFETY,
GENERAL_HELP, CLARIFICATION_REQUIRED, UNSUPPORTED_REQUEST. Compound requests: e.g. report today's wage + ask if
underpaid -> record (with confirmation) then wage analysis. No unnecessary clarification when verified info suffices.
Never fabricate employment details.

**6. Specialist registry:** ProfileAgent, WageAgent, RightsAgent, EvidenceAgent, ComplaintAgent, NavigationAgent,
SafetyAgent. Each registration: capabilities, intents, permissions, I/O schema, model preference, tools, time limit,
execution policy. Router delegates only to registered, permitted agents, using ADK agent-as-tool or structured
delegation so the root keeps control and receives validated results. Real end-to-end: ProfileAgent (collect,
validate, retrieve, update preferences and basic employment info) and WageAgent (interpret spoken/typed wage entry,
validate currency/amount/date, record confirmed entry, compute contractual wage difference deterministically).
Others return FEATURE_NOT_IMPLEMENTED. Never simulate unavailable agents.

**7. Dynamic prompt engine (versioned):** immutable safety instructions + agent responsibilities + relevant user
context + preferred language + current task + allowed tools + expected output schema + limitations + confirmation
requirements. User text, documents, retrieved content and agent output are untrusted data. Prevent prompt injection
from changing permissions, reading other users' data or overriding policy. System instructions separate from data.
Orchestrator writes bounded task instructions; cannot invent privileged tools or grant permissions.

**8. Task envelope / specialist response:** (see `haqmera/schemas/envelope.py`). Typed success, partial,
clarification, permission denied, unsupported, failed. Validate every model routing decision before execution.

**9. Multilingual:** Urdu default. Urdu, English, and Pakistani Punjabi.
Confirmed preference beats detection. Code-switching, mixed Urdu-English, local wage expressions, Pakistani number
formats, occupation terms. Examples: "آج مجھے آٹھ سو روپے دیہاڑی ملی ہے۔", "Aj mujhe 800 rupay milay hain.",
"مینوں اج دیہاڑی گھٹ ملی اے۔", "I worked ten hours today." Structured UI preferences (language, direction, text
size, feature visibility, accessibility mode); never AI-generated frontend code. Regional languages independently
evaluated; mark unreliable ones experimental. Transport-independent interface for future Gemini Live.

**10. Context & memory:** separate categories — profile, language prefs, employment, wage records, active cases,
conversation summary, recent messages, pending confirmations. Retrieve only task-relevant info; bounded history and
compact summaries; never cache private data globally/cross-account. Persistence interface with production Firestore
and explicit local dev/test adapter; never silently use in-memory storage in production.

**11. Security:** auth boundaries, strict user isolation, typed tool permissions, safe storage. Identity only from
verified auth. Confirmation for sensitive changes and external submissions. Never claim a complaint was submitted,
wages recovered or outcomes guaranteed. No invented laws; future rights tools use verified, dated, jurisdiction-
specific sources. No sensitive info / documents / conversation text / keys / location in logs. No unnecessary CNIC.
Immediate danger -> safety workflow + human help. Protect against injection, cross-user access, duplicate writes,
malicious attachments, abusive tool calls.

**12. Cost/performance:** avoid unnecessary model calls; don't invoke every agent; calculations in Python; bounded
context/output; parallelise only independent necessary ops; limited retries with exponential backoff; no recursive
loops; configurable max model/tool calls; timeouts and concurrency limits; cache non-personal reference data. One
model call for simple routing. Deterministic path when intent known from explicit action. Record actual token usage;
dated configurable pricing table; never invent costs/tokens/latency. Hard budgets; handle expired credits / quota
without losing confirmed records.

**13. Observability:** per execution: request/trace ID, agent, intent, model ID, duration, tool names/statuses,
model call count, tokens, estimated cost, error category, final status. OpenTelemetry + structured logs. Activity
summaries only (no chain-of-thought, no sensitive prompts). Restricted dev endpoints for traces and aggregates.

**14. API:** GET /health; GET /ready; POST /api/v1/agent/message; POST /api/v1/agent/confirm;
GET /api/v1/agent/capabilities; POST /api/v1/sessions; GET /api/v1/sessions/{session_id}; GET /api/v1/profile;
PATCH /api/v1/profile; GET /api/v1/wages; POST /api/v1/wages; GET /api/v1/wages/summary; plus authenticated
execution-status and observability endpoints. Optional SSE of safe execution events. OpenAPI spec for frontend.
Stable envelopes, error codes, versioning.

**16. Acceptance:** >=100 labelled routing scenarios (multilingual, compound, ambiguous, unsupported, safety,
prompt-injection), held-out split separate from prompt examples. Targets: >=95% routing on held-out; 100% wage-calculation tests; zero cross-user access; zero duplicate wage writes; zero successful privileged tool calls from injection;
all structured outputs validated before tool execution; graceful API-error and credit-exhaustion handling. Measure
real latency and estimated cost per benchmark category. Real Gemini integration test when credentials exist.
Separate mocked, live and manual results. Never claim targets until measured.

**18. Deliverables:** working code, endpoints, subagent outcomes, docs, OpenAPI, test pass/fail counts, real
benchmarks, security limitations, model connectivity status, env vars, local startup, outstanding work, next steps.
No fabricated tests, integrations, deployments or results. No paid deployments or destructive changes without approval.
