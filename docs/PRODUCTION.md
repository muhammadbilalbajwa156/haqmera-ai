# Production operations

Use the [deployment guide](DEPLOY.md) to provision and configure a new installation.

## Roll back or disable model usage

```bash
gcloud run services update-traffic "$API_SERVICE" --project "$PROJECT" --region "$REGION" --to-revisions=YOUR_REVISION=100
gcloud run services update "$API_SERVICE" --project "$PROJECT" --region "$REGION" --update-env-vars=AI_PROVIDER=disabled
```

## Production smoke test

The script creates two throwaway accounts using Firebase and removes them through the API after testing. It exercises cloud-backed storage, including PDF reports, account isolation and live Gemini receipt analysis. Run it only against a deployment with those services configured. Export the public browser key from your Firebase web app.

```bash
export FIREBASE_WEB_API_KEY=YOUR_FIREBASE_WEB_KEY
PYTHONPATH=backend uv run python scripts/smoke_prod.py "$HAQMERA_API_ORIGIN"
```

Historical smoke test on 2026-12-01: **20/20 checks passed** — consents, employment, diary create + idempotent
retry, ledger analysis on Firestore indexes (PKR 400 owed, as recorded), Urdu PDF report from the private bucket (37,623 B),
report and evidence cross-user denial, evidence upload + signed download, live Gemini receipt extraction (1 call,
3.2 s, amount read as PKR 800 and left *proposed* for review), Urdu rights question (no verified source matched, 0 model
calls), sources, protection resources, investigation (0 model calls), account deletion for both users.

## Production verification (2026-11-29, measured against the live service)

| Check | Result |
|---|---|
| `/health`, `/ready` | ok; storage `firestore`, provider `vertex` |
| No token / forged dev token / dev endpoints | 401 / 401 / 401 (dev auth disabled in production) |
| Real Identity Platform token | accepted; user id taken from token |
| Full Punjabi (Shahmukhi) flow: message → confirm → summary | correct; 1 model call, confirm 0 calls; underpayment 400 computed |
| Roman Punjabi emergency | safety reply in Roman Punjabi with 15 / 1122, `contact_human` |
| Direct Firestore client read with a user token | 403 PERMISSION_DENIED |
| Server-side latency, single message | 1.0–1.7 s natural language (1 Gemini call); 26 ms button action |
| 40 concurrent conversations (8 users), warm | 40/40 HTTP 200, 0 errors; client p50 3.7 s incl. ~2 s test-client network |
| Shared rate limit (30/min/user) across instances | enforced (RATE_LIMITED after the limit), no errors under concurrency |
| Load test found and fixed | transaction contention in the rate limiter (500s) → atomic increment; regression test added |

## Known operational limits

- The web app implements email and password sign-in. Phone sign-in would require separate UI and provider setup.
- Configure a Cloud Monitoring notification channel if you want readiness alerts.
- Firebase console features (Analytics, Crashlytics) need the Firebase Terms accepted once in the console;
  the backend does not need them.

## Evidence and reminders configuration

| Environment variable | Behavior |
| --- | --- |
| `EVIDENCE_BUCKET` | Name of the private GCS bucket for evidence and reports. Production object access requires it. Local testing can leave it unset to use local files. Set uniform bucket-level access and public access prevention when provisioning the existing Phase 3 storage design. |
| `EVIDENCE_URL_SECRET` | Optional HMAC secret for the authenticated fallback download URL. Use a shared, high-entropy value of at least 32 characters across replicas. If omitted, the process creates a local key and its URLs expire on restart. The maximum URL lifetime is five minutes. The secret is separate from Firebase and dev authentication. |
| `EVIDENCE_RETENTION_DAYS` | Integer from 1 to 36,500, default 365. New category-mode evidence records a Pakistan-calendar `retention_until`. Expiry cleanup requires a separate retention job or coordinated bucket policy. |
| `SCHEDULER_AUDIENCE` and `SCHEDULER_SERVICE_ACCOUNT` | Exact OIDC audience and authorised caller for the existing due-jobs endpoint. Its reminder scheduler also sends Phase 4/5 in-app notices. |
| `AI_PROVIDER`, `LIGHTWEIGHT_MODEL`, `REASONING_MODEL` | The lightweight tier extracts evidence and the reasoning tier can phrase retrieved rights guidance. Provider mode, request budgets and timeout settings follow the existing controls. In disabled mode, deterministic rights guidance still works and extraction is unavailable. |

The Firestore index definitions are included in `firestore.indexes.json`. Local tests use `FIRESTORE_EMULATOR_HOST=127.0.0.1:8110` and `GOOGLE_CLOUD_PROJECT=demo-haqmera`. Production refuses Firestore emulator settings. Evidence uploads undergo media signature checks and carry `not_scanned`. There is no malware scanner. [Cloud usage](CLOUD_USAGE.md)
