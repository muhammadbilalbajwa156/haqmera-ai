# Phase 1 security

## Threats and controls

| Threat | Control |
| --- | --- |
| Forged identity or elevated role | Firebase Admin verifies Firebase ID tokens. Only the verified `uid` enters the principal. Observability requires the boolean `developer` claim and `ENABLE_DEV_ENDPOINTS=true`. Firebase Auth emulator tokens are refused. |
| Development impersonation in production | Production Settings require Firebase and Firestore and disable developer endpoints. Dev tokens have an HMAC-SHA256 signature, dedicated audience and short expiry. Anyone with the dev secret can mint a token, so keep it local and use a high-entropy secret. |
| Access to another user's data | Worker storage is scoped by the verified principal. Session, execution, confirmation and wage reads use the same scope. A confirmation must match the caller and session. |
| Prompt injection and unauthorized mutations | Agent proposals pass typed payload validation in the applier. Wage and profile proposals require a server-side, single-use approval tied to the stored change. Caller-supplied identities and keys cannot authorize a different user's write. Explicit language selection can update the low-risk preference. |
| Duplicate writes | Direct and agent-created wages have isolated idempotency namespaces. Firestore uses a deterministic document ID and conditional create. A confirmation resolves in a Firestore transaction. Its response replay is bound to the caller, key and validated body. |
| Unconsented storage | Wage storage, personal profile details, employment details and conversation history have independent consent flags. Sensitive pending proposals are subject to the same category checks as their target records. Profile writes use optimistic versions. Firestore wage writes check consent in their creation transaction. |
| Abuse and accidental spend | Request bodies are bounded. The authenticated token bucket, call ceilings, accumulated cost guard and monotonic deadline bound work in the API. The provider has its own timeout, concurrency and retry configuration. |
| PII in telemetry | Request IDs are generated server-side. Manual spans use an allowlist of attributes. Structured logs discard unlisted events, free-text fields and exception details. The container disables Uvicorn access logs, and the app disables automatic FastAPI telemetry. |

Firebase SDK verification and revocation behavior are described in the [Firebase ID token documentation](https://firebase.google.com/docs/auth/admin/verify-id-tokens) and [session revocation documentation](https://firebase.google.com/docs/auth/admin/manage-sessions).

## Storage and retention

Firestore stores data under `users/{uid}`, with documents at `profile/current`, `wages/{id}`, `confirmations/{id}`, `sessions/{id}`, `executions/{id}` and `confirm_replays/{key_hash}`. UIDs with reserved document characters are encoded injectively. Wages use the hash of the idempotency key as Firestore document ID. Dates and Decimal values are stored as lossless strings. The production service needs scoped IAM, and browser Firebase clients should use the authenticated HTTP API for worker data.

Consented chat messages stay in the caller's session document. Rollover summarizes counts and recent intents. Confirmation and replay documents may hold private structured changes and confirmation results. Revocation blocks new writes requiring that consent and suppresses conversational history reads.

Onboarding voice accepts one bounded Opus recording on the authenticated paid-request path. The recording and full transcript are transient, with deterministic answers and usage counters held in the caller's draft. Request logs omit the recording, transcript and extracted personal details. The existing confirmation transaction applies the approved profile and employment details.

Account deletion persists a write fence before deleting private object generations, the full Firestore document tree and, where applicable, the Firebase sign-in account. The scheduler retries incomplete phases and sweeps for objects from uploads already in flight when the fence was created. Firebase deletion errors leave the sign-in phase pending. The runtime identity needs permission to delete Firebase users. The job keeps the UID while it remains retryable and leaves a hashed fence with the completion result after cleanup. Legacy pending records already carry the UID and can resume automatically. A legacy `deleted: true` marker holds only a UID digest. An authenticated repeat request can supply the UID to reopen and finish that deletion.

On 2026-12-01 the integrator set soft-delete retention on the production private evidence and report bucket to **0 seconds**. The object adapter deletes listed generations. A generation soft-deleted under a previous policy can still be restorable during its original retention window. Deletion results describe active application data and do not make claims about backups. [Cloud Storage soft delete](https://docs.cloud.google.com/storage/docs/soft-delete)

The JSON development store uses single-process locking and file replacement under `.local_data/`. Treat the directory as private local application data.

## Known limitations

- Authenticated worker HTTP requests use local and Firestore-wide limits when configured for Firestore. A shared-limit outage fails closed. The opt-in Observatory still shows the latest 2,000 executions for the serving instance.
- An approval is bound to its original idempotency key when consumption is journaled. The same key can resume interrupted approved writes. Wage, diary and reminder records use stable write keys. Approved profile and language writes commit their receipt with the profile update. A canceled request can leave its replay lease in place for up to three minutes.
- The cost guard reserves a conservative estimate before each model attempt and reconciles it with reported usage. An unknown rate blocks dispatch. Missing usage keeps the reservation and leaves measured cost unknown. Provider quotas and billing controls handle account-level limits.
- SDK calls may already have been accepted when the HTTP request times out. A timeout cannot undo a remote action. Firestore, Firebase project setup, TLS termination and credential rotation are deployment responsibilities.
- Use the configured CORS allowlist for browser clients. CORS controls browser access to responses. Authentication remains required on worker routes.

## Per-user daily limits (added 2026-12-02)

Generous daily caps per worker on paid work, shared through Firestore in production, fail-closed, resetting at Pakistan midnight. Normal use stays far below them; they stop one account from running up cost.

| Limit | Default | Setting |
| --- | ---: | --- |
| Paid model/provider requests (agent message, assistant message/speech, onboarding text and voice answers, rights ask, legal library search, evidence analysis/extraction) | 300 / day | `PAID_REQUESTS_PER_DAY` |
| Voice requests (transcribe, message, synthesize) | 600 / day | `VOICE_SPEECH_REQUESTS_PER_DAY` |
| Gemini Live sessions | 30 / day | `VOICE_LIVE_SESSIONS_PER_DAY` |

The per-minute limits default to 60 requests overall and 12 speech requests. Requests that reach their daily cap return HTTP 429 `RATE_LIMITED` with `Retry-After` set to the time until Pakistan midnight.
