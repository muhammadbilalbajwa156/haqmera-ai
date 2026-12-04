# HaqMera frontend integration

Use `/api/v1` for worker requests. The examples below show request bodies and selected fields from the response's `data`. In production, wait for Firebase Auth to restore or establish the signed-in user before making any worker request. Use the same Firebase project as the backend. On the web, use a same-origin proxy or a configured CORS origin. The API exposes ETag and X-Next-Cursor to allowed origins. [Full API contract](API_CONTRACT.md)

A fresh signed-out launch can show screen 1 and select a language locally. Screen 3 comes next in the actual request flow. Once authenticated, resume screen 2 for an incomplete draft or open screen 4 for a completed account. Screens 5 and 6 are available from the dashboard. All backend onboarding, greeting and preferences operations require the Firebase ID token.

## 1. Welcome & Language Selection

1. Render a local Urdu-first welcome and the three choices **اردو**, **پنجابی**, **English**. A signed-out language pick changes the local UI and can seed a new draft after sign-in.
2. When Firebase has a user, load `GET /preferences` and `GET /onboarding/status`. Use the draft's returned `localisation` when resuming onboarding. If language selection belongs to the current draft, use `POST /onboarding/start` for a new draft or `POST /onboarding/respond` with `{"step":"language","value":"ur"}` for an existing draft. A choice passed to start does not overwrite a resumed draft.
3. For a signed-in app open, send `POST /assistant/greeting` once. Render an `onboarding_required` greeting in the welcome or onboarding UI and map `open_onboarding` to screen 2. The same response and lifecycle rules apply on screen 4.

```json
{"event":"app_open","client_platform":"web"}
```

```json
{"reason":"onboarding_required","speak":true,"text":"السلام علیکم! میں حق میرا ہوں۔ آپ کون سی زبان بولنا پسند کرتے ہیں؟ اردو، پنجابی یا انگریزی؟","requires_user_gesture":true,"fallback_prompt":"سننے کے لیے یہاں دبائیں","recommendations":[{"action":"open_onboarding","label":"تعارف مکمل کریں"}]}
```

Keep the local language picker usable while auth restores. While saving a pick to an active draft, disable repeated submits and show the returned question when ready. On validation failure keep the selection. On service errors the local picker and sign-in screen remain usable. The welcome works as text when audio is blocked or unsupported.

## 2. Personal Onboarding

1. After sign-in, read `GET /onboarding/status`. On `not_started`, call `POST /onboarding/start` with `{"language":"ur"}` if the user selected Urdu on screen 1, or `{}` to let the backend choose the first question. Resume `in_progress` at its returned step and `awaiting_confirmation` at review. Use `restart: true` only if the user explicitly wants to start over.
2. Render `question`, `input_kind`, `options`, `optional` and the `answered`/`total` progress. Use the supplied option values. Some text questions offer suggestions alongside free text. Show `speak_text` as the audio prompt where speech is supported. For a tap or form, send a structured `value`. For typing or device recognition, send `text` up to 500 characters. For a skipped optional question, send `{"step":"employer","skip":true}`.
3. Submit one answer at a time with `POST /onboarding/respond`. Keep the last input while awaiting the response. Render `data.error` inline if present even on HTTP 200, and take the next question from `data.step`. Use `understood` to display what was accepted, and send an explicit `step` when correcting an earlier answer. Send the last turn's `ETag` as `If-Match` on answer and approval. On HTTP 409 or a lost response, reload `GET /onboarding/status` and show the current draft before retrying an edit or approval.

```json
{"step":"name","text":"علی"}
```

```json
{"status":"in_progress","step":"occupation","question":"آپ کیا کام کرتے ہیں؟","input_kind":"text","answered":1,"total":11,"summary":{"نام":"علی"},"understood":{"name":"علی"},"error":null,"model_calls":0}
```

