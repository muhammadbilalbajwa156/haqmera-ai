# Open-source preparation audit

## Scope and findings

Reviewed the assembled repository’s 653 tracked paths for cloud identifiers, account details, credentials, environment files and internal work notes. The scan covered file contents and names, including raw bytes. The final scan also extracted PDF text and metadata, decompressed the legal quotation index, and inspected PNG metadata. Generated dependencies and local build artifacts are excluded from the publication tree. The following sections identify findings without reproducing the sensitive values.

| Path | Finding | Action |
| --- | --- | --- |
| `backend/haqmera/config.py` | Original cloud project and private bucket in developer comments | Removed the owner references. Settings and their validation remain unchanged. |
| `backend/haqmera/legal/library/config.py`, `query.py`, `discovery.py`, `corpus.py`, `service.py` | Hard-coded search project ID and number, bucket, data store and engine, including in the response allowlist | Moved resource configuration to `LEGAL_LIBRARY_*`. Kept document path, bucket and legal-source validation tied to the configured resources. |
| `backend/tests_p7/library/test_library.py` | Real project number and store in mocked response paths | Replaced with fictional project, store, engine and bucket fixtures. |
| `scripts/legal_library_provision.py`, `legal_library_ingest.py`, `legal_library_probe.py` | Provisioning, ingestion and probes inherited original storage and search resource names. Provisioning also compared the original project number. | Read the operator’s `LEGAL_LIBRARY_*` settings and check bucket ownership against the configured project number. |
| `scripts/deploy.sh`, `cloudbuild.yaml` | Original project, service URL, region, image repository, build and runtime accounts, private bucket, and secret resource name | Require deployment variables and build in the selected project and region. A project-bound API origin is discovered from the deployed service. |
| `scripts/smoke_prod.py` | Hard-coded production API URL | Require the operator’s HTTPS origin. Accounts use generated passwords and randomized addresses on a reserved example domain. |
| `mobile/scripts/deploy-vercel.sh`, `deploy-web.sh`, `dev-proxy.mjs` | Original API origin, web deployment project and region, Vercel project and implicit scope | Take those values from environment variables. The development server defaults to the loopback API. Deploy builds disable local dev login. |
| `mobile/public/showcase.html`, `mobile/previewBridge.ts` | Preview frame name matched the old Vercel project slug | Renamed the frame identifier independently of deploy configuration. |
| `docs/PRODUCTION.md` | Live API URL, GCP and billing IDs, resource names, API key resource ID, and historical smoke-account prefix | Replaced the original runbook commands with operator-supplied configuration. Kept dated outcomes and removed the key lookup by ID. |
| `docs/CLOUD_USAGE.md` | Original project, billing account IDs and label, backup location, private bucket and test phone number | Generalized the resource and billing descriptions. Kept usage controls and attributed historical measurements. |
| `docs/LEGAL_LIBRARY.md` | Original cloud project, project number, bucket, engine, store and runtime service-account address | Documented operator configuration, resource-scoped IAM and the public legal corpus. Removed an obsolete integration patch. |
| `docs/EVALUATION.md`, `MODEL_CONFIGURATION.md`, `PLACES.md`, `VOICE.md`, `VOICE_LIVE.md`, `PUSH.md`, `PHASE6_BRIEF.md` | Original project in live commands or narrative. Some documents included owner-bound operational history and worktree instructions. | Replaced project values with placeholders or historical descriptions and updated setup instructions. |
| `docs/AUDIT_PHASES_1-7.md`, `AUDIT_PHASES_6-7.md`, `PHASE7_REPORT.md` | GitHub handles and private repository, original cloud and billing IDs, backup URLs, and session coordination notes | Removed owner-specific operations and retained engineering findings and dated verification summaries. |
| `docs/PHASE1_BRIEF.md`, `PHASE3_BRIEF.md`, `PHASE45_BRIEF.md`, `PHASE7_BRIEF.md`, `ARCHITECTURE.md` | Internal delegation, worktree and agent coordination references. The first brief also named the owner’s project. | Kept product and design requirements, updated the frontend reference and removed internal instructions and resource details. |
| `mobile/PHASE8.md`, `README.md`, `VERIFICATION.md` | Private checkout paths, production API URL, local handoff assumptions or stale prototype delivery claims | Use shared-repository links and operator configuration. Label retained prototype measurements as historical. |
| `README.md`, `docs/TEST_RESULTS.md`, `docs/AUDIT_PHASES_1-3.md`, `docs/AUDIT_PHASES_4-5.md`, `backend/haqmera/{core/localization,assistant/copy}.py` | References to retired checklists, archives or private workflow details | Rewrote the public README, kept dated aggregate results and updated links. |
| `scripts/test_report.py`, `backend/tests/test_routing_evidence.py` | Archive annotation and evidence checks assumed private raw runs and working notes were present | Removed the archive-specific annotation option. Kept reproducible report generation and assertions about language, provenance labels, emulator execution, and mocked versus live evidence. |

