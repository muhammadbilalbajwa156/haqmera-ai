# Phase 3 pre-launch audit

Audited the Phase 3 backend at worktree base `58c03d4` on 2026-12-02. Scope includes HaqDiary, employment and terms, wage calculations, monitoring, reminders, private reports, and offline sync. Findings apply to the checked-out code and local tests. Production revision, Firestore indexes and IAM, Scheduler identity, provider behavior, and phone rendering remain unverified. The audit used synthetic accounts, mocked providers, and the Firestore emulator on `127.0.0.1:8182`.

**Gate.** The worktree fixes the in-scope defects below. Phase 8 should use versioned wage analysis for worker-facing balances. Two high-severity integration findings remain open, and the owner phone checks are pending.

## Requirement trace

Numbers follow the [Phase 3 brief](PHASE3_BRIEF.md). A partial result identifies the unmet behavior in the same row. The [findings](#findings) give recovery and follow-up details.

| Requirement | Status | Implementation and evidence |
| --- | --- | --- |
| Binding architecture and locale rules | IMPLEMENTED | HaqMeraCore dispatches to the Personal Assistant and Rights & Resolution specialists. Phase 3 uses deterministic skills and copy in Urdu, Roman Urdu, Shahmukhi Punjabi and English, with Pakistan day keys. [Registry](../backend/haqmera/agents/registry.py#L69), [locale copy](../backend/haqmera/automation/copy3.py#L9), [Pakistan date test](../backend/tests_p3/ai/test_diary_automation.py#L106), [copy tests](../backend/tests_p3/copy/test_diary_copy.py#L32). |
| 4. Work dates, attendance, hours, overtime, payments and methods, advances, deductions, holidays, absences, notes and attachments | IMPLEMENTED | The diary input carries the record kinds and receipt fields. Owner-scoped writes keep a job, terms reference and UTC create/update timestamps. Employment bootstrap and archives preserve historical scoping. [Diary input](../backend/haqmera/schemas/diary.py#L138), [storage writes](../backend/haqmera/storage/diary.py#L412), [CRUD and views test](../backend/tests_p3/api/test_phase3_api.py#L16), [terms and archive test](../backend/tests_p3/api/test_audit_runtime.py#L83). |
| 4. Complete modification history | PARTIAL | Corrections preserve the original and the most recent revisions. Intermediate revisions age out beyond the embedded cap. [Storage](../backend/haqmera/storage/diary.py#L663), [cap test](../backend/tests_p3/storage/test_diary_store.py#L498). |
| 5. Spoken and typed wage capture, compound split, job/date/amount/hours, clarifications, readback, approval, recalculation, retry | IMPLEMENTED | The skill validates supported utterances and proposes one or two records. The applier writes an approved compound operation atomically. The assistant text flow and voice transcript flow share the path. Explicit button actions use zero model calls. Device speech recognition and playback still need owner testing. [Parser](../backend/haqmera/agents/diary.py#L258), [readback](../backend/haqmera/agents/diary.py#L486), [approval persistence](../backend/haqmera/runtime/state_changes.py#L87), [confirmation recovery test](../backend/tests_p3/api/test_audit_runtime.py#L98), [mocked natural-language scenarios](../backend/tests_p3/ai/test_diary_assistant.py#L15). |
| 6. Decimal daily, hourly, weekly and monthly engine, historical terms, proration, reconciliation, advances, deductions and overtime | PARTIAL | The Phase 3 ledger uses effective terms, allocates paisa deterministically, holds uncertain matches for review, and leaves uncomputable expected amounts and balances null. Contractual terms supply the overtime rule. Verified statutory rule provenance belongs to the rights workflow and is absent from this ledger contract. The Phase 1 summary takes its agreement from current employment. [Engine](../backend/haqmera/ledger/engine.py#L407), [reconciliation](../backend/haqmera/ledger/receipts.py#L88), [summary](../backend/haqmera/api/routes.py#L162), [rounding tests](../backend/tests_p3/ledger/test_ledger_windows_api.py#L88), [conflicting receipt test](../backend/tests_p3/api/test_final_audit.py#L290). |
| 7. Event-driven and scheduled monitoring for all eight alert kinds, with contextual classification | PARTIAL | The detector covers day and closed-period shortfalls, three consecutive recorded days, missing salary, repeated partials, unexplained deductions, overtime, carried balances and record gaps. Writes trigger recomputation and scheduled recovery. Historical alerts outside the two-month reconciliation window can remain stale after corrections. [Detector](../backend/haqmera/monitoring/detectors.py#L336), [monitoring run](../backend/haqmera/monitoring/service.py#L49), [detector tests](../backend/tests_p3/monitoring/test_detectors.py#L22), [historical behavior test](../backend/tests_p3/monitoring/test_service.py#L281). |
| 8. Proactive zero-model briefing with today/month cash, outstanding, alerts, next scheduled pay, available help and listening policy | PARTIAL | Greeting facts carry source IDs and suppress truncated totals. Job selection can switch to the job associated with the top alert. Cash fact fields carry no job ID, and spoken cash labels do not name that job. Quiet mode and the short listening policy are implemented. Owner must validate microphone permission, playback and foreground transitions. [Briefing](../backend/haqmera/assistant/greeting.py#L149), [greeting tests](../backend/tests_p3/ai/test_diary_automation.py#L192), [bounded read test](../backend/tests_p3/api/test_final_audit.py#L253). |
| 9. Seven reminder kinds, configurable, disableable, durable and idempotent | IMPLEMENTED | Pakistan wall-clock recurrence supports daily recording, missing records, upcoming and overdue salary, follow-ups, and weekly/monthly review reminders. Each occurrence is claimed transactionally with its notification. Quiet mode or withdrawn wage consent suppresses delivery. [Routes](../backend/haqmera/api/reminders.py#L38), [scheduler](../backend/haqmera/automation/reminders.py#L141), [atomic retry test](../backend/tests_p3/storage/test_diary_store.py#L257), [preference and consent test](../backend/tests_p3/storage/test_diary_store.py#L528). |
| 10. Private evidence, optional extraction and reviewed financial writes, with complaint references | IMPLEMENTED | Owner-scoped upload, read and download enforce media and size checks. Extraction is budgeted and returns a candidate. Financial writes require separately validated worker input and verified evidence ownership. The evidence vault retains references for Phase 5. [Upload](../backend/haqmera/api/evidence.py#L131), [extraction admission](../backend/haqmera/api/evidence.py#L306), [evidence-link transaction](../backend/haqmera/storage/diary.py#L274), [security test](../backend/tests_p3/security/test_phase3_security.py#L189), [consent test](../backend/tests_p3/api/test_audit_runtime.py#L161). |
| 11. DB-backed per-job date ranges and chart data | PARTIAL | Day/week/month series carry time, overtime, attendance, expected, allocated receipts, outstanding and shortfalls. Payment frequency has no first-class time series. Multiple jobs require one request per job. [Analysis](../backend/haqmera/api/ledger_api.py#L176), [series](../backend/haqmera/ledger/analytics.py#L36), [cross-period API test](../backend/tests_p3/ledger/test_ledger_windows_api.py#L26). |
| 12. Real private reports, all six kinds, period, reviewable formulas and record/evidence attribution | IMPLEMENTED | Localized PDF uses vendored and shaped fonts. Private CSV includes period, day and finding rows with stable column names and blank unavailable figures. The worker opts into name inclusion. Metadata, paginated report history and byte verification are implemented. [PDF](../backend/haqmera/reports/pdf.py#L177), [CSV](../backend/haqmera/reports/csv.py#L21), [report routes](../backend/haqmera/api/reports_api.py#L132), [localized PDF tests](../backend/tests_p3/reports/test_pdf.py#L20), [CSV API test](../backend/tests_p3/api/test_final_audit.py#L137). |
| 13. Offline sync with client IDs, operation keys, independent item results and version conflicts | IMPLEMENTED | Batch writes preserve order and report duplicate, conflict and rejected items. A jobless create stays bound to its original job on retry. Conflicts return the stored version. Pending status, the durable queue and account-scoped logout cleanup are client responsibilities. [Sync service](../backend/haqmera/sync/service.py#L29), [mixed results test](../backend/tests_p3/api/test_phase3_api.py#L55), [primary switch test](../backend/tests_p3/api/test_final_audit.py#L85). |
| 14. Firestore terms, records, evidence, alerts, monitoring, sync, and reminders with indexes, transactions and versioning | PARTIAL | Both adapters implement worker-scoped transactional writes and durable indexes. Diary and report lists paginate. Several legacy and notification reads remain limit-only. The incremental summary store described in the brief is absent. [Adapter](../backend/haqmera/storage/diary.py#L230), [indexes](../firestore.indexes.json), [concurrency test](../backend/tests_p3/storage/test_diary_store.py#L124), [report pager test](../backend/tests_p3/storage/test_diary_store.py#L555). |
| 15. Diary CRUD/sync, wages/analysis/discrepancies/investigation, attendance, overtime, alerts, reports and reminders | IMPLEMENTED | These operations are typed and authenticated. Optional download format, saved report pagination and notification read are also documented. See Phase 8 gaps for legacy navigation and notification UX beyond the listed routes. [Diary routes](../backend/haqmera/api/diary.py#L166), [ledger endpoints](../backend/haqmera/api/ledger_api.py#L176), [alerts](../backend/haqmera/api/alerts.py#L32), [API contract](API_CONTRACT.md#phase-3-diary-and-wage-intelligence), [OpenAPI tests](../backend/tests_p3/api/test_audit_runtime.py#L203). |
| 16. Assistant skills for capture/history/discrepancies/reminders/reports/evidence/dispute | PARTIAL | Recording, alert review, reminder proposals and dispute handoff have paths. The report skill prepares a form affordance. Ledger figures, evidence linking and report generation complete through explicit APIs. The assistant lacks one complete per-job read and attach workflow for all diary history and metrics. [Skill](../backend/haqmera/agents/diary.py#L615), [natural-language tests](../backend/tests_p3/ai/test_diary_assistant.py#L15), [real report tests](../backend/tests_p3/api/test_phase3_api.py#L136). |
| 17. Zero LLM calls on routine paths and bounded reads | IMPLEMENTED | Wages, attendance, analytics, detectors, reminders, greeting and report rendering run deterministically. Supplemental receipt reads have hard bounds and fail closed. [Read bounds](../backend/haqmera/api/ledger_api.py#L143), [receipt reads](../backend/haqmera/ledger/receipts.py#L28), [zero-call audit test](../backend/tests_p3/monitoring/test_service.py#L226), [explicit action test](../backend/tests_p3/api/test_final_audit.py#L325). |
| 17. Incremental summaries with reconciliation | MISSING | Analytics reconstructs the bounded period from source records. Monitoring persists findings and events. Neither path maintains an incremental financial summary. [Analysis](../backend/haqmera/ledger/analytics.py#L36), [monitoring reconciliation](../backend/haqmera/monitoring/service.py#L85), [bounded-range test](../backend/tests_p3/monitoring/test_service.py#L268). |
| 17. Measured usage, latency and cost | PARTIAL | Local deterministic and mocked evaluations ran with recorded counts and timings. This audit made zero live requests. Historical live numbers remain separate evidence and cannot certify the current deployment. [Ledger evaluator](../backend/evaluations/phase3/run_ledger_eval.py), [diary evaluator](../backend/evaluations/phase3/run_diary_nl_eval.py), [production runbook](PRODUCTION.md). |
| 18. Auth, ownership, security, rates, validation, idempotency, correction, export and deletion | PARTIAL | Signed principal scoping, validation, idempotent writes, private artifact checks, export, deletion fencing and confirmation are exercised. A shared consent race can persist a pending proposal after withdrawal. The final financial write now rechecks consent transactionally. [Security tests](../backend/tests_p3/security/test_phase3_security.py#L70), [account bundle and deletion test](../backend/tests_p3/api/test_phase3_api.py#L203), [confirmation race regression](../backend/tests_p3/api/test_final_audit.py#L216), [shared pending check](../backend/haqmera/security/consent.py#L36). |
| 19. At least 100 realistic evaluation scenarios and Phase 1/2 regressions | IMPLEMENTED | The local evaluators cover 74 ledger, 45 monitoring and 51 mocked natural-language cases. Local and emulator tests also exercise idempotency, account isolation, concurrent writes, failure recovery and speech decision policy. Live provider accuracy and real-phone acceptance remain owner checks. [LEDGER fixtures](../backend/evaluations/datasets/ledger_golden.jsonl), [monitoring fixtures](../backend/evaluations/datasets/monitoring_golden.jsonl), [diary language fixtures](../backend/evaluations/datasets/diary_nl_scenarios.jsonl). |
| 20. Integration docs for Dashboard, Live Assistant, HaqDiary, Notifications, Profile and Observatory | IMPLEMENTED | Screen guidance, offline recovery, request examples and Phase 3 status are documented. The integration matrix below lists remaining gaps. [Frontend integration](FRONTEND_INTEGRATION.md#phase-3-dashboard-data), [API contract](API_CONTRACT.md#phase-3-diary-and-wage-intelligence). |

## Findings

### Fixed in this worktree

| ID | Severity | Defect and fix | Regression |
| --- | --- | --- | --- |
| F1 | High | A narrow earned-date read could lose a matching legacy receipt or miss conflicting diary coverage on a later cash date. Analysis, monitoring, reports and greeting now load bounded receipt-date context. Conflicting allocations are held for review. | [Earned-date and conflicting-coverage tests](../backend/tests_p3/api/test_final_audit.py#L23), [multi-window case](../backend/tests_p3/api/test_final_audit.py#L290). |
| F2 | High | A diary payment could claim a nonexistent, foreign, different-job or incompatible legacy wage link. Writes now verify owner, job, cash amount and cash date in the transaction. Older unmatched links enter review. | [Receipt link regression](../backend/tests_p3/api/test_final_audit.py#L61). |
| F3 | High | Consent could change after a Phase 3 assistant approval check and before the underlying diary/reminder write. The assistant uses the consent-enforcing storage adapter. | [Revocation during approval test](../backend/tests_p3/api/test_final_audit.py#L216). |
| F4 | Medium | Retrying a jobless offline create after changing the primary job returned a false conflict. The transaction uses the original assignment for an equivalent replay. | [Primary job change test](../backend/tests_p3/api/test_final_audit.py#L85). |
| F5 | Medium | A correction could set worked hours lower than overtime and leave a newly invalid record in history. Relevant corrections now validate the combined state. | [Overtime correction test](../backend/tests_p3/api/test_final_audit.py#L118). |
| F6 | Medium | Editing or deleting a record did not make an old or leased monitoring snapshot due again. The transaction reschedules corrections and invalidates a superseded lease. | [Lease regression on both adapters](../backend/tests_p3/storage/test_diary_store.py#L512). |
| F7 | Medium | Standard diary reminder delivery could ignore quiet mode or withdrawn wage consent. The delivery transaction checks both, and follow-ups can use still-relevant read alerts. | [Quiet and revoked consent on both adapters](../backend/tests_p3/storage/test_diary_store.py#L528). |
| F8 | Medium | Monitoring wrote alerts without corresponding in-app notifications. A growing streak also changed its alert ID. Stable IDs, transactional notification dedupe and persistent notification read are now implemented. | [Streak identity](../backend/tests_p3/monitoring/test_detectors.py#L48), [notification API](../backend/tests_p3/api/test_final_audit.py#L182). |
| F9 | Medium | The public reminder endpoint accepted case reminder kinds without a bound case or complaint. Its API and assistant input now accept the seven diary kinds, leaving bound reminders to the case workflow. | [Unbound case reminder test](../backend/tests_p3/api/test_final_audit.py#L208). |
| F10 | High | Download and account ZIP could return object bytes inconsistent with the saved report checksum. Both routes verify the checksum, and direct download also verifies byte size. | [Object tampering regression](../backend/tests_p3/api/test_final_audit.py#L137). |
| F11 | Medium | The PDF library's missing-glyph logger could emit unsupported characters from an opted-in worker name. The renderer replaces unsupported name characters before layout. | [PDF log regression](../backend/tests_p3/reports/test_pdf.py#L60). |
| F12 | Medium | The app had no CSV download or paginated history of generated reports. Both formats now use the private saved-report flow and ZIP export. | [Report API test](../backend/tests_p3/api/test_final_audit.py#L137), [Firestore cursor ties and ownership](../backend/tests_p3/storage/test_diary_store.py#L555). |
| F13 | Medium | A grounded number from clock time could become hours worked in an assistant proposal. The extracted value must match an hour quantity in the utterance. | [Clock-time regression](../backend/tests_p3/ai/test_diary_edge_cases.py#L76). |
| F14 | Medium | Gross pay readback could present gross as the only amount when the worker received less. It now identifies both gross and actual cash, including zero actual cash. | [Gross and zero-cash readback](../backend/tests_p3/api/test_final_audit.py#L325). |
| F15 | High | The greeting could announce a truncated wage page as the full month. Bounded reads now detect truncation and defer totals to HaqDiary. | [63-receipt greeting regression](../backend/tests_p3/api/test_final_audit.py#L253). |
| F16 | Low | A whole-pay-cycle shortfall could be described as a single day's payment. All four locale templates now describe a discrepancy over the recorded period. | [Locale copy regression](../backend/tests_p3/copy/test_diary_copy.py#L68). |
| F17 | Medium | A single offline batch repeated monitoring for each applied row. It now groups reconciliation by trigger and affected job. | [Batch coalescing regression](../backend/tests_p3/api/test_final_audit.py#L355). |

### Open

| ID | Severity | Finding and Phase 8 consequence |
| --- | --- | --- |
| O1 | High | The legacy wage summary calculates historical expected pay from the current employment mirror. A signed local probe reported PKR 2,000 expected in `/wages/summary` and PKR 1,000 for the same work date in the versioned ledger after changing the profile rate. Phase 8 balances need the versioned endpoint. Route the legacy summary through effective-term calculations before offering it as historical expected pay. [Legacy summary](../backend/haqmera/api/routes.py#L162), [versioned analysis](../backend/haqmera/api/ledger_api.py#L176). |
| O2 | High | The shared pending-confirmation writer omits consent validation for diary/reminder proposals. A controlled revocation immediately before persistence still yielded `needs_confirmation` and one pending record. F3 protects the final financial write. The shared runtime owner needs the transaction guard in the proposed diff below. [Pending gate](../backend/haqmera/security/consent.py#L36), [Firestore confirmation transaction](../backend/haqmera/storage/firestore.py#L238). |
| O3 | Medium | Legacy `/wages` lacks cursor, detail and correction operations. The write draft also lacks a job selector. The mobile job selector can use explicit diary writes and a fresh idempotency key. Existing legacy entries have only the job review/reassignment workflow. [Wage routes](../backend/haqmera/api/routes.py#L122), [job review](../backend/haqmera/api/ledger_api.py#L68). |
| O4 | Medium | Alert and notification history have fixed list limits. Notifications have mark-read but lack detail and dismiss, and reminder notifications lack a typed target or employment reference for a direct link to the underlying task. [Alerts and notification routes](../backend/haqmera/api/alerts.py#L32), [notification schema](../backend/haqmera/schemas/diary.py#L488). |
| O5 | Medium | Archived job IDs remain valid for historical calculations, while `GET /employment` has no archive filter or job detail. The settings screen cannot rediscover an archived job from this list alone. [Directory](../backend/haqmera/assistant/employment.py#L27), [archive](../backend/haqmera/assistant/employment.py#L153), [historical lookup](../backend/haqmera/api/phase3_common.py#L45). |
| O6 | Medium | The previous/current-month reconciler leaves older alert states intact after a historical correction. A historical saved alert can disagree with a fresh wage investigation. Use investigative results for the selected historical period. A historical-window reconciliation job remains missing. [Reconciliation window](../backend/haqmera/monitoring/service.py#L58), [existing preservation test](../backend/tests_p3/monitoring/test_service.py#L281). |
| O7 | Medium | The original and recent revisions are retained, with up to 50 embedded entries. The cap means a worker cannot retrieve every intermediary correction. A version-paged immutable revision store is needed for full history. [Revision cap](../backend/haqmera/storage/diary.py#L663), [cap regression](../backend/tests_p3/storage/test_diary_store.py#L498). |
| O8 | Medium | Pay series lack payment frequency, and analytics recomputes from source records. Greeting facts also lack a job tag when the briefing chooses a job tied to an alert. The dashboard can query selected-job analysis. A larger-account benchmark, incremental summaries and explicit figure scope remain open. [Series schema](../backend/haqmera/schemas/diary.py#L562), [briefing selection](../backend/haqmera/assistant/greeting.py#L269). |
| O9 | Low | The running app exposes an OpenAPI schema with 104 paths. The checked-in snapshot has 93 after the Phase 3 updates. The nine report, reminder and notification paths and all 20 schemas they reference matched generation. The integrator should regenerate the complete snapshot after merging the parallel audits. [Checked-in OpenAPI](openapi.json), [exporter](../scripts/export_openapi.py). |

**Counts.** 17 fixed and 9 open. Blocker 0 fixed / 0 open. High 5 fixed / 2 open. Medium 11 fixed / 6 open. Low 1 fixed / 1 open.

## Phase 8 screen-to-API matrix

| Screen | Ready paths | Integration gap |
| --- | --- | --- |
| 2. Onboarding | Onboarding confirm, employment bootstrap, terms list | Validate the employer, start date, pay period, hours and payroll cadence with the worker. A monthly plan without the agreed divisor remains incomplete. |
| 3. Dashboard | Assistant greeting, wage analysis, active alerts | For cards, show the selected job and Pakistan period, preserve unknown values, and show the empty state from `has_records`. Use the versioned ledger for figures. Greeting facts do not identify the job. |
| 4. Live AI Assistant | Session, agent/assistant message and approval | Retain stable operation and confirmation keys through reconnects. Mobile review must handle a compound proposal, separate actual cash from gross, and honor quiet mode. Report affordances open the report form. |
| 5. HaqDiary & wages | Diary CRUD/sync, attendance/overtime, terms, wage analysis/investigation, evidence vault, reports | Paginate diary and reports. Historical legacy wage rows remain limited and immutable. Show record gaps and matching-receipt review distinctly. Use explicit diary writes for job selection and resume sync conflicts with a human decision. |
| 6. Rights & employment | Employment list and terms plus Phase 4 legal routes | Separate a contractual diary calculation from a verified legal finding. Archived jobs lack discovery in the employment directory. |
| 7. Complaint & evidence | Evidence upload, review, diary linking, wage investigation | Display the reviewed receipt's amount/date and the diary calculation's allocation. A successful evidence review alone establishes no financial write and performs no external complaint submission. |
| 8. My Cases | Case follow-up reminders from the case workflow | Diary notification payloads expose a source reminder/alert ID. Case-target navigation must use the available case data or a workflow-owned link. |
| 10. Profile & settings | Employment, preferences, reminders, account export/deletion | Apply quiet mode on the device as well as the API. Clear queues, cached reports, file previews and data on account switch. |
| 12. Notifications & alerts | Alert list/detail/read/dismiss, notification list/read, reminders | Notification pagination, detail, dismiss and some typed deep links remain missing. Keep notification read state independent from alert status and refresh both after a write. |
| 13. Agent Observatory | Restricted traces and summary, monitoring events in storage | Distinguish deterministic tools and real model calls. Current public observatory has no worker monitoring-event history view. |

Screens 1, 9 and 11 are covered by the welcome/auth and Maps audits. This worktree has the backend and a voice reference page. It does not contain the Phase 8 mobile repository.

## Owner testing on a real phone

Use a disposable account on an approved test environment and synthetic receipts. Check iOS and Android where the mobile app will ship.

1. **Voice and locales.** Set Urdu, Roman Urdu, Shahmukhi Punjabi and English in turn. Start a voice turn and report ten hours and PKR 1,200 today. For Urdu use “آج میں نے دس گھنٹے کام کیا اور مجھے بارہ سو روپے ملے۔” Confirm that the job, both records, dates, hours and amount appear in the review, with matching script and direction. Decline once and check diary history. Repeat and approve. Verify one workday and one payment, then retry the same operation and confirmation keys and verify the same IDs. Deny microphone permission in system settings and complete the same workflow by typing.
2. **Karachi boundary and two jobs.** Set a phone timezone other than Pakistan. Record on both sides of Pakistan midnight. Confirm proposed work dates and dashboard boundaries use Pakistan time. Set distinct rates on two jobs. Create a record offline for the first, switch the primary from a second phone, reconnect, and verify the queued record stays with its explicitly selected job. Replay the same queue and verify a duplicate response and a single stored row.
3. **Correction conflict and inadequate data.** Load one record on two devices. Change hours on device A, then edit the same cached version on device B. Confirm B shows the server value and allows deliberate reapplication. Try a monthly job with no working-days divisor and verify the UI displays unavailable expected/outstanding totals. For a receipt tagged to the previous period, compare a one-day, weekly and monthly window against the same paid amount and source IDs.
4. **Alerts, reminders and quiet mode.** With daily agreed pay PKR 1,200, seed three consecutive recorded payments of PKR 900, 800 and 700. Check one grouped alert for PKR 1,200 shortfall and one notification for that alert. Add a fourth short day and verify the alert ID persists. Mark the notification read, open the linked alert and dismiss it. Schedule a daily reminder in Pakistan time, enable quiet mode, and verify the next occurrence produces no notification or spoken greeting. Disable quiet mode and verify an eligible later occurrence appears once. Tap through to the correct diary screen.
5. **Receipts and private files.** Upload a synthetic receipt photo, interrupt the upload and retry with the same key. Review the extracted candidates and correct one field. Confirm no diary payment exists until a separate diary write is approved. Generate Urdu and Shahmukhi PDFs and a CSV for the same window. Open them in the device's PDF and spreadsheet apps, inspect RTL joins, amounts, page breaks, PKR decimals and source references, and confirm the opt-in name appears only when selected. Verify file downloads fail under a second account, then verify local report and receipt previews disappear at logout.
6. **Reminder and greeting recovery.** Background and foreground the app around a reminder. Verify the greeting's listen timeout, cancellation and quiet mode, and check reload after a killed app restores only the signed-in account's queue. Confirm a timed-out write uses its original key and the UI waits for a confirmed result before reporting success.

## Contract change requests

No frozen source files were changed. The proposed hunks below are for the integrator and require the corresponding implementation and OpenAPI tests. The effective-term legacy comparison should continue to share the Phase 3 ledger, including weekly/monthly proration. The following draft-input change lets that legacy create path target an owned job when Phase 8 needs it.

```diff
--- a/backend/haqmera/schemas/domain.py
+++ b/backend/haqmera/schemas/domain.py
@@ -103,6 +103,7 @@
     currency: str = Field(default="PKR", pattern="^PKR$")
     hours_worked: Decimal | None = Field(default=None, gt=0, le=24)
     note: str | None = Field(default=None, max_length=280)
+    employment_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{8,64}$")
 
     @field_validator("work_date")
     @classmethod
@@ -113,7 +114,6 @@
 
 
 class WageEntry(WageEntryDraft):
-    employment_id: str | None = None  # None on legacy documents awaiting job review
     entry_id: str
     user_id: str
     source_request_id: str
```

An omitted job keeps the existing primary binding. The direct writer needs a transactional owner/writable-job check and replay normalization for old requests that omitted the job. Preserve legacy persisted rows with omitted or null job IDs. Add a separate versioned correction rather than changing historical wage amounts in place.

```diff
--- a/backend/haqmera/schemas/assistant.py
+++ b/backend/haqmera/schemas/assistant.py
@@ -333,6 +333,7 @@
     ]
     value: str
     source_record_ids: list[str] = Field(default_factory=list)
+    employment_id: str | None = None
 
 
 class AssistantAction(StrictModel):
--- a/backend/haqmera/schemas/diary.py
+++ b/backend/haqmera/schemas/diary.py
@@ -57,7 +57,8 @@
     working_days_per_week: int | None = Field(default=None, ge=1, le=7)
     weekly_holidays: list[str] = Field(default_factory=list, max_length=7)  # Weekday values
     overtime_multiplier: Decimal | None = Field(default=None, ge=1, le=5)
-    overtime_rule_source: Literal["worker_contract", "unknown"] = "unknown"  # never "law" until Phase 4 verifies it
+    overtime_rule_source: Literal["worker_contract", "verified_rule", "unknown"] = "unknown"
+    verified_overtime_source_id: str | None = None
     payday_day_of_month: int | None = Field(default=None, ge=1, le=31)  # monthly salary due day
     payday_weekday: str | None = None  # weekly pay day (Weekday value)
     grace_days: int = Field(default=3, ge=0, le=15)  # before a salary counts as overdue
@@ -496,6 +497,7 @@
     message_key: str
     params: dict[str, str] = Field(default_factory=dict)
     read: bool = False
+    dismissed_at: datetime | None = None
     created_at: datetime = Field(default_factory=utcnow)
     schema_version: int = PHASE3_SCHEMA_VERSION
 
```

Only a trusted rights registry lookup can set the verified-rule ID. Require a valid jurisdiction, effective date and source before applying it. Map a per-job greeting fact to the job selected for its calculation. Keep notification tombstones for deduplication and migrate old rows as undismissed.

The shared Phase 1/2 confirmation persistence owner can close O2 with this hook. The existing Phase 3 proposal types and final write validation still apply.

```diff
--- a/backend/haqmera/security/consent.py
+++ b/backend/haqmera/security/consent.py
@@ -40,6 +40,9 @@
             WageEntryDraft.model_validate(pending.change.payload)
             if not allows(profile, Consent.WAGE_RECORDS):
                 raise ConsentRequired()
+        elif pending.change.kind in {StateChangeKind.DIARY_RECORD_CREATE, StateChangeKind.REMINDER_SET}:
+            if not allows(profile, Consent.WAGE_RECORDS):
+                raise ConsentRequired()
         elif pending.change.kind == StateChangeKind.PROFILE_UPDATE:
             check_profile_patch(profile, ProfilePatch.model_validate(pending.change.payload))
     except ValidationError:
```

## Verification

- Baseline Phase 3 emulator suite before edits had 364 passed.
- Final full emulator run reported `1989 passed, 16 deselected, 1 warning in 212.75s (0:03:32)`. The warning came from the existing Starlette test client dependency.
- The local deterministic evaluator passed 74/74 ledger scenarios and 45/45 monitoring scenarios. The mocked natural-language evaluator passed 51/51. The evaluators wrote their raw output to `/tmp/haqmera-final-audit-phase3`.
- Ruff lint, read-only format and `git diff --check` passed. No dependencies were added.
- Emulator verification used `FIRESTORE_EMULATOR_HOST=127.0.0.1:8182 GOOGLE_CLOUD_PROJECT=demo-haqmera uv run pytest`. The suite's `live` marker remained excluded.

## Files changed

| Directory | Files |
| --- | --- |
| `backend/haqmera/agents`, `assistant` | `diary.py`, `greeting.py` |
| `backend/haqmera/api` | `account_data.py`, `alerts.py`, `ledger_api.py`, `reminders.py`, `reports_api.py` |
| `backend/haqmera/automation` | `copy3.py`, `integrations.py`, `proposals.py`, `reminders.py` |
| `backend/haqmera/ledger`, `monitoring` | `receipts.py`, `detectors.py`, `service.py` |
| `backend/haqmera/reports`, `storage`, `sync` | `reports/csv.py`, `reports/pdf.py`, `storage/diary.py`, `sync/service.py` |
| `backend/tests_p3` | `ai/test_diary_edge_cases.py`, `api/test_final_audit.py`, `copy/test_diary_copy.py`, `monitoring/test_detectors.py`, `reports/test_pdf.py`, `storage/test_diary_store.py` |
| `docs` | `AUDIT_PHASE_3.md`, `API_CONTRACT.md`, `FRONTEND_INTEGRATION.md`, `LEDGER.md`, `openapi.json` |
