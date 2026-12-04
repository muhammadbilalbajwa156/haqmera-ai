# HaqMera API v1

The worker API uses `/api/v1`. Send JSON with `Authorization: Bearer <token>` and `Content-Type: application/json`. Firebase clients send a Firebase ID token. Local development can mint a short-lived signed credential after configuring `DEV_AUTH_SECRET`.

```shell
PYTHONPATH=backend uv run python -m haqmera.security.dev_tokens worker-1
PYTHONPATH=backend uv run uvicorn haqmera.main:app --no-access-log
uv run python scripts/export_openapi.py
```

Run the commands from the repository root. The export command writes [openapi.json](openapi.json) from the current app without initializing the database or model. Regenerate locally after API changes. Every application JSON response follows this format.

```json
{
  "ok": true,
  "data": {},
  "error": null,
  "request_id": "45e925ee87f94059a480ad00b63dc5472",
  "schema_version": "1.0"
}
```

An error has `"ok": false`, `"data": null` and an object in `error`.

```json
{
  "ok": false,
  "data": null,
  "error": {
    "code": "IDEMPOTENCY_CONFLICT",
    "message": "This idempotency key was already used with a different request.",
    "details": {},
    "retryable": false
  },
  "request_id": "4c73eaf908264de1b68e351fdb66a24e",
  "schema_version": "1.0"
}
```