No usable API key, private key, service-account JSON, live account password or token was identified in the publication tree. Reserved-domain test addresses and fictional credential fixtures remain in backend and mobile tests. The seeded smoke accounts are generated when those tests run. The legal portal tests include a published government contact. The example env files contain placeholders and public settings. The audit found no owner-specific Cloud Run or Vercel hostname in the final tree.

## Removed files

| Paths | Reason |
| --- | --- |
| `AGENTS.md`, `CHECKLIST.md`, `PROGRESS.md` | Internal assignment, handoff and owner operations notes. |
| `mobile/HANDOFF.md` | Internal paths, delivery instructions and stale prototype workflow. |
| `render.yaml` | Unused Render deployment manifest. Cloud Run and Vercel are the documented targets. |
| `reports/20261129T194142Z/`, `20261130T034556Z/`, `20261130T034649Z/`, `20261130T034741Z/`, `20261130T034839Z/`, `20261130T034936Z/`, `20261130T091510Z/`, `20261201T145247Z/` under `reports/` | All 132 raw artifacts, including JUnit, logs, coverage, manifests and evaluation JSON/Markdown. The runs contained internal filesystem paths and hosts, scenario text and account-scoped diagnostics. The aggregate historical report and test/evaluation code remain. |
| `docs/report_samples/{urdu,punjabi}.png`, `docs/report_samples/phase45/*.pdf`, `docs/report_samples/phase45/*.png`, `docs/report_samples/phase45/demo/*` | 22 generated report PDFs and page captures. Keep the generator and regenerate locally using fictional data. The official legal documents under `backend/haqmera/legal/data/official/` remain. |
| Root `.env.example` | Moved and expanded into `backend/.env.example`; `mobile/.env.example` remains the client template. |

The original sole Git commit contains the removed data. The publication bundle starts from a new root commit with a generic author identity. The original workspace checkout keeps its private history and remains unsuitable for publication.

## Verification

| Check | Result |
| --- | --- |
| Backend lint and format | `uv run ruff check backend scripts` and `uv run ruff format --check backend scripts` passed. |
| Backend suite with Firestore emulator | `2291 passed, 16 deselected, 1 warning` on the requested emulator and demo project. The deselected cases are live-provider tests. The suite now checks public provenance in place of the deleted archive. |
| Frontend | Clean `npm ci`, `npx tsc --noEmit` and `npm run build:web` passed with Node 22. Seven existing Chromium tests passed for language direction, protected deep links and password reset. |
| Local stack | `docker compose config --quiet` passed. `docker compose up --build` could not reach a Docker daemon. Ran Uvicorn and the Expo proxy directly. Both reported local storage and disabled AI at `/ready`. Chromium exercised a protected route, rejected an invalid dev token, then signed in with a valid backend-issued token without persisting it in browser storage. |
| Final content scan | The publication tree had zero hits for the original project ID and number, Google browser-key prefix, Cloud Run/Vercel host suffixes, owner handles, billing IDs, and common private-key and token patterns. |
| Cloud deployments | No services were deployed or provisioned. CI was configured and its commands were exercised locally where available. |

A clean npm install and the npm audit reported 22 moderate entries in the Expo dependency tree, with no high or critical entries. Dependency versions were retained for this preparation.

Before publication, the owner needs to choose a project license, confirm the GitHub owner and repository name, and decide whether to include a public demo link.
