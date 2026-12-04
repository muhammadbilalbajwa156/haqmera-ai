# HaqMera AI — Phase 4 + 5 brief: Rights & Employment Intelligence, Evidence, Complaints & Cases

Owner's combined master brief, condensed faithfully. Integrator notes first.

## Design context at the start of Phases 4–5
- Shared contracts: `backend/haqmera/schemas/rights.py` (all models + `COMPLAINT_TRANSITIONS`),
  `backend/haqmera/core/phase45.py` (cross-module names/signatures + `RightsStore` protocol),
  `backend/haqmera/storage/collections.py` (`PHASE45_COLLECTIONS`). Frozen — request changes in your report.
- Exactly three runtime agents remain: HaqMeraCore, PersonalAssistantAgent, **RightsResolutionAgent** (now real).
  Existing intents route to it: LABOUR_RIGHTS, EMPLOYMENT_CONTRACT, EVIDENCE_UPLOAD, EVIDENCE_ANALYSIS,
  COMPLAINT_PREPARATION, COMPLAINT_TRACKING, SUPPORT_CENTRE_SEARCH. No new runtime agent.
- Reuse: Phase 3 evidence API/storage (`api/evidence.py`, collection `evidence`, private object store
  `storage/objects.py`, staged artifacts), PDF engine (`reports/pdf.py` fonts + HarfBuzz shaping), ledger
  (`ledger.engine.compute_ledger`), monitoring alerts, reminders/notifications, account export/delete, consent,
  rate limiting, idempotency, ApiResponse envelope, OpenAPI export (`scripts/export_openapi.py`).
- Google Cloud is offline until tomorrow (credits). Build and test locally (Firestore emulator, fakes for Gemini).
  Live Gemini runs are deferred and must be reported as NOT RUN, never as passed.
- Languages: Urdu (default), English, Punjabi (Shahmukhi). Contracts/complaints: Urdu or English PDF; Punjabi gets an
  explanation (on screen / spoken), not a legal document.

## Non-negotiables
- Never invent laws, sections, minimum-wage amounts, notifications, URLs, contact details or procedures. Unverifiable
  → `verification_status=unverified`, never presented as current law.
- Separate: verified legal provisions · user-provided terms · potential concerns · missing information · general
  guidance. Contractual discrepancy ≠ legal violation; never declare an employer guilty.
- Deterministic code for money, status transitions, evidence metadata, documents. Gemini only for language
  understanding, phrasing from retrieved sources, and multimodal extraction. Validate every model output.
- AI extraction never changes financial records or complaint facts until the worker confirms each field. A readable
  document does not prove authenticity.
- Mandatory review: draft → present → corrections → evidence add/remove → explicit approval bound to version +
  content hash → record timestamp. Any edit invalidates approval.
- Never send complaints, contact employers/authorities, or disclose evidence automatically. Handoff = show verified
  portal/address/contacts/checklist + record user-initiated events. Statuses kept distinct; "submission confirmed"
  only with a user-supplied confirmation or authorised integration; never because a PDF/portal/link happened.
- Cases: internal status separate from external (authority) status; never fabricate official progress.
- Security: ownership on every record, no IDOR, private storage, short-lived signed URLs (or owner-only streaming
  where signing is unavailable locally), file validation, PII-free logs, audit events, export + deletion.
- Notifications respect language, preferences, quiet mode, consent; no duplicates.

## Features (sections 3–9 of the owner's brief)
- **Legal knowledge**: source registry (title, authority, jurisdiction, category, official URL, publication &
  effective dates, version, last verified, status, extracted content, provisions). Focus: Pakistan + Punjab labour law
  (minimum wage notifications, hours/overtime, wage payment & deductions, conditions, health & safety, leave,
  complaint procedures & authorities). Extensible to other provinces. Retrieval with metadata filters, citations,
  jurisdiction awareness.
- **Rights assistant** (Urdu/English/Punjabi, voice via existing stack): personalised by province, occupation,
  employment type, wage, hours, overtime, duration, payment schedule, documents, wage records, verified sources; every
  answer gives sources, jurisdiction, effective dates; uncertain ≠ definitive.
