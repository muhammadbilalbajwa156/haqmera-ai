# HaqMera runtime agents

HaqMera has exactly three runtime agents. `HaqMeraCore` is the root. `PersonalAssistantAgent` and `RightsResolutionAgent` are the two specialists returned by `GET /api/v1/agent/capabilities`. The profile and wage classes are skills executed under `PersonalAssistantAgent` and share its result attribution. Greeting, tour, onboarding and speech endpoints also use backend services directly.

| Runtime agent | Role | Model and tool policy |
| --- | --- | --- |
| `HaqMeraCore` | Normalizes input, resolves locale, routes, plans, checks permissions, delegates and assembles the reply. Handles `CLARIFICATION_REQUIRED` and `UNSUPPORTED_REQUEST` itself. | Zero model calls for deterministic routes. Otherwise normally one structured router call, within request budgets. |
| `PersonalAssistantAgent` | Language, profile, onboarding, wages, HaqDiary, tour, help and emergency guidance. | Registered as `lightweight` and `model_assisted`, with at most one specialist model call when a wage amount needs extra parsing. Its 15-second specialist limit is capped by the remaining request deadline. Wage reads can use `list_wage_entries` and `wage_calculator`. |
| `RightsResolutionAgent` | Labour rights, employment contracts, evidence, complaints, support centres and navigation. | Registered as `reasoning` and `model_assisted` with a 15-second specialist limit. Only a sourced rights question can use its one model call. |

## Routing, permissions and writes

The message endpoint checks the authenticated user's session before invoking the root. The core checks immediate-danger and ongoing-coercion phrases, explicit UI actions, bare language picks, amounts entered into an open wage form, and common tracking and referral requests for deterministic routing. Emergency signals take priority, including over an explicit action. Natural-language messages outside those paths can use one structured `router.v7` call. Messages that put a danger phrase in the past can use the router when available. An uncertain or failed safety classification can fall back to emergency guidance.

The planner removes duplicates and caps plans at four steps. It orders a wage record before wage reads in a compound plan. The root builds a bounded `TaskEnvelope`, keeps user input separate from instructions and validates the specialist's `AgentResult` before acting on it. The root invokes each registered specialist through the Google ADK custom agent lifecycle with an ephemeral invocation context. User records and consented conversation history live in HaqMera storage. [ADK custom agents](https://adk.dev/agents/custom-agents/)

The verified principal supplies identity. The Personal Assistant registration requires `profile:read`. Intent policy also checks `profile:write` for language, onboarding and profile intents, `wages:write` for wage capture, and `wages:read` for history and analysis. Analysis uses scoped employment context. The root limits wage reads and HaqDiary actions to their registered tools. Case tracking requires `cases:read` and extraction review requires `evidence:read`. The root gives each rights intent its registered read tools. Its workflow actions point the worker to a screen or review step. The agent holds no external-submission permission.

Agents propose changes. The runtime applier validates and writes approved proposals, with consent checks for sensitive fields. An explicit language-choice action applies immediately to the Phase 1 profile. A conversational language choice or profile edit can require review. Dedicated Phase 2 preferences writes also sync the Phase 1 profile. The message flow returns at most one pending confirmation per response. A confirmation is user- and session-scoped, expiring and single-use, and applies through `POST /api/v1/agent/confirm`. The dedicated onboarding workflow uses its own review endpoint.

## Personal Assistant skills

