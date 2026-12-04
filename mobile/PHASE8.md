# Web screen integration

The Expo app uses the backend in this repository. See the [API contract](../docs/API_CONTRACT.md), [frontend integration guide](../docs/FRONTEND_INTEGRATION.md) and [OpenAPI snapshot](../docs/openapi.json). The running API serves its own OpenAPI schema at `/openapi.json`.

## Client

- `api/client.ts` — `api()`, `get`, `post`, `patch`, `del`:
  - bearer token from the session, with one refresh on 401;
  - parses the `{ok, data, error}` envelope;
  - throws `ApiError(status, code, message, retryable, retryAfterSeconds)`;
  - supports `idempotencyKey`, `signal` (cancel), `form` (multipart uploads) and `raw` (binary such as PDFs).
- `api/auth.ts` and `api/session.tsx` — Firebase email/password through REST, and `AuthProvider` / `useAuth()` with `status`, `register`, `login`, `resetPassword` and `logout`. The session is persisted in localStorage.
- `api/config.ts` — `API_BASE` defaults to the relative `/api/v1`. `liveSocketUrl()` gives the Live WebSocket address.
- **Same-origin dev server:**
  - `npm run build:web && npm run serve` serves `dist/` on :3000 and proxies `/api/*` (HTTP and WebSocket) to the origin configured in `HAQMERA_API_ORIGIN`. Set `PORT` to use a different port.
  - Put the public Firebase key in `.env.local` as `EXPO_PUBLIC_FIREBASE_API_KEY`.
- `model.ts` `Screen` now also has `"login" | "complaints" | "notifications" | "observatory"`. Placeholder modules exist in `complaints.tsx`, `notifications.tsx` and `observatory.tsx`.

## Merged web app

The production backend verdict and its open items are recorded in the [Phases 1–7 audit](../docs/AUDIT_PHASES_1-7.md). This integration uses the existing API v1 endpoints.

| Screen | Main integration | Web status |
| --- | --- | --- |
| 01 Welcome | Local language preference, `/voice/session`, `/voice/transcribe`, `/assistant/message` | Full |
| 02 Onboarding | `/onboarding/*`, `/profile/consents`, `/assistant/tour/*` | Full |
| 03 Dashboard | `/assistant/greeting`, `/assistant/speech`, `/wages/analysis`, `/diary/records`, `/wages`, `/alerts`, `/cases` | Partial, greeting audio plays on tap |
| 04 Live assistant | `/sessions`, `/voice/live`, `/voice/*`, `/assistant/message`, `/agent/confirm`, `/evidence` | Full browser workflow, with Punjabi playback opt-in |
| 05 HaqDiary | `/employment`, `/attendance`, `/diary/records`, `/wages/*`, `/alerts`, `/reports/*`, `/evidence` | Full |
| 06 Rights | `/rights/*`, `/protection/*`, `/contracts/*` | Full, contract PDFs use the API's Urdu and English options |
| 07 Complaints | `/evidence/*`, `/complaints/*`, `/employment` | Full, official submission takes place on the verified portal |
| 08 My Cases | `/cases/*`, `/complaints/*`, `/evidence/*` | Full |
| 09 Maps | `/places/help-nearby` with district header and optional one-time location | Partial, verified results and Google Maps links |
| 10 Settings | `/profile`, `/employment/*`, `/preferences`, `/voice/preferences`, `/assistant/tour/*`, `/account/*` | Partial, app-wide text scaling remains open |
| 11 Login | Firebase email/password registration, sign-in, refresh and reset | Partial, additional provider sign-in methods require configuration and UI |
| 12 Notifications | `/notifications/*`, `/alerts/*`, `/reminders/*`, `/preferences` | Partial, notifications support mark-read and alerts support dismissal |
| 13 Observatory | `/dev/observability/summary`, `/dev/traces/recent` | Partial, access follows the deployed role policy and metrics are per instance |

The assistant uses the authenticated workspace. Logout resets its account-scoped data and invalidates the API session binding. Confirmed assistant writes refresh HaqDiary and the Dashboard. The protected routes accept record IDs via `?id=` or the second URL path segment. Cases, complaints and Maps also accept `caseId`, `complaintId` and `officeId` query parameters respectively. Maps resolves the ID within the verified results returned by the backend.

Urdu and Shahmukhi Punjabi use bundled Noto Naskh. Nastaliq rendering, native-speaker copy review, native secure session persistence, and native microphone and location adapters remain open. The merged verification uses mocks, including for Live audio and provider responses.

## Browser verification

`tests/audit.spec.ts`, `tests/connected.spec.ts`, `tests/screens.spec.ts` and `tests/showcase.spec.ts` were retired with the sample-data prototype. The four Phase 8 suites exercise the authenticated app against mocked API responses. The Voice fixtures return an onboarded account for the merged shell, and the Shell logout scenario confirms through the merged Settings dialog. The existing live smoke tests remain opt-in.

The merged Chromium run passed 70 Shell, 70 Voice, 61 Money and 62 Cases scenarios, for 263 total. The three opt-in live smoke scenarios were skipped. TypeScript, the Expo web export and Ruff passed. The checkout's Python suite passed 90 tests with two skips.