4. At review, render the localized `summary` and allow corrections. Ask separately for permission to store profile details and employment details. Both are required to finish. Wage records and conversation history are optional permissions. If a required choice is declined, leave the draft available for editing and withhold approval. To return to editing, send `{"approved":false}` to `POST /onboarding/confirm`. Only submit approval after the user approves the review and grants the required categories. A `403 CONSENT_REQUIRED` keeps the user at review. A `422 VALIDATION_ERROR` after an ambiguous review state calls for a status refresh.
5. Submit `POST /onboarding/confirm` with explicit choices. Hold the save button while the request runs. On `completed`, refresh profile, preferences and employment as needed and proceed to screen 4.

```json
{"approved":true,"consents":{"store_profile_details":true,"store_employment_details":true,"store_wage_records":true,"store_conversation_history":false}}
```

```json
{"status":"completed","step":"review","question":"شکریہ! آپ کی معلومات محفوظ ہو گئیں۔ اب آپ اپنی دیہاڑی درج کر سکتے ہیں۔"}
```

Microphone capture is optional and requires device permission. Send an Opus recording of up to 15 seconds as the `audio` multipart file to `POST /onboarding/voice`, with an optional `step` and the latest `ETag` in `If-Match`. Play the returned `speak_text` in the draft language, including localized retries when `data.error` is set. Use optional `heard` to show the transcript. Keep typed and structured inputs available for retries or when microphone permission is declined.

On review, play the full `speak_text` so the worker hears their answers and the question granting permission to save profile and work details. When the voice turn returns `review_decision: "approve"`, send `POST /onboarding/confirm` with that turn's ETag, `approved: true`, and `consents: {"store_profile_details":true,"store_employment_details":true}`. For `"change"`, follow the returned step and question. The worker can also use the screen's explicit approval controls.

`POST /assistant/speech` with `{"source":"onboarding_question"}` reads the current draft question or review in the draft language and uses the saved voice persona. Use visible text when synthesis is blocked by quiet mode or the request budget. Punjabi synthesis still requires opting into the experimental voice.

## 3. Login & Registration

