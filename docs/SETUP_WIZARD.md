# Self-hosted setup and administration

Open `/setup` to verify the server’s providers and create the installation administrator. Open `/admin` for live service checks, feature switches, aggregate agent usage, the production checklist, and password changes.

## Start locally

From the repository root, with Python 3.12 and `uv` available:

```sh
AI_PROVIDER=disabled STORAGE_BACKEND=local-dev AUTH_MODE=dev OTEL_EXPORTER=none \
  PYTHONPATH=backend uv run uvicorn haqmera.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

1. Open `http://127.0.0.1:8000/setup`. Enter the one-time code from the `HaqMera setup code: XXXX-XXXX` line in startup stdout. Keep access to startup output restricted to instance operators.
2. Verify the service connections. Use each card’s console link to fix missing configuration or permissions. Provider credentials come from server settings, Application Default Credentials (ADC), or your host’s Secret Manager integration.
3. Create an admin password of at least 12 characters. The server reruns required checks before saving the password and completing setup.
4. Open `/admin` and sign in. The browser keeps the 15-minute session in memory. Reloading or signing out clears it from the page. A password change invalidates existing sessions.

Local development persists installation state at `.local_data/setup.json`. If you set `LOCAL_DATA_FILE=.local_data/demo.json`, the installation state is `.local_data/demo.setup.json`. Mount `.local_data` as writable persistent storage if you use a container in local-development mode. Keep setup state in backups alongside the application data. Each unconfigured server process generates its own code. Start with a single server process and replica for the first run. After setup, Firestore instances share configuration and login limits. The local login limit is process-local.

## Configure provider access

Set the environment before starting HaqMera. Restart the server after changing environment settings. For production, the existing application requires `ENVIRONMENT=production`, `STORAGE_BACKEND=firestore`, and `AUTH_MODE=firebase`. Firestore must be readable at startup so the server can determine whether setup has already completed.

| Connection | Server settings and what the check verifies |
| --- | --- |
| Google Cloud project | Set `GOOGLE_CLOUD_PROJECT`. The check verifies the setting is present. |
| Firestore | With `STORAGE_BACKEND=firestore`, the server creates, reads, and deletes a short-lived probe document. |
| Firebase Authentication | With `AUTH_MODE=firebase`, set `FIREBASE_PROJECT_ID` or use the Cloud project. The Firebase Admin SDK requests a single user record and discards the result. The Auth emulator is refused by worker authentication. |
| Gemini | With `AI_PROVIDER=vertex`, use ADC and configure the project, location, and model settings. With `AI_PROVIDER=gemini_api`, provide `GEMINI_API_KEY` on the server. The check uses the lightweight model, with one request and a 64-token output limit. `AI_PROVIDER=disabled` skips it. |
| Speech-to-Text and Text-to-Speech | When a Cloud project is configured, the checks list recognizer and voice metadata. |
| Cloud Storage | Set `EVIDENCE_BUCKET` to an existing private bucket. The server reads bucket metadata and uploads and deletes a small object under `haqmera-setup-probes/`. |
| Google Maps | Set `PLACES_PROJECT` and enable `PLACES_ROUTES_ENABLED`, `PLACES_TEXT_SEARCH_ENABLED`, or the Maps routes switch. The check uses a single public route pair and an IDs-only public place search when their respective APIs are enabled. [Routes API](https://developers.google.com/maps/documentation/routes/quick-reference) |
| Legal library | When enabled, set `LEGAL_LIBRARY_PROJECT` and `LEGAL_LIBRARY_ENGINE` to the project and global Discovery Engine search engine containing the approved corpus. The check reads engine metadata and verifies bundled source checksums. Existing installations retain the existing engine defaults. [Discovery Engine API](https://docs.cloud.google.com/generative-ai-app-builder/docs/reference/rest) |
| Firebase Cloud Messaging | When enabled, set `PUSH_PROJECT`. The check submits a validate-only topic message. [Firebase messaging API](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages/send) |

In production, the Cloud project, Firestore, Firebase Auth, and evidence storage are required. Outside production, Firestore and Firebase Auth are required when selected. An explicitly configured evidence bucket is required. The Cloud project must be present when needed by these required checks. Gemini is required whenever enabled. Speech, Maps, the legal library, and FCM are optional. Health checks can consume provider quota and may incur charges for the Gemini and Maps calls. The service probes check connectivity at the time of the request. In particular, speech metadata checks do not exercise recognition or synthesis, and the Gemini probe uses text generation.

## Admin security and runtime flags

- Serve the console over HTTPS outside loopback. Use a trusted reverse proxy configuration so the backend sees the real peer IP. The login limit is five attempts in a rolling 60-second window per IP. Firestore stores a keyed digest of the IP in `rate_limits` and assigns its existing `expire_at` timestamp field.
- The production record is `haqmera_installation/setup`. Keep it and the rate-limit collection accessible only through server credentials. The setup record contains the salted scrypt password hash, completion time, and feature overrides. Set a high-entropy `ADMIN_SESSION_SECRET` consistently across replicas, or use the signing secret generated and stored with setup. Changing signing secrets invalidates active sessions. If the installation was created using an environment secret, keep supplying it on restart.
- The one-time code is the only secret written to stdout by the wizard. API requests carry the code and admin token in headers. Application events log action names without passwords, provider responses, worker information, or header values.
- Admin feature switches override `VOICE_LIVE_ENABLED`, `LEGAL_LIBRARY_ENABLED`, `PUSH_ENABLED`, `PLACES_ROUTES_ENABLED`, and `VOICE_LIVE_REFERENCE_CLIENT`. Before a switch is changed, its environment or application default applies. Keep provider settings in the environment before enabling a feature. Changes are visible immediately in the saving process and refresh on other instances within the three-second flag cache during normal storage operation. Live connections use the flags captured at connection start.
- The usage panel shares the Agent Observatory’s rolling in-memory window of up to 2,000 agent execution records per server process. An unavailable cost means the underlying aggregate has missing pricing or usage data.
- Route `/setup`, `/admin`, `/manage-assets/*`, `/api/*`, and `/docs` to the backend. Serve the existing Expo web app at `/` and the judges showcase at `/showcase.html` on the same origin to use the console’s navigation links.

## HTTP API

All paths below use the `/api/v1` prefix and the regular HaqMera API envelope.

| Method and path | Access and input |
| --- | --- |
| `GET /setup/status` | Public. Returns only `configured` in the data object. |
| `POST /setup/checks` | `X-HaqMera-Setup-Code`. Optional `?service=<id>` for a single check. |
| `POST /setup/complete` | `X-HaqMera-Setup-Code`. JSON object with `admin_password`. |
| `POST /admin/login` | JSON object with `password`. Returns `token` and `expires_in` in seconds. |
| `GET /admin/health` | `X-HaqMera-Admin`. Optional `?service=<id>` for a single check. |
| `GET /admin/features` | `X-HaqMera-Admin`. Returns the five effective flags. |
| `PATCH /admin/features` | `X-HaqMera-Admin`. Partial JSON object of boolean flags. |
| `GET /admin/usage` | `X-HaqMera-Admin`. Aggregate request count, model calls, estimated cost, and error counts. |
| `GET /admin/production-checklist` | `X-HaqMera-Admin`. Includes budget alerts as a manual check. |
| `POST /admin/password` | `X-HaqMera-Admin`. JSON object with `current_password` and `new_password`. |

After setup, the write endpoints under `/setup/*` return HTTP 410. Status remains available, and revisiting the wizard shows the completion screen.
