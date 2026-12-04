# Official Punjab legal library

HaqMera indexes four owner-supplied sources on Agent Search (Vertex AI Search / Discovery Engine). The local service uses only the source IDs in the allowlist. It returns English quotations from the bundled, hash-verified PDF text or Gazette transcript. It takes titles, official links, dates and verification metadata from the existing legal registry. Search ranks candidates and does not supply any displayed wording, citations or applicability decisions. [Legal source review](LEGAL_SOURCES.md)

| Source ID | Indexed source |
| --- | --- |
| `pb-payment-wages` | The Payment of Wages Act, 1936, Punjab consolidation |
| `pb-minimum-wages-act` | The Punjab Minimum Wages Act 2019 |
| `pb-minimum-wage-2025` | The 2025 Gazette notification transcript, checked against its owner-supplied scan on 2026-12-01. The scan is kept in the bucket alongside the transcript. |
| `pb-labour-code-2026` | The Punjab Labour Code 2026. Every passage is labelled **enacted; commencement not yet verified; not applied**. Its text can be read for background. The service excludes it from explanations and gives it no effective date. |

## Provider verification

Official Google documentation was checked on **2026-12-01 UTC**. Observations below describe the historical verification deployment.

| Capability | Documented and observed behaviour |
| --- | --- |
| Unstructured sources and parsing | Agent Search accepts PDFs and TXT from Cloud Storage. The digital parser handles text and is the fallback for TXT when layout parsing is set. Layout-aware chunking is configured when creating the store. The v1 API accepted a layout parser and 350-token chunk size, and accepted an inline import of four document records referencing their files in GCS. [Prepare data](https://docs.cloud.google.com/generative-ai-app-builder/docs/prepare-data), [Layout parser and chunking](https://docs.cloud.google.com/generative-ai-app-builder/docs/parse-chunk-documents) |
| Search, extracts and answers | Google documents `CHUNKS` mode and separately documents extractive answers and segments for document retrieval. The live chunk-enabled store rejected `maxExtractiveAnswerCount` with HTTP 400. A separate segment-only request in document mode returned extracts. The `:answer` call with citations also returned HTTP 400, since this app has no LLM add-on. The worker path uses one `:search` request in chunk mode and validates the results locally. [Extractive APIs](https://docs.cloud.google.com/generative-ai-app-builder/docs/snippets), [Answer API and citations](https://docs.cloud.google.com/generative-ai-app-builder/docs/answer) |
| Languages | Google lists Urdu `ur-PK` and Punjabi `pa-IN` for search and answers. The list provides no matching locale for Roman Urdu or Pakistani Shahmukhi Punjabi. The raw query results below are samples against these English documents. Runtime rewrites supported local phrases into English retrieval terms before querying. [Languages](https://docs.cloud.google.com/generative-ai-app-builder/docs/languages-locales) |
| Locations | Google lists `global`, `us` and `eu`. US/EU endpoints and data locations use the corresponding prefixes and have different feature limitations. `global` was exercised with a Mumbai bucket. [Locations](https://docs.cloud.google.com/generative-ai-app-builder/docs/locations) |
| Pricing and quotas | General pricing lists Standard at $1.50/1,000 searches, Enterprise at $4/1,000, and the Advanced Generative Answers add-on at an additional $4/1,000. Google lists a 10,000-query monthly account trial, excluding advanced answers, and a 10 GiB/month shared index-storage allowance. List-price storage is approximately $5/GiB-month above that allowance. Quotas include 300 search requests/min/project/location, 10 asynchronous imports/min/project and 60 LLM queries/min/project. Actual account quota usage and invoice amounts were outside this verification. [Pricing](https://cloud.google.com/generative-ai-app-builder/pricing), [Quotas](https://docs.cloud.google.com/generative-ai-app-builder/quotas) |

### Raw provider probes

| Direct request | Observed result | Latency |
| --- | --- | ---: |
| `ur-PK`, wage-period question | One hit, Payment of Wages Act §15 filing deadline. Irrelevant to the wage period. | 873.5 ms |
| `ur-Latn-PK`, same topic in Roman Urdu | HTTP 200, no chunks | 209.1 ms |
| `pa-Arab-PK`, same topic in Shahmukhi | HTTP 200, no chunks | 179.8 ms |
| Extractive answer and segment on the chunked store | HTTP 400, extractive answer count incompatible with document chunking | 53.9 ms initially, 478.1 ms diagnostic repeat |
| Segment-only request in document mode | One segment each from the Payment of Wages Act, Minimum Wages Act and 2025 notification | 1,148.6 ms |
| `:answer` with citations | HTTP 400, requires the LLM add-on | 62.5 ms initially, 40.3 ms diagnostic repeat |

These samples establish the need for a translation path for this corpus. They give no broader accuracy estimate. The runtime currently translates a fixed set of common legal phrases and accepts a controlled English legal vocabulary and explicit section lookups. An unsupported paraphrase can require a rephrased question. The app has made no provider-generated legal answer available to workers.

### Cloud inventory and costs

| Resource | Location | Cost model |
| --- | --- | --- |
| `gs://YOUR_LEGAL_BUCKET` | `asia-south1` | Standard object storage plus operations and any applicable transfer. Uniform bucket-level access and public access prevention are enforced. Five hash-verified objects, 3,489,297 bytes total. |
| `YOUR_DATA_STORE_ID` | `global` | Metered indexed input, approximately 3.07 MB. Layout parser uses the Document AI per-page price. The three PDFs total 217 pages, or **$2.17** list-price ingestion for one successful parse of each. The transcript is indexed as TXT. |
| `YOUR_SEARCH_ENGINE_ID` | `global` | Enterprise general pricing, **$0.004** list-price estimate per search. |

Enabled `discoveryengine.googleapis.com`. Cloud Storage was already enabled. Google supplied its managed Discovery Engine service agent with the project service-agent role. The import used the existing same-project access and required no bucket grant for the runtime service account. At $0.02/GiB-month Mumbai Standard list price, the current bucket content represents about **$0.000065/month** in storage before operations, transfer, taxes or credits. At $5/GiB-month, the raw indexed size represents about **$0.0143/month** if charged outside the shared free index allowance. These estimates use bytes and list rates. [Cloud Storage prices](https://cloud.google.com/storage/pricing), [Document AI prices](https://cloud.google.com/products/document-ai/pricing), [Ingest from Cloud Storage](https://docs.cloud.google.com/generative-ai-app-builder/docs/create-data-store-es)

### Provision, verify and probe

Set `LEGAL_LIBRARY_PROJECT`, `LEGAL_LIBRARY_PROJECT_NUMBER`, `LEGAL_LIBRARY_BUCKET`, `LEGAL_LIBRARY_BUCKET_LOCATION`, `LEGAL_LIBRARY_STORE`, and `LEGAL_LIBRARY_ENGINE` to your own resources. The search engine and data store use the `global` location and default collection. After ingest and indexing, set the same resource values (except bucket location) and `LEGAL_LIBRARY_ENABLED=true` on the API. Set `LEGAL_LIBRARY_PROJECT_NUMBER` from your Cloud project, for example using `gcloud projects describe "$PROJECT" --format="value(projectNumber)"`.

Run these in the repository from an authorized operator account with ADC. Export the project and resource settings below before running these commands. Provisioning checks existing resource settings. Ingest verifies every local digest and the bytes read back from Cloud Storage, checks both inventories, and skips registered document IDs with matching metadata. An import operation finishing confirms document registration. The live probe checks the separate indexing status before sending questions.

```bash
PYTHONPATH=backend uv run python scripts/legal_library_provision.py
PYTHONPATH=backend uv run python scripts/legal_library_ingest.py
PYTHONPATH=backend uv run python scripts/legal_library_probe.py
PYTHONPATH=backend uv run python scripts/legal_library_probe.py --provider-features-only
```

To check the generated runtime quotation index from the verified files on a workstation with Poppler:

```bash
PYTHONPATH=backend uv run python scripts/legal_library_extract.py --check
```

## API and safeguards

`POST /api/v1/rights/library/search` uses the existing worker authentication and response envelope. Send `{"query":"Ujrat ki muddat kitni ho sakti hai?","language":"ur-roman","include_summary":true}`. `language` accepts `ur`, `ur-roman`, `pa` and `en` and defaults to the worker's preferences on the HTTP route. A successful envelope carries a library status. The possible statuses are `found`, `no_result`, `clarify_query`, `safety_referral` and `unavailable`. `retrieval` distinguishes Vertex hits from the existing registry fallback. Each passage includes raw wording, source URL, PDF page range, section and subsection when available, verification and dates. A summary claim carries the corresponding `passage_id` and appears only when a reviewed localized explanation matches every required phrase in that exact passage. Longer clauses, layout-sensitive tables and unsupported searches can yield few or no safe excerpts.

The quotation index uses whitespace-normalized text, reconstructs words split across lines at a printed hyphen, and maps the 2019 Act's embedded dash glyph. The statutory section boundaries are extracted deterministically from the numbered body. Gazette paragraphs retain their printed numbers when present. The scanned notice is served using the verified transcript. PDF page ranges refer to the supplied files. Citations carry the registry's official URL, which is a legal publication page for some documents.

The request sends approved legal terms and recognized public section/year values. It sends no profile, conversation history, identifiers or raw worker text. It has one bounded REST attempt, no retries and zero text-model calls. The fixed search cost is reserved before dispatch and accounted in the Live session if called there. The fallback uses approved excerpts from the existing registry, hydrated from the same local official text. An empty result gives no legal conclusion. The library has no user-state writes or external complaint actions.

| Environment variable | Default |
| --- | --- |
| `LEGAL_LIBRARY_ENABLED` | `false`. With the route mounted, deterministic fallback is still available. |
| `LEGAL_LIBRARY_TIMEOUT_SECONDS` | `4`, capped at 15 and bounded by the current request deadline. |
| `LEGAL_LIBRARY_COST_CAP_USD` | `0.004`. A lower cap skips cloud retrieval. |
| `LEGAL_LIBRARY_MAX_PASSAGES` | `3`, range 1–5. |
| `LEGAL_LIBRARY_LANGUAGE` | `ur` when called without an explicit locale outside the HTTP route. |

### Runtime IAM

The documented v1 search permission is `discoveryengine.servingConfigs.search`. Grant the runtime principal `serviceAccount:YOUR_API_SA@YOUR_PROJECT_ID.iam.gserviceaccount.com` the predefined read-only `roles/discoveryengine.viewer` binding **on the engine resource** `projects/YOUR_PROJECT_NUMBER/locations/global/collections/default_collection/engines/YOUR_SEARCH_ENGINE_ID`. This is the documented read-only role for an engine-scoped binding. Use `:getIamPolicy`, append the following binding to the existing policy, and call `:setIamPolicy` with the existing `etag`. This preserves existing bindings. The runtime uses its attached service account and needs no read access to the storage bucket. Local operator ADC uses its configured quota project. [Engine IAM API](https://docs.cloud.google.com/gemini/enterprise/docs/reference/rest/v1/projects.locations.collections.engines/setIamPolicy), [Search permission](https://docs.cloud.google.com/iam/docs/roles-permissions/discoveryengine), [Quota project](https://docs.cloud.google.com/docs/quotas/set-quota-project)

```json
{
  "role": "roles/discoveryengine.viewer",
  "members": ["serviceAccount:YOUR_API_SA@YOUR_PROJECT_ID.iam.gserviceaccount.com"]
}
```

## Local and live verification

`uv run pytest` reported `1612 passed, 64 skipped, 13 deselected, 1 warning in 167.21s`. The Firestore emulator suite on `127.0.0.1:8143`, including the then-current 82 library scenarios, reported `1758 passed, 13 deselected, 1 warning in 217.26s`. The final library tests exercise the authenticated local route, transport failures, deadlines and cost caps, query privacy, all source digests, exact quotations, the applicability guard and voice tool accounting. The existing live tests are excluded from these counts.

### Eight real worker-route probes

On **2026-12-01 UTC**, the authenticated local FastAPI route used real Discovery Engine calls with ADC. The eight fixed questions contain no worker data. All responses were HTTP 200. Seven retrieved the expected passage from Vertex, and the overtime query returned no excerpt because the Labour Code was still parsing. The two minimum-wage queries also returned the 2019 Act's §6(1) as a second hit. It explains the notification mechanism and does not itself state the amounts.

| Language and question | Exact passage IDs returned, in order | Result | End-to-end latency |
| --- | --- | --- | ---: |
| Urdu, پنجاب میں ۲۰۲۵ کی کم از کم اجرت کتنی تھی؟ | `pb-minimum-wage-2025:0`, `pb-minimum-wages-act:17` | Gazette rates and scope plus §6(1) | 1,535.6 ms |
| Roman Urdu, Ujrat ki muddat kitni ho sakti hai? | `pb-payment-wages:7` | §4(2), maximum wage period | 553.3 ms |
| Shahmukhi Punjabi, مزدوری وچ کٹوتی کیہڑی ہو سکدی اے؟ | `pb-payment-wages:14` | §7(2), allowed deduction categories | 563.5 ms |
| English, How is overtime calculated under the Punjab Labour Code? | None | `no_result`, provider `no_match` while the Code was parsing | 311.0 ms |
| Urdu, اگر تنخواہ دیر سے ملے تو اجرت میں تاخیر پر کیا کارروائی ہے؟ | `pb-payment-wages:36` | §15(2), claims for improper deductions and delayed payment | 524.1 ms |
| Roman Urdu, Naukri khatam hone par final pay kab milegi? | `pb-payment-wages:9` | §5(2), final wages following employer termination | 554.3 ms |
| Shahmukhi Punjabi, پنجاب وچ گھٹ توں گھٹ دیہاڑی کنی اے؟ | `pb-minimum-wage-2025:0`, `pb-minimum-wages-act:17` | Daily rate within the Gazette's scope plus §6(1) | 632.2 ms |
| English, Payment of Wages Act section 10 deductions for damage or loss | `pb-payment-wages:25` | §10(1), damage or loss deduction | 287.3 ms |

The eight searches have a **$0.032** Enterprise list-price estimate and used zero model calls. Latency includes local request handling and the network round trip. The first request included uncached ADC. Invoices and any applied credits were not measured. Passage IDs above identify the exact English text in the reproducible probe output.