Firebase Auth handles account creation, sign-in and password reset entirely on the client. The HaqMera backend receives the Firebase ID token as `Authorization: Bearer <id-token>`. Passwords, reset credentials and SMS codes stay in Firebase SDK flows. Use HTTPS. [Firebase ID tokens](https://firebase.google.com/docs/auth/admin/verify-id-tokens)

| Method | Web SDK flow |
| --- | --- |
| Email | Call `createUserWithEmailAndPassword(auth, email, password)` for registration or `signInWithEmailAndPassword(auth, email, password)` for login. [Firebase email and password](https://firebase.google.com/docs/auth/web/password-auth) |
| Google | Use `GoogleAuthProvider` with `signInWithPopup` or `signInWithRedirect` when configured. [Firebase Google sign-in](https://firebase.google.com/docs/auth/web/google-signin) |
| Phone | Show only if configured. Use `signInWithPhoneNumber(auth, phoneNumber, verifier)` with the web reCAPTCHA verifier, then call `confirmationResult.confirm(code)`. [Firebase phone sign-in](https://firebase.google.com/docs/auth/web/phone-auth) |
| Password reset | Call `sendPasswordResetEmail(auth, email)` and show “If this address can receive a reset email, check your inbox.” [Firebase user management](https://firebase.google.com/docs/auth/web/manage-users) |

Wait for `onAuthStateChanged` and retrieve the signed-in user's ID token with `getIdToken`. Hold the active submit button during login, registration, SMS verification or reset. Handle Firebase SDK errors on this screen. For rejected credentials show a generic sign-in failure with a reset option. For a closed Google popup restore the sign-in choices. For an invalid or expired SMS code offer correction or request a new code. For Firebase throttling or a network error show a retry state and preserve the address or method selection. [Firebase JavaScript Auth reference](https://firebase.google.com/docs/reference/js/auth)

The first backend calls after authentication are `GET /preferences` and `GET /onboarding/status`, with the token. An excerpt of the status response for a new account is `{"status":"not_started","step":"language","input_kind":"choice"}`. Use screen 2 to establish HaqMera's profile. A `404` from `GET /profile` can be normal before it is created.

For a rejected ID token, try one token refresh on `UNAUTHENTICATED` and send the same request again, keeping any original idempotency key. If Firebase cannot refresh or auth fails again, return to login. Treat HTTP 503 `INTERNAL_ERROR` during verification as a service outage and preserve the signed-in state.

## 4. Main Dashboard

1. On authenticated app open send `POST /assistant/greeting` with `event: "app_open"`. Send `event: "foreground"` on a genuine return to the foreground using the platform's lifecycle event. Coalesce duplicate lifecycle events across screens and avoid background polling. Send the actual `client_platform`. Omit `local_date` so the server uses Pakistan's date for the briefing.
2. Render `text`, facts and available recommendations as they arrive. Let other dashboard data load independently. Use `GET /wages` for history, `GET /wages/summary` for totals, and `GET /preferences` for display settings. Pass the `X-Next-Cursor` value as `cursor` and keep the date filters fixed while paging. Use `GET /wages/entries/{entry_id}` to open an entry. Pass inclusive `start` and `end` when a period is needed. Compute local work dates using `Asia/Karachi`.
3. Map `record_wage` to the direct wage form or the explicit agent action, `wage_check` to the wage summary or explicit analysis action, and `review_pending` to the pending confirmations view. Query `GET /assistant/memory?categories=pending_actions` and use the confirmation's own `session_id` with `POST /agent/confirm`. A fresh result can be `{"pending_actions":[]}`.
4. Check `store_wage_records` consent before saving a user-entered wage. Grant it only after the user agrees through `PATCH /profile/consents`. Submit `POST /wages` with a new `Idempotency-Key` per intended entry and keep that key through retries. Show progress on the submit button, keep the draft on a failure, and refresh wages on success.

```json
{"work_date":"2026-11-29","amount_received_pkr":"800.00","hours_worked":"8"}
```

```json
{"work_date":"2026-11-29","amount_received_pkr":"800.00","hours_worked":"8","currency":"PKR"}
```

### Greeting playback and listening

- Always display `text`. Play audio only when `speak` is true, the language and device support it, and the app permits playback. With `requires_user_gesture: true` display `fallback_prompt` as the tap-to-hear control. Also show that control if autoplay is blocked at runtime. The server can mark a briefing as spoken before the browser plays it. Keep the original response available for the tap.
- Request `POST /assistant/speech` with `{"source":"greeting"}` when starting playback. It generates a fresh manual-replay briefing and returns a base64 MP3. The greeting response itself provides text and playback policy. To explicitly replay the briefing, the frontend can request `event: "manual_replay"` and follow the new policy. The automatic settings and frequency checks apply to returning users. Quiet mode suppresses playback and follow-up listening. Apply quiet mode to client-initiated speech too and stop playback or capture when the user enables it.
- After playback, start one optional listening turn if `listen.enabled` is true, a supported device recognizer is available and the user permits microphone access. Follow `listen.timeout_seconds` for the listening window and `end_of_speech_silence_ms` for end-of-speech detection. The current response specifies 1,500 ms of trailing silence and `max_turns: 1`. With `end_session_on_silence: true`, stop recognition on silence or timeout and return to idle. Submit only a non-empty finalized transcript. End the client listening interaction without deleting the backend conversation session. Stop capture on cancellation, sign-out or when the app goes into the background.
- `quiet_mode`, `disabled`, `duplicate` and `frequency` are successful greeting decisions. Show text and skip audio and automatic listening when `speak` is false. If greeting or TTS fails, leave the dashboard and manual actions usable.

### App tour

Call `GET /assistant/tour` when opening the tour and use the saved `current_index`. Show the selected step and its action with text available immediately. On play, pause, next, previous, replay, skip or complete, send `POST /assistant/tour/progress` and render the updated view. Disable repeat clicks while advancing and reload the view after an ambiguous result. For audio, send the returned step index to `POST /assistant/speech` with `source: "tour_step"`. Use text while audio loads or when TTS is unavailable. The rights, complaint and nearby-help tour actions open the corresponding Phase 8 screens.

```json
{"action":"play","index":0}
```

```json
{"state":"playing","current_index":0,"version":"2026-12-02.1"}
```

### Phase 3 dashboard data

Load `GET /wages/analysis?start=YYYY-MM-DD&end=YYYY-MM-DD&granularity=day` for each selected job and date range.
Use `series` for charts and `totals` for balances. Render an empty state when `has_records` is false. An
incomplete calculation can still include recorded payments and days. Preserve `null` totals and display the
worker-facing explanation for missing agreement fields. Use `GET /wages/discrepancies` for shortfall cards and
`GET /alerts?status=active` for the active alert count. Use the legacy wage routes for previously captured daily pay.

## 5. Live AI Assistant

Use the [Phase 6 voice protocol](#phase-6-voice) for real-time voice. Keep the turn-based text and device-transcript routes available as fallback. The Phase 1 SSE endpoint streams execution events.

1. Create a session with `POST /sessions` (no body, HTTP 201) and keep `data.session_id` scoped to the signed-in user. To resume a known session, call `GET /sessions/{session_id}`. If the session is missing, create one. History is bounded and only available when the user enabled `store_conversation_history`.
2. On send, call `POST /assistant/message`. Show the pending turn and block duplicate sends. Use a typed action such as `GENERAL_HELP` or `DAILY_WAGE_RECORD` for buttons. Send recognized speech as `source: "voice_transcript"`. Request microphone permission when the user enters a recording interaction. Show an active recording indicator and stop control. If permission is blocked or recognition is unsupported, show “Type your message instead.”
3. Render `data.message` and check `data.status` plus per-result status, error code, warnings and follow-up fields. Use an allowlist for known UI actions. `contact_human` is emergency guidance and can show the returned police and rescue numbers as call options. `needs_clarification` shows the returned question or missing fields, `partial_success` shows available data with the remaining inputs, and `unsupported` keeps the user in the assistant with available actions. For `failed`, `permission_denied` and `feature_not_implemented`, use the result error code.

```json
{"session_id":"154accddda0c4a55afa23a86a7cfd273","action":"GENERAL_HELP","client_language":"ur"}
```

```json
{"status":"success","language":"ur","script":"native","message":"اپنی دیہاڑی درج کریں، پچھلی ادائیگیاں دیکھیں یا اپنا پروفائل بدلیں۔","pending_confirmation":null}
```

4. For `needs_confirmation`, display `pending_confirmation.change.summary_for_user` and the proposed values with Approve and Decline. Use `POST /agent/confirm` with `{"session_id":"<session-id>","confirmation_id":"<confirmation-id>","approved":true}` and an `Idempotency-Key` for that decision. Send `approved: false` if declined. Hold the controls while waiting. After expiry, request a fresh proposal. For an ambiguous approval retry with the original key and identical decision, then check wage history if needed. Create a new key for a new decision after correcting a definitive failure.

### Diary and reminder confirmations

Render the summary and reviewable fields for `diary_record_create` and `reminder_set`. A compound attendance and
payment proposal can contain several records that the worker reviews together. Submit the existing confirmation
request using the proposal's session and confirmation IDs. After approval refresh HaqDiary, the wage analysis and
alerts, or reminders as appropriate. A proposal or an evidence extraction does not create a diary item. Use
`ATTENDANCE_RECORD`, `ALERTS_REVIEW`, `REMINDER_SETUP` and `REPORT_REQUEST` for their available assistant affordances.
For a report suggestion, render the report form with the provided dates and wait for the worker's explicit submit.

## 6. Profile & Settings

1. Load `GET /profile`, `GET /preferences`, and `GET /employment`. Use separate loading and error states so a missing profile or job list does not hide preferences. Edit the name through `PATCH /profile` with the profile ETag as `If-Match` and `store_profile_details` consent. Use `PATCH /profile/consents` for explicit grants or withdrawals. A grant is per data category. Use the account routes to export or remove existing records.
2. Save language, script, accessibility, text size, voice-first, voice persona, greeting frequency, quiet mode and listening timeout through `PATCH /preferences`. Apply the returned preferences and `localisation`. Text size values are `normal`, `large` and `extra_large`. Accessibility modes are `standard`, `low_literacy` and `screen_reader`. Assistant voice values are `female` and `male`. Ask whether the user wants returning-user spoken briefings and persist the setting as `auto_greeting`.
3. Use `POST /employment` for a new job and `PATCH /employment/{employment_id}` for an existing job. Employment consent is required for both writes. Send a job's `version` as a quoted `If-Match` for updates. On `CONFLICT`, reload the job list and offer to reapply the edit. Keep the form open with its values during save or retry.

```json
{"language":"ur","script":"roman","quiet_mode":true}
```

```json
{"preferences":{"language":"ur","script":"roman","language_confirmed":true,"quiet_mode":true},"localisation":{"language":"ur","script":"roman","direction":"ltr","font_hint":"latin"}}
```

4. For account data, call `GET /account/export` and offer the returned export data as a private JSON download. Firestore paginates the account snapshot across all exported collections. Offer the ZIP export when the worker wants the underlying report and evidence files. Show progress, then show a retry control if the download fails.
5. For account deletion, explain the permanent removal and offer a separate export action. Require the user to type the exact phrase **`DELETE MY ACCOUNT`**, including when the surrounding UI uses Urdu or Punjabi. Use an LTR input for this phrase. After the user explicitly submits, call `DELETE /account` with the bearer token and JSON body below. Show progress with the action disabled. On success, report the Firebase account removal using `auth_account_deleted`, sign out locally, clear account-specific client state and return to Welcome. If the backend reports an auth-service error, it may already have removed the stored records. Preserve that distinction in the error UI and avoid claiming the sign-in account was deleted.

```json
{"confirmation":"DELETE MY ACCOUNT"}
```

```json
{"deleted_collections":["activity","employment","profile"],"auth_account_deleted":false}
```

6. For logout, call Firebase `signOut(auth)`, cancel any playback or capture, and clear account-specific client state. If the user chooses “Sign out everywhere,” first send `POST /account/logout-all` with no body while the ID token is available. In Firebase mode the response is `{"revoked":true}`. This revokes refresh tokens. A second backend instance can reuse a previously verified token for up to 15 seconds. If revocation returns HTTP 503, report that separately from local sign-out. [Firebase session management](https://firebase.google.com/docs/auth/admin/manage-sessions)

### Reminders and private account files

Use `GET /reminders` to display enabled states and next runs. Submit a keyed `POST /reminders` for a new reminder.
Save an explicit toggle or schedule edit through `PATCH /reminders/{reminder_id}`. Display the configured time in
Pakistan local time and show a retry state on conflict. Use `GET /account/export?format=zip` for an authenticated
archive containing account JSON, evidence and PDFs. Treat files and metadata as private, including while the download
is in progress. Successful account deletion removes the worker's saved object data along with account documents.

## 7. HaqDiary & Wage Management

Separate attendance, payment, advance, deduction, overtime, holiday, absence and note inputs by record kind. Use the
selected `employment_id` for each job. Save wage agreements through the versioned `/employment/{employment_id}/terms`
routes. Show the effective date and terms together before saving a new version.

- Use `POST /diary/records` for general entry and `/attendance` or `/overtime` for the focused views. Read the typed
  record, version and ETag after saving. Send the ETag or base version on correction or deletion. Reload stale records
  and show the changed fields before trying a new edit. Paginate diary, attendance and overtime with the X-Next-Cursor response header and the cursor query parameter.
- Use `GET /wages/analysis` for period totals and charts. A worker can explicitly request `POST /wages/investigate`
  for current calculation and findings. Label results as contractual calculations and show record gaps distinctly.
- Upload evidence through the multipart endpoint. Request extraction only after a worker chooses that action.
  Show candidate amounts and dates in an editable review. Link the uploaded evidence ID in the approved diary write.
  Render notes and extracted text as plain text.
- Choose the report kind, period and format. Submit `POST /reports/wages` or `POST /reports/attendance` with a
  create key and `?format=pdf` or `?format=csv`. Let the worker choose whether to include their profile name.
  Reopen saved reports through `GET /reports` and pass `data.next_cursor` to load another page. Download the
  selected report through the authenticated `/reports/{report_id}/download` route. Read the response content
  type and extension, keep the blob private and revoke temporary object URLs when finished.

## 8. Notifications & Alerts

Show active and read alerts using `GET /alerts` and the returned display copy. Open `GET /alerts/{alert_id}` for
details and pass its record references into the user's diary view. Mark read or dismiss through the explicit POST
action when the worker chooses it. Refresh the active list after a diary write. Show in-app notifications from
`GET /notifications`. Use `POST /notifications/{notification_id}/read` to mark an item read. For an alert
notification, pass `source_id` to the alert detail route. Keep the notification read state separate from the
alert's read or dismissed state.

## 9. Agent Observatory

Use `GET /executions/{request_id}` for the current worker's execution details when the assistant returned that ID.
The developer screen calls `GET /dev/observability/summary` and `GET /dev/traces/recent?limit=25` only with the
developer claim on a backend with `ENABLE_AGENT_OBSERVATORY=true` or development endpoints enabled. Display returned
tool status, latency, call counts, outcome counts and model usage. Label figures as recent for the serving instance. Empty or null metrics remain unknown. Hide developer links on worker accounts and handle HTTP 403
by returning to the dashboard. Keep exportable diagnostics free of submitted messages and evidence.

## Offline storage and sync

1. Keep account-specific cached records and an operation queue scoped to the authenticated Firebase UID. Assign
   each offline create a UUID or another stable client ID accepted by the API, and assign each operation a unique
   stable idempotency key. One device installs its own `device_id`. Store the original queue item and key through
   network retries. Cache the record's last confirmed server version.
2. Show pending records and edits locally while offline. Mark items as syncing while a batch is in flight and keep
   the queue until its item results arrive. Submit at most 100 operations in order to `POST /diary/sync`, grouping
   dependent edits behind their create. A queued update or delete needs the current base version, including inside
   the update patch. Refresh versions before sending dependent corrections if their base is ambiguous.
3. On `applied` or `duplicate`, acknowledge that operation and reconcile with the latest record or tombstone.
   On `conflict`, keep the worker's draft alongside `server_record`. Let the worker decide how to reapply it and
   use a fresh key with the new base version for the deliberate edit. On `rejected`, display the item error and
   preserve actionable input. Retry transient failures with the same key and operation.
4. When logout, account deletion or a UID switch occurs, cancel pending requests and clear that account's cache,
   queue, attachment drafts, temporary downloads, assistant session and in-memory state. Recheck the UID before
   applying a late sync or download response.

## Localisation and device capabilities

Set the interface language and reading direction from `localisation.language` and `localisation.direction`. Use logical CSS properties for alignment and spacing. Native Urdu and Pakistani Punjabi use RTL and the `nastaliq` font hint. Provide a font that renders Urdu and Shahmukhi and use a readable Arabic-script fallback while it loads. Roman Urdu and English are LTR with the `latin` hint. Use LTR isolation for IDs, dates, money and tokens embedded in RTL copy. For assistant messages use the response `language` and `script` on the message region. Urdu is the default. Urdu can be output in Roman script, Punjabi output is Shahmukhi, and Roman Urdu and Roman Punjabi are accepted input variants.

Use the `localisation.voice.speech_output` and `speech_input` flags independently. Urdu and English have server TTS marked `available`. Speech input is marked `experimental` and depends on the device recognizer. Punjabi speech input and output are experimental. Launch Punjabi as text-first and keep `allow_experimental` off. Fall back to text for unavailable or failed audio. The voice flags describe capabilities. Actual device permission and browser playback rules still govern the interaction.

## Error and recovery handling

Apply the table on every screen alongside its field-level guidance. Use `error.code` for top-level failures and `data.results[].error_code` for agent failures inside successful HTTP responses. Use the returned localized onboarding or assistant copy where present. Localize generic fallback copy in the frontend. Preserve user input on recoverable errors and use `request_id` for support without copying private payloads.

| Code | What to show and do |
| --- | --- |
| `VALIDATION_ERROR` | “Check the highlighted details.” Retain the draft, correct the field or request size, and resubmit. Show onboarding's localized `data.error` under the question when present. |
| `UNAUTHENTICATED` | Refresh the Firebase ID token once, then ask the user to sign in again if access still fails. |
| `FORBIDDEN` | “This action is unavailable for your account.” Return to the current screen with permitted actions. |
| `CONSENT_REQUIRED` | “Allow this type of data to be saved to continue.” Explain which category is required and ask for an explicit choice. Keep the draft if declined. |
| `NOT_FOUND` | “This item is no longer available.” Reload the list or start a new session where appropriate. A missing initial profile is an empty state. |
| `CONFLICT` | “This changed or is still being saved.” Refresh the record and its version, or check the outcome of an in-progress confirmation. |
| `IDEMPOTENCY_CONFLICT` | “This submission key was already used.” Check the previous result. Create a new key only for a deliberate new operation. |
| `RATE_LIMITED` | “Too many requests. Try again shortly.” Back off, suppress repeated lifecycle and button requests, and keep the draft. Use `Retry-After` when present and back off if it is absent. |
| `BUDGET_EXCEEDED` | “Try a shorter request or use a button.” Offer structured actions and preserve the original input. |
| `TIMEOUT` | “This took too long.” Offer retry for reads. For writes, check current state or retry a keyed write with the original key and equivalent body. |
| `MODEL_UNAVAILABLE` | “AI assistance is temporarily unavailable.” Offer explicit actions, direct wage entry and structured onboarding inputs. |
| `MODEL_QUOTA_EXHAUSTED` | “AI assistance is temporarily unavailable.” Offer the same structured paths and avoid automatic chat retries. |
| `MODEL_AUTH_FAILED` | “AI assistance is temporarily unavailable.” Keep standard actions available and keep the Firebase session. |
| `BILLING_UNAVAILABLE` | “AI assistance is temporarily unavailable.” Route to standard actions and retain the user's draft. |
| `INVALID_MODEL_OUTPUT` | “Try rephrasing or use a button.” Show the returned clarification when present. |
| `CONFIRMATION_EXPIRED` | “This review has expired.” Refresh pending actions and have the user request and review a new proposal. |
| `FEATURE_NOT_IMPLEMENTED` | “This feature is not available yet.” Keep the applicable Phase 2 action or text fallback available. |
| `STORAGE_UNAVAILABLE` | “This service is temporarily unavailable.” Keep inputs, verify uncertain writes and offer retry. For TTS errors keep the text visible. |
| `INTERNAL_ERROR` | “Something went wrong. Try again.” Keep the draft and provide the request ID for support. For a failed deletion report that completion could not be verified. |

An offline or interrupted request without an envelope is a connectivity error. Show that the outcome is unknown. Use a fresh read to reconcile state or replay a supported keyed operation with its original inputs.

## Phase 4/5 rights and resolution screens (2026-11-30)

### Rights

Open an owned session and send the worker’s question or device transcript to `POST /rights/ask`. Display `results[].data.answer` when present. Give verified provisions, reported terms, potential concerns, missing details and general guidance their own labels. Show citation jurisdiction, dates and official source links. Use the returned disclaimer and localized empty state if the registry has no verified source. Route a safety result to the urgent guidance screen.

Let the worker choose a job and period. Read `GET /wages/summary`, `GET /wages/analysis` and `GET /rights/check` to review the ledger and assessment. Use `POST /rights/check` to save an assessment for a subsequent investigation. Display missing ledger inputs before drawing a balance conclusion. If the Punjab minimum-wage endpoint returns `data: null`, show that a rate is unavailable from the verified registry.

### Contracts

Collect missing job and agreement fields, generate a draft, and show its `current_version`. Send corrections with `base_version`. On 409 reload the server version and ask the worker to review the difference. Offer the Urdu or English PDF for an exact version. Keep the draft label visible. For Punjabi use `/explanation?language=pa` alongside the document language picker. Publish the current version to the vault through `/to-evidence` only after the worker requests it.

### Evidence Vault

Show file type, scan state and retention date. Upload multipart `file` and `category` with a per-upload idempotency key. Handle 413 and 415 inline. Request a fresh download URL on demand, attach a bearer credential only to the app’s relative URL, and avoid persisting either kind of URL. After analysis, show source evidence and the authenticity note. Use the extraction ID to fetch saved review state when reopening the screen. Let the worker confirm, correct or reject each proposed field. Persist decisions with the zero-based field indices. Prompt for consent when the API returns `CONSENT_REQUIRED`.

### Complaints

Start with the investigation and show evidence, missing items, ledger calculations and the worker’s account. Generate a complaint draft using a stable idempotency key. Render the current version for review and keep the current `version_lock`. Use it when saving corrections. After any edit reload the version and hash before offering approval again. Submit the exact version and digest from the reviewed content. On 409 discard the cached review binding and ask the worker to review the latest version. Pass the chosen version when downloading a PDF.

Offer a portal action only when the approved complaint includes a verified portal URL. Opening a portal records `portal_opened` and leaves external status at `not_submitted`. When no verified portal is available, show that message and keep the PDF available. A separate worker confirmation records `submission_confirmed_by_user`. Enable the reference field after that confirmation. With an assigned authority, pass its ID in both requests. With no assigned authority, omit the ID and label both actions as worker-reported.

### Cases

Use `GET /cases?status=active` or `status=resolved` for the list. Open `GET /cases/{id}` for the timeline or request `include_timeline=true` on the list when needed. Display internal case status and reported external progress as two fields. Show the external source, use the returned official reference, and let the worker add a note, attach evidence, schedule a follow-up or report an authority update. Case reports are private PDFs. Notification preferences and quiet mode continue through the existing account screens. [API details and examples](API_CONTRACT.md#phase-45-rights-and-resolution)

## Phase 6 voice

- Create an authenticated conversation with `POST /api/v1/sessions` and pass its ID in the first frame of `/api/v1/voice/live`. Send the Firebase ID token in that frame so URLs and access logs exclude credentials. Use WSS outside localhost.
- After `ready`, stream 16 kHz mono signed little-endian PCM and play 24 kHz PCM from the socket. Start capture and unlock playback after a user gesture. Honor quiet mode and mute, clear queued playback on `interrupted` or when a `quiet` event enables quiet mode, and keep input and output transcripts visible. Urdu and Pakistani Punjabi use right-to-left layout.
- Render each server-supplied wage proposal and its expiry. Send a stable idempotency key and the exact session and confirmation IDs to `POST /api/v1/agent/confirm` only after the worker chooses a button. Live audio cannot approve a write.
- On `reconnecting`, pause audio transmission until the next `ready`. Resume only with the same signed-in worker and a server-supplied resume ID. On unrecoverable Live failure, offer `POST /api/v1/voice/session`, multipart `POST /api/v1/voice/message` and `POST /api/v1/voice/synthesize`. Keep the same session, utterance ID and recording when retrying a turn. Keep `/api/v1/assistant/message` available when audio, permissions, or either voice provider fails.
- The non-production reference page at `/api/v1/voice/reference/` demonstrates these flows. [Protocol, provider evidence, and local setup](VOICE_LIVE.md)