All worker routes require a verified bearer credential. The server derives the user ID from it. Use `error.code` for decisions. Message text may be localized. `X-Request-ID` matches the envelope. Wage and confirmation replays use the original request ID. HTTP 200 agent workflows carry their own `data.status`, and individual results may carry an `error_code`. Responses under `/api/v1` use `Cache-Control: no-store`. See the [frontend error and recovery table](FRONTEND_INTEGRATION.md#error-and-recovery-handling).

| HTTP | Codes |
| --- | --- |
| 401 | `UNAUTHENTICATED` |
| 403 | `FORBIDDEN`, `CONSENT_REQUIRED` |
| 404 | `NOT_FOUND` |
| 409 | `CONFLICT`, `IDEMPOTENCY_CONFLICT` |
| 410 | `CONFIRMATION_EXPIRED` |
| 405, 413, 415, 422 | `VALIDATION_ERROR` |
| 429 | `RATE_LIMITED` with `Retry-After` in seconds when the limiter supplies a delay, or `BUDGET_EXCEEDED`. |
| 500 | `INTERNAL_ERROR` |
| 501 | `FEATURE_NOT_IMPLEMENTED` |
| 502 | `INVALID_MODEL_OUTPUT` |
| 503 | `INTERNAL_ERROR` for Firebase verification outages, `MODEL_UNAVAILABLE`, `MODEL_QUOTA_EXHAUSTED`, `MODEL_AUTH_FAILED`, `BILLING_UNAVAILABLE`, `STORAGE_UNAVAILABLE` |
| 504 | `TIMEOUT` |

## Phase 1 routes

| Method and path | Behavior |
| --- | --- |
| `GET /health` | Public liveness probe. |
| `GET /ready` | Public configuration readiness. Reports the storage adapter and model provider/configuration status. Connectivity and credit checks are separate diagnostics. |
| `POST /api/v1/sessions` | Creates a user-owned session and returns its ID with HTTP 201. |
| `GET /api/v1/sessions/{session_id}` | Returns the caller's session metadata and consented bounded history. |
| `GET /api/v1/profile` | Returns the caller's profile and `ETag` version. A profile that has yet to be created returns 404. |
| `PATCH /api/v1/profile` | Creates or patches the profile. Optional `If-Match: "N"` rejects stale edits with 409. The `employment` and `ui` objects replace their respective previous objects when supplied. |
| `PATCH /api/v1/profile/consents` | Records the user's explicit decisions. A missing category remains ungranted. |
| `GET /api/v1/wages` | Lists the caller's entries newest first. Accepts inclusive `start`, `end` dates, `limit` up to 250 and a `cursor`. When present, repeat with the same filters and the `X-Next-Cursor` header value. |
| `GET /api/v1/wages/entries/{entry_id}` | Returns the caller's legacy wage entry. Unknown entries and records owned by another worker return 404. |
| `POST /api/v1/wages` | Deterministic wage entry. Requires wage consent and `Idempotency-Key`. |
| `GET /api/v1/wages/summary` | Deterministically summarizes the caller's records using the wage calculator. Accepts inclusive `start` and `end`. Narrow the window if it contains over 1,000 records. |
| `GET /api/v1/agent/capabilities` | Lists the two specialist registrations and their implementation flags. Individual intents can have narrower support. |
| `POST /api/v1/agent/message` | Delegates typed text or an explicit UI action. Uses a session owned by the caller. |
| `POST /api/v1/agent/confirm` | Approves or declines a confirmation in the same caller-owned session. Requires `Idempotency-Key`. |
| `POST /api/v1/agent/message/stream` | Streams safe stage events for the same request body as `/agent/message`. |
| `GET /api/v1/executions/{request_id}` | Returns a sanitized agent execution for the caller. |
| `GET /api/v1/dev/observability/summary` | Returns process-local aggregates for recent executions. Requires the developer claim and either `ENABLE_AGENT_OBSERVATORY=true` or enabled development endpoints. |
| `GET /api/v1/dev/traces/recent` | Returns recent sanitized execution records across the current process. Requires the same gates as the summary. |

The server generates resource IDs. Wage IDs are derived from each write’s idempotency key. Money is in PKR, serialized as decimal strings. Send ISO 8601 work dates and compute “today” in `Asia/Karachi`. `GET /profile`, `PATCH /profile` and `PATCH /profile/consents` return the profile version as `ETag: "N"`. The consent patch merges categories and takes explicit boolean values.

## Wages and confirmation

First grant the consent category the user accepted.

```json
{"consents":{"store_wage_records":true}}
```

The direct endpoint takes an explicit user-entered draft. Use a new key for each new submission.

```http
POST /api/v1/wages
Idempotency-Key: wage-2026-11-29-001
Content-Type: application/json

{"work_date":"2026-11-29","amount_received_pkr":"800.00","hours_worked":"8"}
```

For conversational entry, send a message like one of the following after creating a session.

```json
{"session_id":"<session-id>","client_operation_id":"wage-message-001","text":"آج مجھے آٹھ سو روپے دیہاڑی ملی ہے۔","client_language":"ur"}
```

```json
{"session_id":"<session-id>","client_operation_id":"wage-message-002","text":"I was paid 800 rupees today.","client_language":"en"}
```

Reuse `client_operation_id` for transport retries of the same wage, diary or reminder submission. Use a fresh operation ID for each intended transaction, including after a decline or when entering a second receipt with the same amount. The field accepts 8–128 letters, digits, underscores or hyphens. A replay returns the original confirmation ID. When `pending_confirmation.resolved` is true, use the original confirmation request and its original key to recover an earlier approval result.

If `data.status` is `needs_confirmation`, display `data.pending_confirmation.change.summary_for_user` and the proposed values for review. Send the ID and approval only after the user chooses.

```http
POST /api/v1/agent/confirm
Idempotency-Key: confirmation-click-001
Content-Type: application/json

{"session_id":"<session-id>","confirmation_id":"<confirmation-id>","approved":true}
```

Keys are 1–128 visible ASCII characters, with the `confirmation:` prefix reserved. Direct wage retries with the same key and equivalent draft return the stored entry. An initial approval is single-use and must arrive before `expires_at`. Retry with the original key and equivalent validated body to recover a completed response or resume an approved wage, profile, language, diary or reminder write after a transient storage failure or timeout. Reusing a key for a different body on the same endpoint returns `IDEMPOTENCY_CONFLICT`. An in-flight confirmation can return `CONFLICT` while the first request finishes. After a timeout, retry the same key and check wage history if the outcome remains unclear.

## Server-sent events

Use an authenticated POST with a fetch-compatible streaming client. The response uses `text/event-stream`. The server emits `received` when the session has been verified, then can emit `routed`, `agent_started` and `agent_finished` when routing or agent results are available. The orchestration interface returns one completed response, so these intermediate milestones can arrive together after delegation. They contain request IDs, intent names, agent names and status only. The `completed` event contains the normal JSON envelope, including a final answer or error. Authentication and request validation can fail with a regular JSON response before streaming starts.

## Phase 2 routes

Paths below are relative to `/api/v1`. Every route requires the bearer token, including onboarding and the first greeting. The examples show request bodies and selected fields from the response's `data`. The top-level envelope still uses `schema_version: "1.0"`. Phase 2 records with their own `schema_version` use the integer `2`.

| Method and path | Success | Contract |
| --- | --- | --- |
| `POST /onboarding/start` | 200 `OnboardingTurn` | Starts or resumes the caller's draft. Pass `restart: true` only to reset the draft intentionally. |
| `POST /onboarding/respond` | 200 `OnboardingTurn` | Submits a structured answer, typed text, transcript or optional skip. |
| `POST /onboarding/voice` | 200 `OnboardingTurn` | Understands one short recording and returns the next question or a spoken review decision. |
| `GET /onboarding/status` | 200 `OnboardingTurn` | Reads the current turn. An untouched account gets `not_started`. |
| `POST /onboarding/confirm` | 200 `OnboardingTurn` | Approves the review and persists confirmed details, or returns to editing. |
| `GET /employment` | 200 `EmploymentProfile[]` | Lists the caller's jobs, primary first, then by creation time. |
| `POST /employment` | 201 `EmploymentProfile` | Creates a job. Requires employment consent. The create route checks for a maximum of 10 records. |
| `PATCH /employment/{employment_id}` | 200 `EmploymentProfile` | Edits a caller-owned job with employment consent and optional version checking. |
| `GET /preferences` | 200 `PreferencesView` | Returns preferences and localisation. Uses profile values or defaults when there is no saved preferences document. |
| `PATCH /preferences` | 200 `PreferencesView` | Merges supplied non-null fields and updates the profile's UI settings. |
| `POST /assistant/greeting` | 200 `GreetingResponse` | Computes a welcome or returning-user briefing and its playback policy. |
| `POST /assistant/message` | 200 `AgentMessageResponse` | Alias of `POST /agent/message`, including routing and session requirements. |
| `GET /assistant/tour` | 200 `TourView` | Returns localized steps and saved progress. |
| `POST /assistant/tour/progress` | 200 `TourView` | Applies a tour control and returns the updated view. |
| `POST /assistant/speech` | 200 `SpeechAudio` | Synthesizes selected backend copy to a base64 MP3. |
| `GET /assistant/memory` | 200 object | Reads requested memory categories for the caller. |
| `GET /account/export` | 200 `AccountExport` | Returns stored application data for the caller in JSON and records an export event. |
| `DELETE /account` | 200 `AccountDeletionResult` | Permanently deletes the caller's application records, then attempts Firebase account deletion in Firebase mode. |
| `POST /account/logout-all` | 200 object | Revokes Firebase refresh tokens in Firebase mode. |

Phase 2 routes have no replay-key contract and take identity from the verified principal. Use the Phase 1 `Idempotency-Key` header for direct wage writes and conversational confirmation. Onboarding endpoints return the current draft revision as `ETag: "N"`. Send that value as `If-Match` on respond, voice and confirm. A stale draft returns HTTP 409 `CONFLICT`. Reload and have the worker review the current answers before approving. Legacy calls may omit the header and read current status after a lost response. Other Phase 2 mutations have no request replay guarantee. After an ambiguous response, fetch current state before repeating a create, answer, confirmation or tour advancement. `GET /preferences` and `PATCH /preferences` use neither `ETag` nor `If-Match`.

### Onboarding

`POST /onboarding/start` with `{}` starts using a previously confirmed language if available. Otherwise it asks for the language. For a new draft, pass a selected language to start at the name question.

```json
{"language":"ur"}
```

```json
{"status":"in_progress","step":"name","question":"آپ کا نام کیا ہے؟","speak_text":"آپ کا نام کیا ہے؟","input_kind":"text","options":[],"optional":false,"answered":0,"total":11,"summary":{},"error":null,"understood":{},"model_calls":0}
```

`GET /onboarding/status` has no body. On a fresh account it yields the language choice.

```json
{"status":"not_started","step":"language","input_kind":"choice","options":[{"value":"ur","label":"اردو"},{"value":"pa","label":"پنجابی"},{"value":"en","label":"انگریزی"}]}
```

For `POST /onboarding/respond`, send `value`, `text` or `skip: true`. Pass `step` to name the field, including when correcting an earlier answer. Send a single input form per request. The response's `step` is the question to render next. A rejected answer can return HTTP 200 with a localized `data.error` string. `summary` uses localized display labels and `understood` uses machine keys for fields accepted from the last answer.

```json
{"step":"name","text":"علی"}
```

```json
{"status":"in_progress","step":"occupation","question":"آپ کیا کام کرتے ہیں؟","answered":1,"summary":{"نام":"علی"},"error":null,"understood":{"name":"علی"},"model_calls":0}
```

The normal sequence is `language`, `name`, `occupation`, `province`, `district`, `employment_type`, `start_date`, `wage`, `hours`, `payment_schedule`, `weekly_holidays`, `employer`, `review`. Structured wages use `{"step":"wage","value":{"amount":"1200","period":"daily"}}`. Hours can be a numeric string. Dates can be ISO strings. Holiday choices use an array of weekday values. Use an empty array for no days off. Only `weekly_holidays` and `employer` can be skipped. The progress count excludes language and review and counts skipped optional steps. The service may fill related fields from an answer, so follow the returned step.

`POST /onboarding/voice` takes `multipart/form-data` with one required `audio` file (`audio/webm`, `audio/ogg`, or `application/ogg`, Opus, up to 15 seconds and 1 MiB) and an optional `step` from the sequence above. Omit `step` to answer the draft's current question. Send the bearer token and the latest quoted `If-Match`. The response uses the ordinary `ApiResponse[OnboardingTurn]` envelope and sends the latest `ETag`.

Two optional turn fields default to null. `heard` is the transcript, up to 300 characters. Gemini uses Urdu script, Shahmukhi Punjabi or Latin English as spoken. Cloud STT fallback uses its existing language support. `review_decision` is `approve` or `change` for a spoken review decision. Speak `speak_text` even on an HTTP 200 turn with `data.error`. Repeating a question leaves the draft answers as they are. A targeted correction reopens an answered step. For unsupported formats, expect 415. If both providers are unavailable, expect a retryable 503 `MODEL_UNAVAILABLE`. Refresh the draft after an ambiguous result because a model attempt can advance its revision.

At review, speak the full `speak_text` before opening the microphone. It reads the draft back and asks explicitly whether to save the worker's profile and work details. On `review_decision: "approve"`, the spoken yes to that question grants both required categories. Submit `POST /onboarding/confirm` with the voice turn's `ETag` in `If-Match` and `{"approved":true,"consents":{"store_profile_details":true,"store_employment_details":true}}`. The voice endpoint only returns the decision. On `change`, follow the returned question and step.

At `awaiting_confirmation`, send the review decision to `POST /onboarding/confirm`. The two required categories are `store_profile_details` and `store_employment_details`. The route accepts both explicitly granted in the request or both already granted on the profile. A declined required consent should leave the user at the review without submitting approval. The write path can partially apply changes when an existing grant is revoked in the same approval request. Offer consent changes separately via `PATCH /profile/consents`. Wage and conversation-history consent are optional. An approval outside review returns `VALIDATION_ERROR` unless already completed. `approved: false` at review returns to the name step with the draft answers retained.

```json
{"approved":true,"consents":{"store_profile_details":true,"store_employment_details":true,"store_wage_records":true,"store_conversation_history":false}}
```

```json
{"status":"completed","step":"review","input_kind":"confirm","question":"شکریہ! آپ کی معلومات محفوظ ہو گئیں۔ اب آپ اپنی دیہاڑی درج کر سکتے ہیں۔"}
```

### Employment

`GET /employment` has no request body. An account with no jobs and no diary history gets `[]`. Pre-job diary history appears under the stable `primary-job` ID. Each item has the same shape as the create and patch responses. Fetch the target job's `version` from this list and send it as a quoted `If-Match` value. Create and list have no `ETag`. Patch returns the new quoted `ETag` and increments that job's version. A stale version returns `CONFLICT`, an invalid header returns `VALIDATION_ERROR`, and an unknown job returns `NOT_FOUND` once consent is present. The employment version is independent of the profile version.

```json
[{"employment_id":"primary-964cf6faa50f","occupation":"construction_mason","district":"Lahore","wage_amount_pkr":"1200","wage_period":"daily","is_primary":true,"status":"active","source":"onboarding","version":0,"schema_version":2}]
```

Example body for `POST /employment` followed by the returned `data` fields for a second job.

```json
{"occupation":"درزی","wage_amount_pkr":"900.00","wage_period":"daily"}
```

```json
{"employment_id":"job-05bbf150b27449a2","occupation":"درزی","wage_amount_pkr":"900.00","wage_period":"daily","is_primary":false,"status":"active","source":"user_edit","version":0,"schema_version":2}
```

Example for `PATCH /employment/job-05bbf150b27449a2` with `If-Match: "0"`. Omitted fields are kept and explicit nulls clear nullable job details. Send booleans for `is_primary` and `active` or `ended` for `status`. Promoting a job updates both job versions and the Phase 1 profile mirror in one transaction. Creating or updating a primary job also updates the profile mirror in the same transaction. Refresh the job list after a primary change.

```json
{"hours_per_day":"8"}
```

```json
{"employment_id":"job-05bbf150b27449a2","hours_per_day":"8","version":1}
```

### Preferences and localisation

`GET /preferences` has no body. A fresh account has Urdu/native, large text, low-literacy mode, voice-first enabled, the female voice, automatic greeting enabled once per day, quiet mode off and an eight-second listening timeout. Patch accepts `language`, `script`, `accessibility_mode`, `text_size`, `voice_first`, `auto_greeting`, `greeting_frequency`, `quiet_mode`, `listening_timeout_seconds` and `assistant_voice`. Timeout is 3–30 seconds and greeting frequency is `every_open`, `once_per_day` or `off`. The backend derives recommendations and confirms the language when a PATCH supplies `language`.

For example, `PATCH /preferences` with the following body.

```json
{"quiet_mode":true}
```

Both methods return `preferences` and `localisation`. Here are selected fields after that patch.

```json
{
  "preferences":{"language":"ur","script":"native","language_confirmed":true,"quiet_mode":true,"listening_timeout_seconds":8,"schema_version":2},
  "localisation":{
    "language":"ur","script":"native","direction":"rtl","font_hint":"nastaliq",
    "voice":{"language":"ur","speech_output":"available","speech_input":"experimental","note":"Cloud Text-to-Speech ur-IN Chirp 3 HD voice (verified by round-trip transcription)."}
  }
}
```

Languages are `ur`, `en`, `pa`. Urdu can use `native` or `roman` output. Punjabi output is native Shahmukhi, and both Roman Punjabi and Roman Urdu are accepted as input. English uses `native` and Latin text. Use the returned direction and font hint. Read preferences through the Phase 2 endpoint and write language and UI settings through its PATCH so both storage views are updated.

### Greeting and assistant message

Send `app_open`, `foreground` or `manual_replay` to `POST /assistant/greeting`. Platform is `web`, `ios` or `android` and defaults to Android. Omit `local_date` to use Pakistan's date. The server always uses Pakistan's date. It accepts the legacy `local_date` field for compatibility.

```json
{"event":"app_open","client_platform":"web"}
```

```json
{
  "reason":"onboarding_required","speak":true,
  "text":"السلام علیکم! میں حق میرا ہوں۔ آپ کون سی زبان بولنا پسند کرتے ہیں؟ اردو، پنجابی یا انگریزی؟",
  "speak_segments":["السلام علیکم! میں حق میرا ہوں۔ آپ کون سی زبان بولنا پسند کرتے ہیں؟ اردو، پنجابی یا انگریزی؟"],
  "facts":[],
  "recommendations":[{"action":"open_onboarding","label":"تعارف مکمل کریں"}],
  "listen":{"enabled":true,"timeout_seconds":8,"end_of_speech_silence_ms":1500,"end_session_on_silence":true,"max_turns":1},
  "requires_user_gesture":true,"fallback_prompt":"سننے کے لیے یہاں دبائیں","model_calls":0
}
```

Returning-user reasons are `ok`, `quiet_mode`, `disabled`, `duplicate` and `frequency`. The initial welcome uses `onboarding_required` and observes quiet mode. Returning-user manual replay bypasses auto-greeting, frequency and duplicate checks and still observes quiet mode. Equal briefing content is suppressed for 10 minutes from the last playback decision. Once-per-day suppression is reserved transactionally. The server records a spoken decision when issuing a response with `speak: true`, without a playback acknowledgment. `text` remains available with `speak: false` and an empty `speak_segments`. Facts carry a key, string value and source record IDs. The briefing omits affected pay totals when its bounded read cannot establish a complete set and links to the wage view. Missing records yield missing-data copy.

Create a session via `POST /sessions` before calling `POST /assistant/message`. This alias accepts both text and explicit actions. The result can be attributed to either specialist or the root. Confirm proposals through `POST /agent/confirm`.

```json
{"session_id":"154accddda0c4a55afa23a86a7cfd273","action":"GENERAL_HELP","client_language":"ur"}
```

```json
{"status":"success","message":"اپنی دیہاڑی درج کریں، پچھلی ادائیگیاں دیکھیں یا اپنا پروفائل بدلیں۔","language":"ur","script":"native","results":[{"intent":"GENERAL_HELP","agent":"PersonalAssistantAgent","status":"success","data":{"actions":["record_wage","wage_history","open_tour","open_settings"]},"next_action":"none","error_code":null}],"pending_confirmation":null}
```

For typed or device-recognized input send `text` with `source: "text"` or `source: "voice_transcript"`. The message body supports up to 4,000 characters. Direct wage entry and explicit button actions remain available when model-dependent routes fail.

### Tour and speech

`GET /assistant/tour` takes no body. The response includes zero-based steps, their localized text and optional action, and `localisation`. Example with the first step only.

```json
{"version":"2026-11-29.1","state":"not_started","current_index":0,"steps":[{"index":0,"key":"what","title":"حق میرا کیا ہے","text":"حق میرا آپ کی ساتھی ہے۔ یہ آپ کی دیہاڑی کا حساب رکھتی ہے اور بتاتی ہے کہ پوری اجرت ملی یا نہیں۔","speak_text":"حق میرا آپ کی ساتھی ہے۔ یہ آپ کی دیہاڑی کا حساب رکھتی ہے اور بتاتی ہے کہ پوری اجرت ملی یا نہیں۔","action":null}]}
```

Send `play`, `pause`, `next`, `previous`, `replay`, `skip` or `complete` to `POST /assistant/tour/progress`. Use `index` with `play` or `replay` to jump to a step. An index outside the returned steps gives `VALIDATION_ERROR`. `next` on the last step completes the tour. For example, play the first step and read the updated view.

```json
{"action":"play","index":0}
```

```json
{"version":"2026-11-29.1","state":"playing","current_index":0}
```

`POST /assistant/speech` accepts `source: "greeting"`, `"tour_step"` or `"onboarding_question"`. Only `tour_step` requires `index`. The server chooses the text and uses the saved preference language and voice. Greeting speech recomputes a manual-replay briefing using its own locale without consuming an automatic greeting. Quiet mode returns 403 `FORBIDDEN` before synthesis. A request too costly to synthesize returns 429 `BUDGET_EXCEEDED`. Onboarding speech uses the current status question, so it can differ from the last response's validation prompt or use a voice for a different saved language. Cloud Text-to-Speech requires server credentials and service availability. The response returns base64 MP3 bytes and synthesis metadata. Below, the encoded audio is abbreviated and the metadata example represents a cache hit for the first tour step.

```json
{"source":"tour_step","index":0}
```

```json
{"mime_type":"audio/mpeg","audio_base64":"<base64 MP3>","voice":"ur-IN-Chirp3-HD-Achernar","cached":true,"estimated_cost_usd":0.0}
```

The response also has `characters`. Tour and onboarding copy can be cached in process. Personal greetings use uncached synthesis. Punjabi speech is experimental and returns HTTP 501 `FEATURE_NOT_IMPLEMENTED` unless `allow_experimental: true`. Keep that flag off for launch. The route accepts only the listed server-generated sources. The streaming voice protocol is documented separately in [VOICE_LIVE.md](VOICE_LIVE.md).

### Memory and account

`GET /assistant/memory?categories=personal_profile&categories=pending_actions` has no body. Repeat the query key for 1–9 categories. Use `personal_profile`, `employment_profiles`, `language_preferences`, `accessibility_preferences`, `onboarding_progress`, `conversation_summaries`, `confirmed_facts`, `pending_actions` or `recent_activity`. On a fresh account:

```json
{"personal_profile":null,"pending_actions":[]}
```

The profile is an object or null. Other categories return arrays. Both preference categories return the stored preference documents. The generic category reads are capped at 20 documents. Pending actions use unresolved, unexpired confirmation records. Confirmed facts exclude superseded facts.

`GET /account/export` has no body. It returns stored application data by collection. Firestore paginates all exported collections at a common read timestamp. An incomplete snapshot produces an error. Treat the entire payload as private. An excerpt of an export with no wage or tour records:

```json
{"exported_at":"2026-11-29T19:15:50Z","schema_version":2,"user_id":"demo-worker","data":{"wages":[],"tour":[]}}
```

For `DELETE /account`, display the exact phrase `DELETE MY ACCOUNT` and require the user's explicit confirmation. Use uppercase exactly as shown. It fences further account writes, deletes private objects and application records, then invokes Firebase. A delayed private-object sweep covers in-flight uploads. The success flag `auth_account_deleted` reports the Firebase result. It is false in dev auth. In Firebase mode, an already absent sign-in account counts as gone. The web client can use an allowed CORS origin or a same-origin frontend proxy.

```json
{"confirmation":"DELETE MY ACCOUNT"}
```

```json
{"deleted_collections":["activity","employment","profile"],"auth_account_deleted":false,"note":"HaqMera removed the account's records from its active database and private object storage."}
```

`POST /account/logout-all` has no body. It returns the following in Firebase mode and `{"revoked":false}` in dev auth. Call it before local Firebase sign-out. A Firebase outage returns HTTP 503 `INTERNAL_ERROR`. The client handles local sign-out separately. Authenticated requests verify revocation and disabled-account status. A successful logout clears the current instance’s verification cache for that worker. Another instance can reuse a successful verification for up to 15 seconds, bounded by the token’s expiry. [Firebase session management](https://firebase.google.com/docs/auth/admin/manage-sessions)

```json
{"revoked":true}
```

## Local regression checks

The following regression checks (all passing as of 2026-11-30) exercise previously fixed integration bugs using local storage and a mock for speech synthesis. Run from the repository root with `PYTHONPATH=backend uv run python -` and pass this block on standard input.

<details>
<summary>Executable regression tests</summary>

```python
from datetime import timedelta
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from haqmera.assistant.speech import SpeechAudio
from haqmera.config import Settings
from haqmera.core.interfaces import Principal
from haqmera.main import create_app
from haqmera.schemas.common import Language, pakistan_today
from haqmera.security.auth import get_principal


class BrowserSettings(Settings):
    cors_origins: list[str] = ["https://frontend.example"]


class FrontendContractRegressions(unittest.TestCase):
    def setUp(self):
        app = create_app(
            BrowserSettings(_env_file=None, environment="test", ai_provider="disabled", otel_exporter="none")
        )
        app.dependency_overrides[get_principal] = lambda: Principal("test-worker", "dev")
        self.client = self.enterContext(TestClient(app, base_url="http://testserver/api/v1/"))

    def test_allowed_origin_can_preflight_account_delete(self):
        response = self.client.options(
            "account",
            headers={
                "Origin": "https://frontend.example",
                "Access-Control-Request-Method": "DELETE",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)

    def test_greeting_uses_pakistan_date_even_with_device_date(self):
        self.client.patch("profile/consents", json={"consents": {"store_wage_records": True}})
        self.client.patch("profile", json={"onboarding_completed": True})
        today = pakistan_today()
        wage = self.client.post(
            "wages",
            json={"work_date": str(today), "amount_received_pkr": "800"},
            headers={"Idempotency-Key": "today-wage"},
        )
        self.assertEqual(wage.status_code, 200)
        greeting = self.client.post(
            "assistant/greeting",
            json={"event": "app_open", "local_date": str(today - timedelta(days=1))},
        )
        self.assertEqual(greeting.status_code, 200)
        self.assertIn("today_total", [fact["key"] for fact in greeting.json()["data"]["facts"]])

    def test_onboarding_speech_uses_draft_language(self):
        start = self.client.post("onboarding/start", json={"language": "en"}).json()["data"]
        self.assertEqual(start["localisation"]["language"], "en")
        speech = SpeechAudio(audio_base64="SUQz", voice="fake", characters=0, estimated_cost_usd=0, cached=True)
        synthesize = AsyncMock(return_value=speech)
        with patch("haqmera.api.assistant.TextToSpeech.synthesize", new=synthesize):
            response = self.client.post("assistant/speech", json={"source": "onboarding_question"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(synthesize.await_args.args[1], Language.ENGLISH)

    def test_declined_required_consent_leaves_employment_unchanged(self):
        grants = {"store_profile_details": True, "store_employment_details": True}
        self.client.patch("profile/consents", json={"consents": grants})
        self.client.post("onboarding/start", json={"language": "en"})
        answers = {
            "name": "Ali",
            "occupation": "construction_mason",
            "province": "punjab",
            "district": "Lahore",
            "employment_type": "daily_wage",
            "start_date": str(pakistan_today()),
            "wage": {"amount": "800", "period": "daily"},
            "hours": "8",
            "payment_schedule": "daily",
        }
        for step, value in answers.items():
            turn = self.client.post("onboarding/respond", json={"step": step, "value": value})
            self.assertIsNone(turn.json()["data"]["error"])
        for step in ("weekly_holidays", "employer"):
            turn = self.client.post("onboarding/respond", json={"step": step, "skip": True})
        self.assertEqual(turn.json()["data"]["status"], "awaiting_confirmation")

        result = self.client.post(
            "onboarding/confirm",
            json={"approved": True, "consents": {**grants, "store_employment_details": False}},
        )
        self.assertEqual(result.json()["error"]["code"], "CONSENT_REQUIRED")
        self.assertEqual(self.client.get("employment").json()["data"], [])


unittest.main(verbosity=2)
```

</details>

## Phase 3 diary and wage intelligence

Worker paths below use the `/api/v1` prefix and the worker's bearer token. Wage-related writes require `store_wage_records` consent. Send an `Idempotency-Key` on creates and preserve it through retries. Dates are inclusive Pakistan calendar dates. Send PKR and fractional hours as decimal strings. A calculated amount of JSON `null` means the available inputs are incomplete.

### Diary records and employment terms

| Method and path | Behavior |
| --- | --- |
| `GET /diary/records` | Lists diary records by work date, falling back to payment date where available. Accepts `start`, `end`, `employment_id`, repeated `kind`, `limit` up to 500 and `include_deleted`. Pass the response’s X-Next-Cursor header as the next cursor query parameter with the same filters. |
| `POST /diary/records` | Creates a record and returns it with HTTP 201 and `ETag`. An equivalent replay returns the stored record and HTTP 200. |
| `GET /diary/records/{record_id}` | Returns the worker's record and its current `ETag`, including a tombstone for a soft-deleted record. |
| `PATCH /diary/records/{record_id}` | Applies supplied fields and appends a revision. Supply `If-Match: "N"` or JSON `base_version`. |
| `DELETE /diary/records/{record_id}` | Creates a versioned tombstone. Supply `If-Match`, query `base_version` or JSON `base_version`. An optional JSON body can include `reason`. |
| `GET /attendance`, `POST /attendance` | Diary view for `work_day`, `holiday` and `absence`. Same date, job and limit filters. |
| `GET /overtime`, `POST /overtime` | Diary view for `overtime`. A create requires `work_date` and `overtime_hours`. |
| `GET /employment/{employment_id}/terms` | Lists agreement versions in effective-date order. |
| `POST /employment/{employment_id}/terms` | Appends terms with a later `effective_from` and closes the previous open version at that boundary. The body and path employment IDs must match. |

```http
POST /api/v1/diary/records
Idempotency-Key: diary-2026-11-29-01
Content-Type: application/json

{"kind":"payment","payment_type":"partial","amount_pkr":"900.00","payment_date":"2026-11-29","covers_from":"2026-11-23","covers_to":"2026-11-28"}
```

```http
PATCH /api/v1/diary/records/<record-id>
If-Match: "1"
Content-Type: application/json

{"amount_pkr":"950.00","reason":"Corrected from receipt"}
```

A stale update returns HTTP 409 `CONFLICT` and the current `ETag`. Reload the record and have the worker review the new version before saving a correction. New attempts with changed content need new create keys. Records created by `/wages` stay in the legacy wage collection. Record a given payment through one write flow. New wage and diary writes without a supplied job use the worker’s primary job at write time and keep that assignment. When a worker starts recording before creating a job, the stable `primary-job` scope keeps those records accessible. The first job can take that existing ID. Changing the primary job leaves prior assignments intact.

`GET /wages/employment-review` returns older wage entries that still need the worker to identify the job. Follow `next_cursor` even when `entries` is empty. Send reviewed `entry_id` and `employment_id` pairs to `POST /wages/employment-review` in an `assignments` array. The endpoint applies the assignments atomically, accepts a repeat of the same assignment, and returns 409 for a different assignment after binding. Until review, those older entries stay in the stable historical scope.

Confirmed employment details with an agreed rate and period initialize a first terms version. If the worker supplied a start date, terms begin on that date. Otherwise they begin on the Pakistan date of confirmation. The job’s terms list and analysis expose missing agreement data, including any unknown periodic divisor. Deleting a non-primary job archives it when it has pay, diary or agreement history. Its ledger and agreement versions remain accessible by ID.

Example terms for a monthly agreement:

```json
{"employment_id":"job-3f09b80f","effective_from":"2026-11-01","arrangement":"monthly","rate_pkr":"36000.00","working_days_per_month":26,"standard_hours_per_day":"8","weekly_holidays":["sunday"],"payday_day_of_month":30}
```

### Offline sync

`POST /diary/sync` accepts a device ID and 1–100 ordered operations. The worker API validates each item separately. Creates take a client-generated ID matching `[A-Za-z0-9_-]{8,64}`. Updates and deletes need the cached `base_version`. On updates, the version inside `patch` must match the outer version.

```json
{
  "device_id":"device-57f222ce",
  "operations":[
    {"op":"create","record_id":"client-94f2e7ae","idempotency_key":"sync-bd6731e7","record":{"kind":"work_day","work_date":"2026-11-29","hours_worked":"8"}},
    {"op":"update","record_id":"client-94f2e7ae","idempotency_key":"sync-56d037c7","base_version":1,"patch":{"base_version":1,"hours_worked":"9"}}
  ]
}
```

The response contains `results` in input order and UTC `server_time`. Each row has `record_id`, `result`, optional `server_version`, optional `server_record` and optional `error_code`. Results are `applied`, `duplicate`, `conflict` or `rejected`. On a version conflict, use `server_record` for review. A reused operation key can return `IDEMPOTENCY_CONFLICT`. A rejected item can report `VALIDATION_ERROR`, `NOT_FOUND`, `CONSENT_REQUIRED` or a storage error without affecting other rows.

### Wage analysis, alerts and reminders

| Method and path | Behavior |
| --- | --- |
| `GET /wages/analysis?start=2026-11-01&end=2026-11-29&granularity=week` | Returns totals and chart-ready series. `granularity` accepts `day`, `week`, `month`. Use `has_records` for the empty state. |
| `GET /wages/discrepancies?start=2026-11-01&end=2026-11-29` | Returns `ledger`, persisted active or read shortfall `findings` for the period and `model_calls: 0`. |
| `POST /wages/investigate` | Body `{"start":"2026-11-01","end":"2026-11-29"}`. Returns a freshly calculated ledger and detector findings with `model_calls: 0`. Findings describe contractual comparisons and record gaps. |
| `GET /alerts` | Returns the worker's recent alerts, with optional repeated `status` filters and `limit` up to 200. |
| `GET /alerts/{alert_id}` | Returns one alert with localized `title`, `message` and available `actions`. |
| `POST /alerts/{alert_id}/read`, `POST /alerts/{alert_id}/dismiss` | Updates the worker's alert status with no request body. |
| `GET /notifications?unread_only=true` | Lists in-app notification content. Supports `limit` up to 200. |
| `POST /notifications/{notification_id}/read` | Marks an owned notification as read and returns its localized view. Repeat calls return the same read state. |
| `GET /reminders` | Returns the worker's configured reminders. |
| `POST /reminders` | Creates a reminder. Example body `{"kind":"weekly_summary","local_time":"20:00","weekday":"sunday"}`. |
| `PATCH /reminders/{reminder_id}` | Changes scheduling or enabled state. Example body `{"enabled":false}`. |

Wage analysis and discrepancy requests accept an optional `employment_id` and default to the primary job. Periods must be ordered and end no later than today. A wide range or a query over the record cap returns `422 VALIDATION_ERROR`. Read `status` and `missing_inputs` before displaying any calculated total. Reminder times are wall-clock times in `Asia/Karachi`. A custom reminder may use either a weekday or a day of the month. Stored run times are UTC.

### Private reports, evidence and account files

| Method and path | Behavior |
| --- | --- |
| `POST /reports/wages` | Accepts `daily_statement`, `weekly_wages`, `monthly_earnings`, `outstanding` or `discrepancies`. |
| `POST /reports/attendance` | Accepts `attendance`. Both report creates require `kind`, `start` and `end` and allow `employment_id`, `language`, `script` and `include_worker_name`. |
| `GET /reports` | Lists saved reports newest first in `data.items`. Pass `data.next_cursor` as the next `cursor`. The default limit is 25 and the maximum is 100. |
| `GET /reports/{report_id}` | Returns metadata including page count, size, SHA-256 and source record IDs. |
| `GET /reports/{report_id}/download` | Returns an authenticated PDF or CSV attachment with a matching filename and content type. |
| `POST /evidence` | Accepts multipart fields `kind` and `file`. Supported media types are JPEG, PNG, WebP and PDF with matching file signatures. The maximum file size is 10 MiB. |
| `GET /evidence/{evidence_id}/download` | Returns the worker's original evidence as an attachment. |
| `POST /evidence/{evidence_id}/extract` | Requires current `store_wage_records` consent and runs budgeted model extraction when available. Returns `payment` with proposed fields and `model_calls`. The worker reviews the proposal before submitting a separate diary write. |
| `GET /account/export` | Returns JSON account data, including Phase 3 records and artifact metadata. |
| `GET /account/export?format=zip` | Streams a ZIP containing `account.json` and the worker's private evidence and report files. |
| `DELETE /account` | Uses the existing confirmation phrase and deletes Phase 3 documents and private object prefixes. |

```json
{"kind":"monthly_earnings","start":"2026-11-01","end":"2026-11-29","language":"ur","script":"roman","include_worker_name":false}
```

```shell
curl -X POST "$API/api/v1/evidence" -H "Authorization: Bearer $ID_TOKEN" \
  -H "Idempotency-Key: evidence-2026-11-29-01" \
  -F "kind=salary_receipt" -F "file=@receipt.pdf;type=application/pdf"
```

Use an evidence ID in a diary request's `evidence_ids` to reference an uploaded file. Deduplication is scoped to the worker and file SHA-256. Reports and evidence use private object storage. Use the authenticated download route for bytes. Missing or inaccessible objects return `404 NOT_FOUND`. Oversized uploads return `413 VALIDATION_ERROR` and unsupported file types return `415 VALIDATION_ERROR`. Equivalent report or evidence uploads can return 200 on replay. Retry metadata failures with the original key. An in-flight upload may briefly return 409. The scheduler reconciles staged objects after one hour and retains any object referenced by committed metadata. If downloads or ZIP exports fail due to unavailable storage, retry without starting a new create.

Report creates accept `?format=pdf` (default) or `?format=csv`. Use a distinct create key for each format. Report metadata includes `format`. CSV has `pages: 0`, UTF-8 text with a BOM, stable machine-readable column names and blank cells for unavailable amounts. Its period, day and finding rows come from the saved ledger snapshot. A byte-size or checksum mismatch returns `503 STORAGE_UNAVAILABLE` from the download route. ZIP exports preserve the file extension and verify each report's checksum.

Reminder creates accept the seven wage and diary reminder kinds. Case and complaint reminders originate from their source workflows. Quiet mode and wage-consent withdrawal suppress new diary reminders and alert notifications. Alert status and notification read state are independent. An alert notification's `source_id` is the alert ID to open.

Model generation reserves possible spend before dispatch. A request whose estimated upper bound exceeds its budget, or whose provider/model price is unavailable, returns `BUDGET_EXCEEDED`. PDFs use a conservative model context bound because compressed size is insufficient to establish their maximum input tokens. This can require a higher configured request cap. The shared rate limiter rejects provider-facing requests, evidence uploads and offline sync with `STORAGE_UNAVAILABLE` if it cannot enforce the shared limit. Other routes retain the process-local limit during a shared-storage outage.

### Scheduled jobs

`POST /internal/jobs/run-due` uses the root path and accepts an optional `limit` from 1 to 200. The default is 50. The caller supplies a Google-signed OIDC bearer token for `SCHEDULER_AUDIENCE` whose verified email equals `SCHEDULER_SERVICE_ACCOUNT`. The response contains reminder counts, `monitored_users` and `monitoring_failed`. Worker credentials cannot authorize this route. Each recorded job has a durable monitoring deadline for the next Pakistan date. Scheduler invocations claim due jobs independently of notification settings and retry expired leases after five minutes. Existing jobs and agreement versions are seeded in bounded pages. The same endpoint collects expired artifact stages and performs a delayed object sweep for deleted accounts.

Production artifact operations require `EVIDENCE_BUCKET` configured with private bucket access and an application identity authorized to upload, read, list and delete object versions. Firestore uses the indexes in [firestore.indexes.json](../firestore.indexes.json). A local run uses `.local_data/objects` when a bucket is unset. The scheduler and bucket are configured outside this application.

## Phase 4/5 rights and resolution

Verified locally on 2026-11-30. Examples below show request bodies and selected fields within `data`. Paths use the `/api/v1` prefix and responses use the v1 envelope unless the table specifies a file. Replace sample IDs with IDs returned to the signed-in worker. Use decimal strings for money. PDF languages are `ur` and `en`. For screen copy, Urdu supports native and Roman scripts, and Punjabi replies use Shahmukhi.

### Rights and worker protection

| Request example | Response example (HTTP 200) |
| --- | --- |
| `GET /rights?q=harassment&jurisdiction=punjab&limit=5` | `{"items":[{"provision":{…},"citation":{"verification_status":"verified",…},"score":…}],"next_offset":null}` |
| `GET /rights/sources?jurisdiction=punjab&include_unverified=true` | `{"items":[{"source_id":"pb-minimum-wage-2025","verification_status":"unverified",…}],"next_offset":null}` |
| `GET /rights/minimum-wage?jurisdiction=punjab&on_date=2026-11-30` | `data: null` with the current registry. A verified match returns rates, the covered category, effective dates and citation. |
| `POST /rights/ask` with `{"session_id":"session-example","text":"میری پوری اجرت نہیں ملی","client_language":"ur","client_script":"native"}` | `{"language":"ur","script":"native","results":[{"data":{"answer":{"jurisdiction":"punjab","claims":[{"kind":"general_guidance","citations":[],…}],"disclaimer":"…","model_calls":0}}}],"execution":{"model_calls":0,…},…}` |
| `GET /rights/check?start=2026-11-27&end=2026-11-27&employment_id=job-example` | Preview with `{"employment_id":"job-example","facts":{…},"concerns":[{"basis":"contractual",…}],"concern_text":{…},"missing_text":{…},"next_action_text":{…},"model_calls":0,…}`. |
| `POST /rights/check` with `{"start":"2026-11-27","end":"2026-11-27","employment_id":"job-example","language":"ur"}` | The same view, with a saved `assessment_id` that an investigation can use. |
| `GET /protection/resources?jurisdiction=punjab&topic=wage_payment` | `{"items":[],"next_offset":null}` for the current Punjab wage registry. Other topics may return verified authority records. |
| `POST /protection/assess` with `{"issues":["unpaid_wages"],"immediate_danger":false,"jurisdiction":"punjab"}` | `{"urgent":false,"referrals":[],"question_text":{…},"option_text":{…},"documentation_tip_text":{…},"model_calls":0,…}` |

Search accepts `topic` and `on_date`. Registry lists support `limit` (1–100) and `offset`. Follow `next_offset` until null. Unverified source metadata is available for review only. In rights answers, display claim types with their own labels and use each citation’s official URL, jurisdiction, section, effective and verification dates where present. `/rights/ask` accepts `source: "voice_transcript"` and returns the standard agent result. Urgent safety triggers may return safety guidance in place of `data.answer`. The direct ask path can make one phrasing call after verified retrieval. Rights checks require wage-record consent. A missing or foreign session or job yields 404, a missing consent yields 403, and invalid dates or filters yield 422.

### Employment contract drafts

| Request example | Response example |
| --- | --- |
| `POST /contracts/generate` with the body below | 201, `{"contract_id":"contract-example","status":"draft","current_version":1,"versions":[{"version":1,"language":"ur","content_sha256":"…","fields":{…}}],…}` |
| `GET /contracts?limit=20` | 200, `[{"contract_id":"contract-example","status":"draft","current_version":1,…}]` |
| `GET /contracts/contract-example` | 200, contract with its `versions` and optional `evidence_id`. |
| `PATCH /contracts/contract-example` with `{"base_version":1,"fields":{"job_title":"Senior helper"}}` | 200, `{"current_version":2,"versions":[{"version":1,…},{"version":2,…}],…}` |
| `GET /contracts/contract-example/pdf?version=2` | 200, `application/pdf` attachment starting with `%PDF-`. |
| `POST /contracts/contract-example/to-evidence` with no body | 200, `{"evidence_id":"evidence-example","category":"employment_contract","sha256":"…"}`. |
| `GET /contracts/contract-example/explanation?language=pa` | 200, `{"language":"pa","script":"native","direction":"rtl","text":"…"}`. |

```json
{
  "language": "ur",
  "employment_id": "job-example",
  "fields": {
    "worker_name": "Sample Worker",
    "employer_name": "Sample Workshop",
    "job_title": "Helper",
    "work_location": "Sample work site",
    "pay_arrangement": "daily",
    "rate_pkr": "1200.00",
    "payment_schedule": "Daily",
    "start_date": "2026-11-27"
  }
}
```

An owned job and terms can prefill omitted fields when employment consent is active. A generated contract remains an unsigned draft. `GET /contracts` has a maximum limit of 50. The PDF defaults to the current version. Upload to the vault requires wage-record consent (403 if absent). An unknown ID or PDF version returns 404, a stale `base_version` returns 409, and incomplete or invalid fields return 422.

### Evidence vault and document extraction

| Request example | Response example |
| --- | --- |
| `POST /evidence/upload` or `POST /evidence` with multipart `file=@receipt.png;type=image/png`, `category=salary_receipt`, optional `title`, and an `Idempotency-Key` header | 201 for a new object or 200 for an active duplicate. `{"evidence_id":"evidence-example","category":"salary_receipt","content_type":"image/png","scan_status":"not_scanned","sha256":"…","retention_until":"…",…}` |
| `GET /evidence?category=salary_receipt&limit=20` | 200, `{"items":[{"evidence_id":"evidence-example",…}],"next_cursor":null}`. Repeat with `cursor` if provided. |
| `GET /evidence/evidence-example` | 200, evidence metadata with `extraction_ids`, `case_ids` and up to 20 entries in `access_history`. |
| `GET /evidence/evidence-example/url` | 200, `{"url":"/api/v1/evidence/evidence-example/download?token=…","expires_in":300}` or a signed GCS URL. |
| `GET /evidence/evidence-example/download?token=…` | 200, original file as an attachment with its validated media type. Send the bearer credential on app URLs. |
| `DELETE /evidence/evidence-example` | 200, `data: null`. |
| `POST /evidence/analyse` with `{"evidence_id":"evidence-example"}` | 201, `{"extraction_id":"extraction-example","evidence_id":"evidence-example","status":"proposed","model_calls":1,"fields":[{"name":"payment_amount","value":"800.00","readable":true,"confidence":"high","review":"proposed",…}],"authenticity_note":"…",…}`. |
| `GET /evidence/extractions/extraction-example` | 200, saved extraction and field review state. |
| `POST /evidence/extractions/extraction-example/review` with `{"fields":[{"field_index":0,"decision":"corrected","corrected_value":"800.00"}]}` | 200, saved extraction. The reviewed field has `review: "corrected"`. Overall `status` becomes `reviewed` once every field has a decision. |
| `POST /evidence/evidence-example/extract` with no body (Phase 3 payment-only flow) | 200, `{"payment":{"amount_pkr":"800.00",…},"model_calls":1}`. |

Category mode accepts JPEG, PNG, WebP, PDF, UTF-8 text, MP3, M4A, Ogg audio and WAV up to 20 MiB. Legacy `kind` uploads use Phase 3 limits and response fields. See the categories, signing and access history details in [Evidence vault and cases](EVIDENCE_AND_CASES.md). Upload, analysis and extraction review require wage-record consent. Decisions are `confirmed`, `corrected` or `rejected`, with a corrected value required only for corrections. The worker can review in batches. Review makes no wage write and dispatches zero model calls. The stored extraction’s `model_calls` still describes its original analysis. Expired app tokens, foreign resources and deleted evidence return 404. A reused upload key or a conflicting review returns 409. Oversize uploads return 413, unsupported or mismatched media return 415, and invalid inputs return 422. Model output can fail with 502. Provider or storage outages can return 503.

### Investigations, complaint review and handoff

| Request example | Response example |
| --- | --- |
| `POST /complaints/investigate` with `{"employment_id":"job-example","issue":"unpaid_wages","start":"2026-11-27","end":"2026-11-27","evidence_ids":["evidence-example"]}` | 201, `{"investigation_id":"investigation-example","outstanding_pkr":"400.00","evidence_ids":["evidence-example"],"confirmed":[…],"unverified":[…],"calculations":[…],"legal_references":[],"model_calls":0,…}`. |
| `POST /complaints/generate` with `Idempotency-Key: complaint-example-1` and `{"investigation_id":"investigation-example","language":"ur","overrides":{"worker_name":"Sample Worker","employer_name":"Sample Workshop"}}` | 201, `{"complaint_id":"complaint-example","status":"awaiting_review","current_version":1,"version_lock":0,"approval":null,"authority":null,"versions":[…],…}`. |
| `GET /complaints?limit=20` | 200, `[{"complaint_id":"complaint-example","status":"awaiting_review",…}]`. |
| `GET /complaints/complaint-example` | 200, complaint history with `status`, `current_version`, `version_lock`, `approval` and `authority`. |
| `PATCH /complaints/complaint-example` with `{"base_lock":0,"patch":{"requested_resolution":"Please pay the outstanding amount."}}` | 200, `{"status":"awaiting_review","current_version":2,"version_lock":1,"approval":null,…}`. |
| `POST /complaints/complaint-example/approve` with `{"version":2,"content_sha256":"<64 lowercase hex characters from version 2>"}` | 200, `{"status":"approved","approval":{"version":2,"content_sha256":"…","approved_at":"…"},"case_id":"case-example",…}`. |
| `GET /complaints/complaint-example/pdf?version=2` | 200, private `application/pdf` attachment for the selected version. |
| `GET /complaints/complaint-example/explanation?language=pa` | 200, `{"language":"pa","script":"native","direction":"rtl","text":"…"}`. |
| `POST /complaints/complaint-example/handoff` with `{"version":2,"content_sha256":"<approved hash>","action":"portal_opened","authority_id":"<approved verified authority ID>"}` | 200, `{"status":"portal_opened","authority":{…},…}` when the approved authority has a verified portal. With no verified portal, 422 with `VALIDATION_ERROR` and the message “No verified portal is available for this complaint.” |
| `POST /complaints/complaint-example/handoff` with `{"version":2,"content_sha256":"<approved hash>","action":"submission_confirmed_by_user"}` for a complaint with no assigned authority | 200, `{"status":"submission_confirmed","submitted_version":2,"authority":null,…}`. This records the worker’s explicit report. |
| `POST /complaints/complaint-example/reference` with `{"version":2,"content_sha256":"<submitted hash>","official_reference":"DEMO-REF-001"}` after that confirmation | 200, `{"status":"reference_received","submitted_version":2,"official_reference":"DEMO-REF-001",…}`. |

Investigation accepts an `assessment_id` from a saved check for the same job and dates. That check appears in the dated `historical_assessment` field. Current assessment findings and complaint calculations come from current inputs, including dated payment timing. Send `evidence_ids` to select artifacts explicitly or use the contributing records’ evidence links. The optional `user_account` supports up to 2,000 characters. Amounts in `calculations` have record IDs and provenance. An incomplete ledger can yield `outstanding_pkr: null`. Wage-record consent is required for investigation. [Complaints](COMPLAINTS.md)

The review lock protects edits. Handoff and reference requests require the approved version and exact digest. The handoff actions are `portal_opened`, `handoff_attempted` and `submission_confirmed_by_user`. Use the reference route for a worker-entered reference. Both routes accept an optional `note`. Pass the approved `authority_id` when one is assigned. If none is assigned, omit it for submission confirmation and reference. A portal event leaves the case at `not_submitted`. Before submission, the latest approval updates the case version. After submission, `submitted_version`, `status` and `official_reference` follow the submitted document while `current_version` and `approval` describe the amendment. References use the submitted version’s binding. Stale locks, version or digest mismatches, and invalid transitions yield 409. Handoff before approval yields 403.

Complaint generation binds `Idempotency-Key` to the request fields. Exact retries reuse the committed complaint and the defaults captured in its first version. Different requests under the same key yield 409.

### Cases, reminders and export

| Request example | Response example |
| --- | --- |
| `GET /cases?status=active&limit=20&include_timeline=true` | 200, `[{"case_id":"case-example","internal_status":"open","external_status":"reference_received","external_status_source":"user","official_reference":"DEMO-REF-001","timeline":[{"kind":"reference_recorded",…}],…}]`. |
| `GET /cases/case-example` | 200, the same case detail, always including `timeline`. |
| `POST /cases/case-example/evidence` with `{"evidence_id":"evidence-example"}` | 200, case including `{"evidence_ids":["evidence-example"],…}`. |
| `POST /cases/case-example/follow-up` with `Idempotency-Key: follow-up-example-1` and `{"note":"The office asked for wage records","follow_up_date":"2026-12-03","documents_requested":true}` | 200, case with `{"next_follow_up":"2026-12-03",…}`. |
| `POST /cases/case-example/status` with `{"status":"resolved","resolution":"Payment recorded by the worker."}` | 200, case with `{"internal_status":"resolved",…}`. |
| `POST /cases/case-example/external` with `{"status":"under_review","note":"The worker reports receiving an update."}` | 200, case with `{"external_status":"under_review","external_status_source":"user",…}`. |
| `GET /cases/case-example/report?language=ur` | 200, `application/pdf` attachment using the approved complaint version linked to this case. |
| `DELETE /cases/case-example` | 200, `data: null`. |
| `GET /notifications?unread_only=true` | 200, `[{"message_key":"case_follow_up","title":"…","body":"…",…}]` after eligible scheduler runs. |
| `GET /account/export` | 200, account data grouped by collection, including the Phase 4/5 documents and audit records. |
| `GET /account/export?format=zip` | 200, ZIP attachment with `account.json`, active evidence, stored wage reports and PDFs for all saved contract and complaint versions. |
| `DELETE /account` with `{"confirmation":"DELETE MY ACCOUNT"}` | 200, deletion result for the caller’s data and private files. |

Case lists default to summary rows and support `status=active|resolved` and `limit` from 1 to 200. The case detail, opt-in list timeline and report use the most recent 200 events. The report lists the pinned complaint’s attachments and case-only attachments, with metadata availability, evidence IDs and available integrity prefixes. Timeline entries include their parameters and complaint version when recorded.

The external route records progress reported by the worker. For a submission or reference report through the case, include the pinned complaint’s `version` and `content_sha256`. Worker-reported `under_review` and `resolved` and internal case closure also update the complaint. Internal case resolution leaves authority status independent.

Follow-up keys are scoped to a case. An exact retry returns the case snapshot from the original operation, including after the case advances or the date passes. Use a new key for a new note or document request. Reusing a key with a changed note, date or document request yields 409. Foreign IDs return 404, stale writes and invalid transitions return 409, and invalid input such as a past date on a new follow-up returns 422. The shared scheduler delivers approval, incomplete-complaint, missing-evidence, follow-up and documents-requested notifications. [Evidence vault and cases](EVIDENCE_AND_CASES.md)