- **Employment assessment**: wage/hours/overtime/payments/conditions vs verified requirements → summary, info,
  potential concerns, supporting records, legal refs, missing info, next actions.
- **Contract generator**: collect fields → editable draft (Urdu/English PDF, Punjabi explanation), versions, editing,
  regeneration, linked to employment profile, add to evidence vault. Always labelled a DRAFT.
- **Worker protection**: unpaid wages, deductions, unsafe conditions, harassment, threats, forced labour, other →
  essential follow-ups only, urgent safety first, options, verified referrals, documentation help; never accuse;
  never contact anyone without approval.
- **Evidence vault**: receipts, bank screenshots, contracts, WhatsApp exports/screenshots, photos, audio statements,
  documents; validation, ownership, private storage, short-lived signed URLs, metadata, categories, integrity hash,
  access history, delete, retention. Malware scanning only if infrastructure supports it (say so honestly).
- **AI extraction**: document type, worker/employer names, amount, date, transaction ref, salary period, employment
  details, statements, dates → fields + confidence + evidence ref + unreadable fields + timestamp; user review.
- **Investigation** (deterministic): Phase 3 ledger/alerts + Phase 4 profile/terms/contract/legal + Phase 5 confirmed
  evidence → reported issue, user's account, confirmed info, unverified info, calculations, evidence, missing
  evidence, legal provisions, uncertainties, next steps.
- **Complaint drafts**: worker/employer/employment, issue, dates, calculations, payment history, evidence list, legal
  refs, requested resolution; Urdu/English PDF + Punjabi explanation; editable; versioned; provenance labels
  (user-reported / system-calculated / document-extracted / legally sourced).
- **Official handoff**: authority registry with verified portals/addresses/contacts/required documents/checklists;
  record user-initiated events; statuses Draft → Awaiting review → Approved → Portal opened → Handoff attempted →
  Submission confirmed → Official reference received → Under review → Resolved → Closed.
- **Cases**: id, owner, category, employment ref, complaint version, evidence, investigation, internal status,
  authority, official reference, timestamps, timeline, notes, reminders, resolution, downloadable report; create from
  approved complaint, list active/resolved, attach evidence, notes, references, export, delete.
- **Reminders**: incomplete complaints, missing evidence, pending approval, follow-ups, requested documents, case
  updates — via the existing durable reminder/notification system.

## API (reuse/extend existing routes; all authenticated, validated, rate-limited, documented)
Rights: GET /rights · POST /rights/ask · GET /rights/sources · GET /rights/minimum-wage · POST /rights/check ·
POST /contracts/generate · GET /contracts · GET /contracts/{id} · PATCH /contracts/{id} · GET /protection/resources ·
POST /protection/assess. Evidence: POST /evidence/upload (alias of existing POST /evidence) · GET /evidence ·
GET /evidence/{id} · DELETE /evidence/{id} · POST /evidence/analyse. Complaints: POST /complaints/investigate ·
POST /complaints/generate · GET /complaints · GET /complaints/{id} · PATCH /complaints/{id} ·
POST /complaints/{id}/approve · POST /complaints/{id}/handoff · POST /complaints/{id}/reference.
Cases: GET /cases · GET /cases/{id} · POST /cases/{id}/evidence · POST /cases/{id}/follow-up · GET /cases/{id}/report.

## Testing & docs
≥150 meaningful scenarios (legal retrieval, outdated/missing sources, citations, unsupported-claim prevention,
minimum-wage verification, employment types, contract generation/versioning, evidence validation/authorization/
extraction failures/low confidence/confirmation/deletion, investigation completeness/conflicts/dates/unverified,
complaint drafting/editing/versioning/approval/revocation/unauthorized handoff/duplicates/PDF, cases ownership/
status/timeline/reminders/references/export/deletion, agent routing ur/en/pa, invalid model output, tool failures,
token tracking, no unnecessary LLM calls). Docs: architecture, schema, API, env vars, Gemini config, legal source
ingestion, evidence storage, security, tests, deployment, limitations, and the 14-step end-to-end demo (Urdu unpaid
wage question → verified guidance → review wages → upload receipt → review/confirm extraction → investigate →
discrepancies → draft complaint → approve → download PDF → open verified portal → record reference → track case).