| Intents | Implemented workflow |
| --- | --- |
| `LANGUAGE_SELECTION`, `PROFILE_UPDATE` | Validate profile changes and declarative UI preferences. An explicit `PROFILE_UPDATE` action with `action_payload.operation: "read"` returns scoped profile data. Use the Phase 2 preferences and employment endpoints for those settings screens. |
| `ONBOARDING` | Returns `open_onboarding`. The dedicated endpoints own the guided questions, draft, review and consent. |
| `DAILY_WAGE_RECORD` | Parse and validate PKR amount, date and optional hours, then propose a wage record. A button action with no amount opens a wage form on the session. A bare amount while it is open bypasses the model. The form marker expires with `CONFIRMATION_TTL_SECONDS`. |
| `WAGE_HISTORY`, `WAGE_ANALYSIS`, `OVERTIME_ANALYSIS` | Read up to 100 confirmed entries per execution, flag the limit, and calculate with Decimal. Analysis uses the worker's recorded agreement and can report missing data. |
| `ATTENDANCE_RECORD` | Prepare a confirmed diary record for work, overtime, absence, holiday, payment, advance or deduction. The structured app action accepts a `DiaryRecordInput` in `action_payload.record` or directly in `action_payload`. A single job is selected automatically. When several jobs exist, the worker can pick from the returned jobs or name one that matches exactly. |
| `ALERTS_REVIEW` | Read active alerts for the worker and return localized details and actions. |
| `REMINDER_SETUP` | Prepare a confirmed reminder from a grounded schedule or a structured `ReminderCreate` action payload. |
| `REPORT_REQUEST` | Return `open_reports` and the matching report endpoint when a kind is known. A complete job and period produce a prefilled `report_request` for the app. |
| `APP_TOUR`, `GENERAL_HELP` | Return localized text and known frontend actions. The tour service supplies the steps and persists progress. |
| `WORKER_SAFETY` | Gives template-based emergency guidance and returns `next_action: "contact_human"` with police `15` and rescue `1122` where available. [Lahore Police emergency directory](https://lahorepolice.punjab.gov.pk/emergency-help-directory) |

Wage parsing supports local numerals and expressions where recognized. If a natural-language amount candidate remains ambiguous after routing and deterministic parsing, the wage skill can make one lightweight structured call, subject to the remaining budget. Explicit actions allocate zero specialist model calls. Direct wage writes also run without a model and require wage consent and an idempotency key. For a conversational proposal, confirmation applies the wage once and then runs any deferred wage reads for the saved date.

Wage comparison uses the primary job's mirrored agreement. Weekly pay can be converted to a daily rate when the worker supplied days off and there is at least one working day. Monthly comparison needs a working-day count. Overtime calculations use recorded hours and the agreed multiplier where present. Piece-rate comparison returns unavailable. Wages use the Pakistan calendar date for “today.”

Greeting reads confirmed wage records and pending confirmations to produce template-based facts and action suggestions with zero model calls. Tour text and controls are deterministic. Optional playback uses Cloud Text-to-Speech. Current onboarding starts or resumes a per-user draft and parses buttons and readable answers in code. Eligible unreadable free text can take at most one lightweight extraction call per answer and up to eight accounted calls per draft. Extracted fields pass through the same parsers before entering the draft. The user reviews and approves before the confirmed profile and primary job are written.

Urdu is the default. The root uses confirmed profile language and script, then explicit client hints, detection and defaults. Outputs are native Urdu, Roman Urdu, native Shahmukhi Punjabi and English. Roman Urdu and Roman Punjabi can be input. Punjabi speech is experimental. Consent and request-level model, tool, cost and deadline limits are enforced by the runtime.

## HaqDiary records and automation

HaqDiary speech and text use router slots, deterministic number and date parsing, and a localized read-back. The router keeps missing fields empty and the diary skill asks for them. A Phase 1 wage form or legacy ordinary wage turn still uses a `WageEntry`. A compound diary turn reporting work and payment creates one `DIARY_RECORD_CREATE` confirmation with a `work_day` and one `payment` for the same job. The ledger reads attendance from the first record and pay from the second. No `WageEntry` is also written for that payment. The frozen store interface commits diary records individually.

Pending diary confirmation IDs are stable across transport retries for the same worker, session and canonical payload. Both records get distinct idempotency keys. A resolved confirmation remains single-use. Confirmation rechecks wage consent and job ownership, links applicable terms, and runs deterministic monitoring after the diary write.

After onboarding, the first eligible greeting initializes daily record and month-end summary reminders at 8 pm Pakistan time. Schedule claims and notification delivery keys prevent duplicate occurrences. Daily reminders are skipped when a record already exists. Greeting also reads the most important active alert, the next agreed payday when present, and current-month outstanding pay for the selected job when the ledger is complete. It includes the IDs used for these facts.

Payment evidence extraction uses one lightweight Gemini call with a structured proposal for the worker to verify. It accepts a receipt, image or PDF through the evidence API. Confirmation and storage are separate from extraction.

Run synthetic diary scenarios with `PYTHONPATH=backend uv run python -m evaluations.phase3.run_diary_nl_eval --mode mock`. Use `--mode live` with a configured Gemini provider. The report includes per-case checks, calls, measured latency and estimated cost where usage was available.

## Rights & Resolution

| Intent | Worker flow |
| --- | --- |
| `LABOUR_RIGHTS` | Retrieve verified provisions for the worker's jurisdiction and federal sources. Return cited guidance, applicable source metadata and a legal-aid disclaimer. If no verified provisions match, return general guidance without a specialist model call. |
| `EMPLOYMENT_CONTRACT` | Ask for missing draft fields. When complete, return a prefilled `POST /contracts/generate` app action requiring the worker to confirm in the app. Contract actions carry the draft fields without writing an agreement. Punjabi replies guide the worker through the Urdu PDF flow. |
| `EVIDENCE_UPLOAD` | Open the evidence vault. |
| `EVIDENCE_ANALYSIS` | Read the worker's proposed fields and direct the worker to review each one. |
| `COMPLAINT_PREPARATION` | Offer investigation, draft generation and review actions. The worker controls every step, including approval and handoff through separate endpoints. |
| `COMPLAINT_TRACKING` | Read the worker's cases and complaints. Keep internal status, recorded external status and its source visible as separate fields. |
| `SUPPORT_CENTRE_SEARCH`, `NAVIGATION` | Return verified referrals for the relevant jurisdiction, with office details if verified. |

Immediate safety and ongoing coercion use the existing `WORKER_SAFETY` response and human referral. All rights app actions go through the same authenticated core and allocate zero model calls. Natural-language rights questions can use one router call and one sourced phrasing call. Common tracking and referral phrases bypass the router. Tracking, referrals, draft collection, complaint preparation and evidence review allocate zero specialist calls.

Personalization uses work details with employment consent and may use a bounded, contractual current-month ledger summary with wage-record consent. The model receives the question, scoped context and retrieved provision text as delimited data. The draft dialog can retain fields in the owned session until the confirmation TTL expires when conversation history is enabled. With history off, app actions carry the fields directly.

The dedicated rights router exposes `POST /api/v1/rights/ask` when mounted by the main application. It accepts the owned `session_id`, a `text` question, optional `source` (`text` or `voice_transcript`), and optional client language and script. It returns the standard agent response with a `RightsAnswer` in `results[].data.answer` for rights questions. The dedicated route skips the router model and still checks urgent safety signals.

Run the offline evaluation with `PYTHONPATH=backend uv run python -m evaluations.phase45.run_rights_eval --mode mock`.

## Gemini Live

The assistant accepts text and device-generated transcripts. Phase 6 also supports streaming audio through an owned session. [Voice protocol](VOICE_LIVE.md)
