# Evidence vault, cases and account data

All routes below use the `/api/v1` prefix. Send the worker's bearer credential on every request. The server scopes its queries and object access to that worker.

## Evidence

| Route | Request and result |
|---|---|
| `POST /evidence` or `POST /evidence/upload` | Multipart `file`, `category` and optional `title`. Supply `Idempotency-Key` and wage-record consent. Returns 201 for a new item and 200 for an active duplicate. |
| `GET /evidence` | Returns `items` and `next_cursor`. Use `category`, `limit` (1–100) and the returned `cursor` to page through active evidence in ID order. |
| `GET /evidence/{id}` | Returns metadata and up to 20 recent access events. |
| `GET /evidence/{id}/url` | Returns `url` and the lifetime in seconds. Follow a GCS URL directly. Send the same worker's bearer credential on the app download URL. |
| `GET /evidence/{id}/download?token=…` | Downloads as an attachment. Invalid, expired or another worker's token returns 404 to an authenticated caller. |
| `DELETE /evidence/{id}` | Makes the item inaccessible, deletes the bytes and records a deletion audit. Retry using the same ID if storage is temporarily unavailable. |
| `POST /evidence/analyse` | JSON `{"evidence_id":"…"}`. Requires wage-record consent. Returns a stored extraction proposal for worker review. |
| `GET /evidence/extractions/{id}` | Loads the saved proposal and review state for active, owned evidence. |
| `POST /evidence/extractions/{id}/review` | JSON `{"fields":[{"field_index":0,"decision":"confirmed"}]}`. Indices are zero-based. |

Categories are `salary_receipt`, `bank_transfer`, `employment_contract`, `conversation`, `photo`, `audio_statement`, `document` and `other`. Category uploads accept up to 20 MiB of JPEG, PNG, WebP, PDF, UTF-8 text, MP3, M4A, Ogg audio or WAV. The server checks file signatures or valid text content against the declared media type. PDFs need a final `%%EOF` in the last 2 KiB and a `startxref` offset pointing to a cross-reference table with a trailer or a cross-reference stream. JPEGs must end with the end-of-image marker and decode successfully. Image decoding is limited to 40 million pixels, and each process runs at most two upload validations at a time. The vault stores the original bytes and their SHA-256 digest. Deduplication is per worker and applies to active items. The object key is `evidence/{uid}/{id}` with an encoded worker segment where required. Category uploads and vault reads omit the object path.

Phase 3 clients can send the original `kind` field with the 10 MiB limit and original media types. Phase 3 documents are read from the same `evidence` collection. Salary receipts, bank transfers and photos retain their category. Payment screenshots map to bank transfers, and employment agreements map to employment contracts. Existing records keep their IDs and remain downloadable through the original authenticated download flow. The vault keeps case and extraction links for legacy records in per-user storage so the Phase 3 diary reader can continue to parse the original metadata. No data migration is required.

| Setting | Behavior |
|---|---|
| `EVIDENCE_RETENTION_DAYS` | Defaults to 365. New category uploads set `retention_until` using the Pakistan calendar. This is retention metadata. Automatic date-based expiration requires a retention job or coordinated bucket policy. |
| `EVIDENCE_URL_SECRET` | Optional HMAC key, at least 32 characters. Configure the same secret across app replicas that serve fallback URLs. Without a configured key, the process generates its own key and its fallback URLs expire on restart. |
| `EVIDENCE_BUCKET` | Uses the existing private GCS bucket. With signing credentials, the app issues V4 signed URLs for at most five minutes. Each signed GCS URL is a bearer URL until it expires. The fallback is an HMAC-signed app URL scoped to the worker, evidence ID and expiry. |

The vault records upload, metadata view, URL issuance, app download, analysis, case attachment and deletion. The API can record issuance for direct GCS downloads. Byte-level access through GCS would require bucket access logging. New uploads are `not_scanned`. Structure and active-content checks screen common malformed files, PDF actions and known image polyglot markers. The PDF check leaves streams compressed and does not validate every object or revision. Original downloads and files sent for analysis can still contain malicious content. The service has no malware scanner, sandboxed inspection or sanitized preview. The staged-artifact collector retries failed object deletions.

