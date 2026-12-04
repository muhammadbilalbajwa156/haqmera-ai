# Phase 4/5 worker demo

Verified locally on **2026-11-30**. The demo uses synthetic data, the real FastAPI app, the bundled legal registry, the deterministic ledger and the real PDF renderer. All setup and workflow reads and writes go through HTTP. Gemini alone has a recorded fake at the SDK transport boundary. Live Gemini and GCS were **NOT RUN**.

## Run it

From the repository root, with Python 3.12, `uv` and Poppler’s `pdftoppm` available:

```bash
uv run python scripts/demo_phase45.py
```

The in-process TestClient uses the local repository and a temporary object directory. The script obtains consent, creates a sample Punjab job and records the worker’s agreed and received pay before beginning the 14 steps. It creates a real receipt PNG with Pillow when available and otherwise uses a minimal valid PNG. The script generates an approved Urdu complaint PDF and page images under `docs/report_samples/phase45/demo/`. The PDF binds the corrected content to version 2 with the matching approval digest.

For the two adapter runs, start the Firestore emulator in one terminal:

```bash
gcloud emulators firestore start --host-port=127.0.0.1:8110 --project=demo-haqmera
```

In another terminal, from the repository root:

```bash
export FIRESTORE_EMULATOR_HOST=127.0.0.1:8110
export GOOGLE_CLOUD_PROJECT=demo-haqmera
uv run pytest backend/tests_p45/e2e/test_demo_workflow.py
uv run pytest
uv run ruff check backend
uv run ruff format --check backend
uv run python scripts/export_openapi.py
```

## What the worker does

All paths use `/api/v1` and the worker’s bearer token.

| Step | Request and expected result | Model calls observed |
| ---: | --- | ---: |
| 1 | `POST /rights/ask` with a native Urdu unpaid-wages question in the worker’s session. | 0 |
| 2 | Verify claim citations against `GET /rights`. The sample says it found no verified legal source for this question. | 0 |
| 3 | Review `GET /employment`, job terms, `GET /wages/summary`, `GET /wages/analysis` and `GET /rights/check`. The job records PKR 1,200 agreed and PKR 800 received for 2026-11-27. | 0 |
| 4 | Upload a salary receipt to `POST /evidence/upload`, open its private download, and link the vault item to the sample diary record. | 0 |
| 5 | `POST /evidence/analyse` returns three proposed fields from the recorded fake. | 1 |
| 6 | Fetch the saved extraction and confirm the document type, amount and date with `POST /evidence/extractions/{id}/review`. | 0 |
| 7 | `POST /complaints/investigate` uses the job, selected period and receipt. | 0 |
| 8 | Compare the returned PKR 400.00 outstanding with the deterministic ledger and check the receipt is listed, with worker-confirmed extracted provenance. | 0 |
| 9 | `POST /complaints/generate` creates Urdu draft version 1 in `awaiting_review`. | 0 |
| 10 | `PATCH /complaints/{id}` corrects the requested resolution. Approve version 2 using its exact hash. The previous version and hash each receive 409. | 0 |
| 11 | `GET /complaints/{id}/pdf` downloads the approved Urdu PDF. | 0 |
| 12 | Try `portal_opened` through `POST /complaints/{id}/handoff`. The current registry has no verified Punjab wage portal, so the API returns 422 with an explicit explanation. The case remains `not_submitted`. | 0 |
| 13 | Explicitly report submission using `submission_confirmed_by_user`, then send the synthetic `DEMO-REF-001` to `POST /complaints/{id}/reference`. These are synthetic worker reports. | 0 |
| 14 | `GET /cases?include_timeline=true` shows the case, its timeline and the reference with `external_status_source: "user"`. The test also verifies the case PDF and ZIP export. | 0 |

The demo asserts that the dedicated rights request stays within one provider call, extraction makes exactly one, and all other steps make zero. Expected 403/404 responses in the transcript come from the second identity’s isolation checks. The synthetic reference is refused before explicit confirmation. No external system receives a submission or evidence.

The source registry still lacks a verified Punjab minimum-wage notification. Uploaded evidence has no malware scan, and retention dates are metadata. Cloud deployment, live Gemini extraction quality, live token usage and GCS signing remain unverified by this integration. [Legal sources](LEGAL_SOURCES.md)

## Transcript excerpt

```text
02 Verify legal grounding | HTTP 200 | no verified source found | model calls 0
05 Analyse receipt | HTTP 201, 404 | 3 proposed fields | model calls 1
08 Check discrepancy and evidence | HTTP 200 | PKR 400.00 outstanding · 1 receipt | model calls 0
10 Correct and approve | HTTP 404, 200, 409 | stale version and stale hash rejected · v2 approved | model calls 0
12 Check official handoff | HTTP 200, 404, 422, 409 | no verified Punjab wage portal available · still not submitted | model calls 0
14 Track the case | HTTP 200, 404 | reference received · source user · 7 timeline events | model calls 0
```

## Regression test inventory

The full suite passed **1,338 tests** with the Firestore emulator, including **524 Phase 4/5 cases** under `backend/tests_p45`. Two live tests were deselected. The inventory counts each parameterized scenario as one case. The 14-step workflow counts once per repository adapter. The table excludes live calls and manual visual checks.

| Test file (relative to `backend/tests_p45`) | Cases |
| --- | ---: |
| `agent/test_answer.py` | 35 |
| `agent/test_extraction.py` | 12 |
| `agent/test_rights_agent.py` | 87 |
| `cases/test_case_notifications.py` | 11 |
| `cases/test_cases_api.py` | 17 |
| `documents/test_api.py` | 52 |
| `documents/test_integrated.py` | 2 |
| `documents/test_investigation.py` | 40 |
| `documents/test_services.py` | 38 |
| `e2e/test_demo_workflow.py` | 2 |
| `legal/test_api.py` | 32 |
| `legal/test_assessment.py` | 46 |
| `legal/test_protection.py` | 9 |
| `legal/test_registry.py` | 54 |
| `security/test_account_data.py` | 2 |
| `security/test_vault_isolation.py` | 21 |
| `vault/test_storage.py` | 34 |
| `vault/test_vault_api.py` | 30 |
