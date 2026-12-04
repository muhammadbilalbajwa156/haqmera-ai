# HaqMera AI — Phase 3 brief: HaqDiary & Autonomous Wage Intelligence (from the product owner)

Integrator notes first, then the requirements (faithful summary of the owner's brief).

## Design context at the start of Phase 3
- Shared contracts: `backend/haqmera/schemas/diary.py`, `backend/haqmera/core/phase3.py` (cross-module signatures and
  the `DiaryStore`/`ObjectStore` protocols), `schemas/common.py` (new intents ALERTS_REVIEW, REMINDER_SETUP,
  REPORT_REQUEST), `schemas/envelope.py` (StateChangeKind DIARY_RECORD_CREATE, REMINDER_SET), `config.py`
  (evidence_bucket, scheduler_audience, scheduler_service_account), `storage/collections.py` (Phase 3 collections).
  Frozen — request changes in your report.
- Three runtime AI agents only (HaqMeraCore, PersonalAssistantAgent, RightsResolutionAgent). Wage management and
  monitoring are Personal Assistant skills + deterministic workflows — no new agents.
- Languages: Urdu (default), English, Pakistani Punjabi (Shahmukhi output). Copy in 4 locales: ur, ur-roman, pa, en
  (`haqmera.core.localization.LOCALE_KEYS`). Calendar dates are Pakistan dates (`pakistan_today()`).
- Phase 1 `WageEntry` (users/{uid}/wages) = "day's pay received for work_date"; the ledger reads it as attendance +
  payment for that date. Diary records add attendance-only days, salary/partial/advance payments, deductions,
  holidays, absences, overtime and notes. Never count one payment twice.
- PDF: fpdf2 with HarfBuzz text shaping and the vendored `backend/haqmera/reports/fonts/` (Noto Nastaliq Urdu for
  Urdu/Punjabi, Noto Sans for Latin). Verified: Nastaliq joins, RTL alignment and numerals render correctly.
- Durable scheduling: Cloud Scheduler calls `POST /internal/jobs/run-due` with an OIDC
  token; the endpoint verifies issuer, audience (`scheduler_audience`) and email (`scheduler_service_account`).
  Nothing depends on an in-memory scheduler.
- Push notifications are out of scope: reminders/alerts produce in-app notifications + greeting content.

## Requirements (owner's brief, condensed faithfully)
4. **HaqDiary ledger** per worker: daily attendance, working dates/hours, overtime, agreed wages, received payments,
   payment dates/methods, partial and advance payments, deductions, holidays, absences, receipts, notes; daily, hourly,
   weekly, monthly arrangements; multiple jobs never mixed; every record keeps creation date, modification history,
   ownership and the applicable terms; Asia/Karachi calendar, consistent UTC timestamps.
5. **Spoken/typed wage recording** (ur/pa/en/Roman Urdu, compound "آج میں نے دس گھنٹے کام کیا اور مجھے بارہ سو روپے
   ملے"): understand language → pick the job → amount → date → hours → find missing/ambiguous info → read back →
   confirm → save validated record → recalculate → answer in the worker's language. Never invent amounts, dates,
   attendance or hours. Retried voice requests must not duplicate.
6. **Deterministic wage engine** (Decimal/minor units, no LLM arithmetic): daily, hourly, weekly, monthly; expected
   vs received; outstanding; partial; advances; deductions; overtime only where the agreement/verified rule exists;
   historical terms; reconciliation. Contractual shortfall ≠ legal violation. Never divide monthly salary by 30 by
   assumption. Insufficient information → INCOMPLETE status, not a guess. Originals preserved; auditable corrections.
7. **Autonomous monitoring** (event-driven on every data change; deterministic; no Gemini): below-agreed payments;
   3 consecutive underpaid recorded workdays (example: agreed 1,200; received 900, 800, 700 → shortfall 1,200);
   missing scheduled salary; repeated partial payments; unexplained deductions; overtime discrepancies; outstanding
   carried forward; missing records. Distinguish missing records, authorised deductions, advances and genuinely
   overdue pay. Never label everything exploitation or a legal violation.
8. **Proactive spoken briefing** (extend Phase 2 greeting, zero model calls): today's earnings, month received,
   outstanding, important discrepancies, upcoming salary dates, available help. Underpayment example: "آپ کو مسلسل تین
   کام کے دنوں سے طے شدہ اجرت سے کم رقم مل رہی ہے۔ آپ کی کل بقایا رقم 1,200 روپے ہے۔ کیا آپ چاہتے ہیں کہ میں اس
   معاملے میں آپ کی مدد کروں؟" Listen briefly when authorised; respect quiet mode, mic permission, preferences.
9. **Reminders** (durable, idempotent, customisable/disable): daily wage recording, missing records, upcoming salary,
   overdue salary, payment follow-ups, weekly and monthly summaries. No duplicates, no AI calls.
10. **Evidence**: receipts, screenshots, bank transfers, agreements, photos; private storage with ownership checks;
   Gemini multimodal extraction only when needed (amount, date, description); untrusted; worker verification before
   any financial change; references kept for Phase 5 complaints.
11. **Analytics** (DB-backed, date ranges, per job): today/week/month earnings, expected vs received, outstanding,
   attendance, hour trends, overtime, payment frequency, underpayment history; chart-ready series; no fictional data.
12. **PDF reports** (ur/en/pa, real downloads): daily statement, weekly, monthly earnings, attendance, outstanding
   calculation, discrepancies; period, worker-approved details, calculation breakdown, record references; clearly
   separate worker-recorded information from independently verified evidence.
13. **Offline sync**: client record IDs, idempotency keys, pending status, safe batch sync, duplicate protection,
   version-aware conflicts (never silently overwrite), clear errors; logout clears account-specific cache (frontend).
14. **Firestore**: terms versions, records, alerts, reminders, evidence, monitoring, sync, summaries; indexes,
   pagination, transactions, ownership, schema versions; no double counting.
15. **API**: diary records CRUD + `/diary/sync`; wages (reuse POST/GET `/wages`, `/wages/summary`) + `/wages/analysis`,
   `/wages/discrepancies`, `/wages/investigate`; `/attendance` GET/POST; `/overtime` GET/POST; alerts list/get/read/
   dismiss; reports POST wages/attendance + GET `/reports/{id}`; reminders GET/POST/PATCH. Reuse, don't duplicate.
   OpenAPI, typed schemas, stable errors.
16. **Assistant tools**: record wage/attendance/payment/overtime, earnings, outstanding, history, discrepancies,
   create reminder, active alerts, prepare report, attach evidence, initiate dispute assistance (→ Rights & Resolution).
   Ownership, validation, limits, confirmation; known app actions bypass model routing; orchestrator keeps control.
17. **Zero LLM calls** for calculations, attendance, analytics, detection, monitoring, reminders, greetings, PDFs.
   Bounded queries, incremental summaries with reconciliation. Measure real usage/latency/cost.
18. **Security/integrity**: isolation, auth, ownership, idempotent payments, duplicate detection, transactions,
   injection resistance, secure documents, rate limits, validation, safe corrections/deletion, export, account deletion.
19. **≥100 realistic scenarios** (languages, arrangements, multiple jobs, partial/advance/deduction, overtime, 3-day
   underpayment, missing records, delays, duplicates, offline sync, concurrency, wrong extraction, missing agreement,
   cross-account, quota exhaustion, spoken briefings). Targets: 100% deterministic calc accuracy; 0 duplicate
   payments; 0 cross-account access; 0 fabricated records; 0 LLM calls in routine paths; summaries from confirmed
   records; graceful model failures. Run Phase 1+2 regressions. Separate live vs mocked results.
20. **Frontend docs**: Main Dashboard, Live AI Assistant, HaqDiary & Wage Management, Notifications & Alerts,
   Profile & Settings, Agent Observatory.