Analysis validates stored bytes and rechecks consent and evidence availability before provider dispatch. Consent and availability are checked again before saving results. Previously stored files that fail current validation remain downloadable as evidence. A readable document does not establish authenticity. Each field starts proposed regardless of model output. Workers can confirm a readable value, correct it by supplying `corrected_value`, or reject it. Other decisions cannot include a correction. Identical review retries return the saved result and conflicting decisions return 409. Workers can review fields in batches. Only confirmed and corrected fields are eligible downstream. The extraction becomes `reviewed` once all its fields have been decided.

## Cases and reminders

The case service creates a case from a complaint whose current version and content hash match its approval. Repeating creation returns the existing case. Case routes return the worker's records and timeline, with a maximum of 200 recent timeline entries per detail or report. The timeline includes attachments, notes, internal and worker-reported external updates, follow-up scheduling, recorded handoff and report generation.

| Route | Request |
|---|---|
| `GET /cases` | Optional `status=active\|resolved` and `limit` (1–200). Set `include_timeline=true` to include the latest events with each case. |
| `GET /cases/{id}` | Case metadata and timeline. |
| `POST /cases/{id}/evidence` | JSON `{"evidence_id":"…"}` identifying active evidence owned by the worker. |
| `POST /cases/{id}/follow-up` | JSON `note` and optional `follow_up_date` in Pakistan calendar format. Set `documents_requested: true` when the worker records a request for documents. |
| `POST /cases/{id}/status` | JSON `status`, optional `note`, and optional `resolution` when resolving a case. |
| `POST /cases/{id}/external` | JSON `status` and `note`, with an optional `official_reference`. The server records the source as `user`. |
| `GET /cases/{id}/report` | PDF using the approved complaint version. Optional `language=ur\|en`. |
| `DELETE /cases/{id}` | Hides the case, removes its vault back-links and records an audit. Its tombstone keeps repeat deletion safe and prevents a second case for the same complaint. |

An open, awaiting-user or waiting-authority case can move among those states or become resolved. A resolved case can reopen or close. Closed cases are terminal. Changing the internal state leaves the worker-reported external status as recorded. Recording a reference requires a non-blank reference, either from this update or one already provided by the worker.

The existing scheduler delivers five one-time in-app reminders with stable delivery keys. Drafts and complaints awaiting review become eligible for an incomplete-complaint reminder after three full days without edits. The scheduler checks that a complaint still awaits approval before reminding the worker. Missing-evidence notices refer to the saved investigation. Case follow-ups use the chosen Pakistan date at 20:00, or the next scheduler run if that time has passed. A newer date supersedes the scheduled reminder. Requested-document notices follow a worker's recorded request. The scheduler defers delivery during quiet mode or when wage-record consent is absent, checks that the source is still relevant, and uses no model calls. Notification text is rendered in native Urdu, Roman Urdu, Shahmukhi Punjabi or English using the worker's current preference.

## Account data

JSON and ZIP exports include the worker-facing collections across Phases 1–5. Firestore export pages each collection at a shared snapshot and checks its document count. A storage error or deadline can prevent the export and returns an error. ZIP export adds active evidence objects, stored reports and PDFs for all saved contract and complaint versions, including on-demand versions. Deleted evidence remains in the exported audit history and metadata. Case PDFs are generated on request.

Account deletion fences writes, deletes objects and object generations under the worker's evidence and report prefixes, recursively removes Firestore documents and deletes the Firebase sign-in account where applicable. The scheduler resumes interrupted deletions from the last saved phase and performs a delayed object sweep for in-flight uploads. The result confirms deletion from the active database and object storage. The integrator set soft-delete retention on the production private evidence and report bucket to **0 seconds on 2026-12-01**. Objects soft-deleted before that change may remain restorable until their earlier retention window expires. [Cloud Storage soft delete](https://docs.cloud.google.com/storage/docs/soft-delete)

Diary and case attachments accept both the original `kind` upload flow and category-mode evidence. The file must be active and owned by the worker.

## Local verification

```sh
gcloud emulators firestore start --host-port=127.0.0.1:8103
FIRESTORE_EMULATOR_HOST=127.0.0.1:8103 GOOGLE_CLOUD_PROJECT=demo-haqmera uv run pytest
```

The vault tests exercise the local repository and Firestore emulator. The API tests use a fake document extractor, a fake GCS signer and a fake case-report renderer when exercising those integrations. Real Gemini and GCS calls are outside local verification.
