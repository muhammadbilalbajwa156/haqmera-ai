# Cloud usage and cost controls (Phases 1–5)

See the [deployment guide](DEPLOY.md) for setup and [production operations](PRODUCTION.md) for the smoke test. Historical measurements below are dated examples.

## Core services

| Service | Used for | What costs money |
| --- | --- | --- |
| Vertex AI (Gemini, location `global`) | Phase 1 routing (`gemini-3.5-flash-lite`, minimal thinking); Phase 2 onboarding free-text extraction (lightweight tier) | Input/output tokens. Measured ≈ $0.0008–0.001 per routed message; free-text onboarding cost is measured in [historical test report](TEST_RESULTS_HISTORICAL.md) (most answers need no model call) |
| Cloud Text-to-Speech (Chirp 3 HD) | Spoken briefings, tour and onboarding questions (`POST /assistant/speech`) | Characters: $30 / 1M chars (list price, 2026-11-29) ≈ $0.003–0.004 per briefing. Tour and question audio is cached in-process |
| Cloud Run | API, configurable minimum and maximum instances | vCPU and memory time |
| Cloud Firestore | All worker data (users/{uid}/…) and rate-limit counters (TTL) | Reads/writes/storage. By code inspection: greeting ≈ 4 reads + 1 write; onboarding answer ≈ 2–3 reads + 1 write |
| Identity Platform | Email sign-in and ID tokens | Monthly active users, depending on plan |
| Cloud Build + Artifact Registry | Image builds (`cloudbuild.yaml`) | Build minutes, image storage |
| Cloud Logging / Trace / Monitoring | PII-free JSON logs, traces, uptime check | Ingestion above free tier |

## Evidence and scheduled jobs

| Service | Use | Status |
| --- | --- | --- |
| Cloud Storage `EVIDENCE_BUCKET` (private, uniform access, public-access prevention) | Evidence files and PDF reports | Configure retention and soft-delete settings for your deployment |
| Cloud Scheduler → `POST /internal/jobs/run-due` (OIDC) | Reminders + periodic monitoring | Optional job; set the schedule in Asia/Karachi |
| Vertex AI multimodal (lightweight tier) | Receipt extraction, only when the worker asks | Live: ~3.2–3.5 s per receipt, 1 call (production smoke) |
| Secret Manager | Shared key for short-lived evidence download links | Secret versions and access operations |
| Firestore composite indexes (30 + 2 overrides) | Diary, alerts, evidence, cases, scheduler queries | Index storage only |

Ledger, monitoring, analytics, reminders, greetings and PDFs make **zero** model calls.

## Model calls by workflow

| Workflow | Model calls |
| --- | --- |
| Returning-user greeting / spoken briefing text | **0** (deterministic queries + templates) |
| App tour | **0** (templates) |
| Onboarding answers the parsers understand (names, cities, "1200 rozana", "do saal pehle", weekdays…) | **0** |
| Button actions, confirmations, wage maths, safety guidance | **0** |
| Natural-language message | 1 (router), +≤1 only if an amount is ambiguous |
| Free-text onboarding answer the parsers cannot read | 1 (fills several answers at once) |
| Onboarding recording | 1 lightweight audio call, with a text extraction attempt only if deterministic validation fails. Cloud STT is the fallback for unavailable or exhausted audio understanding. |

## Controlling cloud spend

- Set Cloud Billing budget alerts and use Cloud Run scaling limits and provider quotas to bound usage.
- Hard caps in code: `MAX_MODEL_CALLS_PER_REQUEST`, `REQUEST_COST_LIMIT_USD` (default $0.01), onboarding ≤ 8 model
  calls per worker, Cloud Run max 5 instances, per-user rate limit 30/min shared across instances.
- Kill switches: `AI_PROVIDER=disabled` (Gemini off; deterministic features keep working). Punjabi TTS is refused
  unless the client opts into the experimental voice.
- Set `OTEL_EXPORTER=none` to stop trace export.

Pricing sources: [Vertex AI pricing](https://cloud.google.com/vertex-ai/generative-ai/pricing) (dated table in
[pricing.json](../backend/haqmera/observability/pricing.json)), [Cloud TTS pricing](https://cloud.google.com/text-to-speech/pricing).

## Phase 4/5 model and storage usage (2026-11-30)

Phase 4/5 use the existing Vertex AI model tiers, Firestore database, private object-store interface and Phase 3 reminder scheduler. The integration run used the emulator and local object storage, and created no new paid services or resources. Live Gemini and GCS were **NOT RUN**. The local Gemini response has no token usage metadata or cost measurements.

| Workflow | Provider calls and token controls |
| --- | --- |
| Dedicated `POST /rights/ask` | Verified retrieval and safety checks run first. One reasoning-tier call can phrase retrieved provisions, with a configured output limit of 2,048 tokens and no retries. The demo had no verified match and used zero calls. A conversational rights turn through the general assistant can also use the router. |
| `POST /evidence/analyse` | The demo makes one lightweight-tier request with the receipt. Eligible extraction allows one attempt with a configured output limit of 3,072 tokens. Input includes the structured prompt plus the image, document, audio or bounded plain text. The plain-text path accepts up to 24,000 characters for analysis. |
| Wage and rights checks, protection triage, contract drafts, evidence review, investigations, complaints, handoff, cases, PDFs and notifications | Zero model calls. |

The runtime accounts for provider-reported input, output and thinking tokens when available and enforces call, cost and deadline limits. The request path reserves conservatively before dispatch, with media-specific input allowances. Output limits are configuration bounds. They do not supply measured token usage or a price estimate. Firestore operations and private-object transfers can incur ordinary infrastructure costs in a future deployment. [Production configuration](PRODUCTION.md#evidence-and-reminders-configuration)
