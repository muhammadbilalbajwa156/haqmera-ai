# Employment drafts, investigations and complaints

The document routes use the existing FastAPI authentication, request limits and `ApiResponse` envelope. The
application integrator mounts `haqmera.api.contracts.router` and `haqmera.api.complaints.router` under
`/api/v1`. All resource lookups use the verified caller. Passing another worker’s resource ID yields the same
404 as passing a missing ID. Document and explanation generation use zero model calls.

## Employment contracts

| Method and path | Request |
| --- | --- |
| POST `/contracts/generate` | `fields` matching `ContractInput`, with optional `employment_id` and PDF `language` (`ur` or `en`) |
| GET `/contracts` | Optional `limit` up to 50 |
| GET `/contracts/{id}` | Returns current version and history |
| PATCH `/contracts/{id}` | Current `base_version`, partial `fields` and optional `language` |
| GET `/contracts/{id}/pdf` | Optional `version`. Streams a private PDF attachment |
| POST `/contracts/{id}/to-evidence` | Publishes the current draft to the private vault with wage-record consent. Returns its ID, category and digest |
| GET `/contracts/{id}/explanation` | Optional `language=ur\|pa\|en` and `script=native\|roman` |

Omitted contract fields can be prefilled from the worker’s consented profile, selected job and terms applicable on
the draft’s start date. Explicit values take precedence. Supply fields that are still missing. Every PDF says
**DRAFT** and explains that generating it does not sign it or confer legal validity. The API and Punjabi
explanation use the same saved draft. Updates keep prior versions, and attaching a new version leaves earlier
vault items available under their own evidence IDs.

## Investigate a period

Send `POST /complaints/investigate` with `issue`, `start`, `end`, and optional `employment_id`, `evidence_ids`,
`assessment_id` and `user_account`. Unless provided explicitly, evidence is selected from the job’s contributing
ledger records and their attachment links. Wage-record consent is required. The investigation runs the same
assessment and payment-timing checks as `/rights/check` on current records. An explicit assessment must belong
to the same worker, job and period. It appears in `historical_assessment` with its original timestamp and any
available sourced facts. Those historical facts are separate from the current findings and complaint figures.

The investigation retains the worker’s narrative and agreed terms as reported context. A reviewed extraction
must come from an active, owned item. Pending and rejected values never become complaint facts. Contradictory
reviewed values and malformed dates stay in the investigation for review. A readable receipt and a worker-reviewed
extraction leave document authenticity open. Recorded payments and quantities extracted from a receipt retain
their own provenance. Reconciled receipts carry receipt IDs, actual payment dates, earned coverage, explicit
gross amounts when available and cash received. A comparison requires one linked receipt and a worker-reviewed
`payment_amount_kind` of `gross` or `cash`. Unknown types or unavailable components require review. The cash
allocation supplies the balance. Earned dates must be within the selected period. An actual payment date can
fall outside that period when it matches a linked receipt allocated to the period. Future dates, mismatched
dates, amount discrepancies, monitoring alerts and assessment concerns are returned as uncertainties. An
outstanding figure comes from a complete ledger for the exact selected period.

## Review and hand off a complaint

| Method and path | Request |
| --- | --- |
| POST `/complaints/generate` | `investigation_id`, optional PDF `language` and `authority_id`, and optional `overrides`. Requires `Idempotency-Key` |
| GET `/complaints` | Optional `limit` up to 50 |
| GET `/complaints/{id}` | Returns version history, approval, status and verified handoff details when available |
| PATCH `/complaints/{id}` | Current `base_lock` and `patch`. Creates a new version for review |
| POST `/complaints/{id}/approve` | Exact current `version` and `content_sha256` |
| POST `/complaints/{id}/handoff` | Approved `version` and `content_sha256`, worker-reported `action`, approved `authority_id` when present, and optional `note` |
| POST `/complaints/{id}/reference` | Submitted `version` and `content_sha256`, worker-supplied `official_reference`, approved `authority_id` when present, and optional `note` |
| GET `/complaints/{id}/pdf` | Optional `version`. Streams a private PDF attachment |
| GET `/complaints/{id}/explanation` | Optional `language=ur\|pa\|en` and `script=native\|roman` |

1. Generate the complaint from the investigation. Edit worker or employer details, description, requested
   resolution, evidence selection, or PDF language. To change a calculation or extracted fact, correct the source
   record and run the investigation again. Removing evidence from a draft also removes its extracted facts.
2. Read the chosen version before approving. The version and digest bind approval to the exact content. A stale
   version or hash receives 409. Any accepted edit clears current approval and keeps the earlier approval history.
   The first approval creates a case. Before submission, a newer approval updates the case to the new version.
   After submission, edits create amendments. The complaint’s status, official reference and case track the
   `submitted_version` while the latest amendment has its own review and approval.
3. A verified authority for the issue and jurisdiction may provide a portal, contact details and checklist.
   `portal_opened` and `handoff_attempted` record what the worker reports doing. To confirm a submission, the worker
   explicitly sends `submission_confirmed_by_user`. A reference may be recorded after submission confirmation.
   When the complaint has no assigned authority, the worker can record submission confirmation and a reference
   with the authority field omitted. Portal opening requires a verified portal. Workers decide whether to open
   a portal, share evidence or submit.
4. The complaint transition, handoff record, audit event and case projection are saved in one transaction.
   Case timeline entries identify the version and action. The exact same action and payload can be retried
   at the resulting state. Use the submitted version and digest when recording its reference after an amendment.
5. Workers record external `under_review` and `resolved` progress from the linked case. Closing the case closes
   the complaint. Internal case resolution remains independent of reported authority progress.

An identical generation request reuses its original complaint and version-one defaults, even if a preference
changes or linked evidence is later removed. The operation key binds the investigation ID, explicitly supplied
language and authority, and overrides. Reuse with a different request yields 409. Legacy operation records
compare the request against the initial document’s resolved values.

Evidence and handoff details stay in the worker account. Complaint PDFs show provenance, evidence IDs, available
integrity prefixes and verified citations with their dates. Case PDFs also list case-only attachments separately
from the tracked complaint’s attachments and include case timeline details. English and Urdu are PDF languages.
English, Urdu, Roman Urdu and Shahmukhi Punjabi are supported for screen or spoken explanations.

## Verified official complaint portals

HaqMera lists official destinations and the worker opens the link and submits the complaint personally. The backend
and AI never submit, fill in or contact an authority. Listing portals or reading a complaint writes nothing. The
complaint status changes only when the worker reports an action with `/handoff`. A reported `portal_opened` is
recorded as such and the linked case stays `not_submitted` until the worker sends `submission_confirmed_by_user`.
A reference can only follow that confirmation.

`GET /complaints/portals?issue=&jurisdiction=&language=&script=` returns `portals` (verified records with a link)
and `other_contacts` (verified referrals without a link) for `issue` in `wages`, `unsafe_conditions`, `harassment`,
`social_security`, `government_service` and `other`. Each option carries the verified authority record, a localized
name and steps for `ur`, `ur-roman`, `pa` or `en`, and a note that opening the link does not submit anything.
Urdu, Roman Urdu and Shahmukhi copy is new and returns `needs_native_review: true` until reviewed by native
speakers. Complaint responses include `portal_options` for the current version’s issue and province. Complaint
generation suggests the first reachable destination from the same mapping: wage, deduction, overtime,
minimum-wage, termination, safety and other complaints go to the Pakistan Citizen’s Portal, and harassment keeps
the Punjab referrals before FOSPAH. The ombudsman offices handle complaints about how a government department or
institution acted. They are offered for `social_security` and `government_service` and can be chosen for `other`.
Only verified, non-emergency records whose source and portal are HTTPS links on a `.gov.pk` host are exposed.
[Mapping](../backend/haqmera/legal/portals.py), [tests](../backend/tests_p45/legal/test_portals.py),
[route tests](../backend/tests_p45/documents/test_portals_api.py).

All entries were retrieved on 2026-12-02 from the issuing government site. Digests are in the
[registry](../backend/haqmera/legal/data/registry.json).

| Destination | Complaint link | Phone | Source page |
| --- | --- | --- | --- |
| Pakistan Citizen’s Portal (PM Performance Delivery Unit), federal | [web.citizenportal.gov.pk](https://web.citizenportal.gov.pk/). Official Android and iOS apps are linked from the source | Not published on the source | [citizenportal.gov.pk](https://citizenportal.gov.pk/) |
| Wafaqi Mohtasib (Federal Ombudsman), federal government agencies only | [Online Complaint](https://mohtasib.gov.pk/Detail/NWRkZDJmMTYtZmRiOC00MTAyLTk2ZDItZGVlNTkxMTdmNTEz) (OTP verification) | 1055 | [Making a Complaint](https://mohtasib.gov.pk/Detail/ODE2MWM4M2QtNDM5NS00OTc2LThlZmEtYzQ0NzViYWFmMTgz) |
| Ombudsman (Mohtasib) Punjab, Punjab government agencies only | [Register a Complaint (Residential Pakistanis)](https://ombudsmanpunjab.gov.pk/register-complaint-residential-pakistanis) | 1050 | [E-Complaint](https://ombudsmanpunjab.gov.pk/e_complaint), [Who can lodge](https://ombudsmanpunjab.gov.pk/who_can_lodge_complaint) |
| FOSPAH, workplace harassment | [complaints.fospah.gov.pk](https://complaints.fospah.gov.pk/) (account with CNIC, email and phone) | 92 51 9218845 | [FAQs](https://fospah.gov.pk/Detail/NDQwNzYyODktYTMzZi00ZmM4LTliOWItNTZhNTA5MDE5OTFi) |

The Mohtasib Punjab and FOSPAH servers omit an intermediate certificate. Their pages were fetched with full TLS
verification after adding the issuer published in the certificate. Browsers do the same. The Mohtasib Punjab
registration page embeds a form on `opmispunjab.gov.pk` whose firewall blocked this environment, so only the
official page that hosts it was checked.

### Not shown to workers

These were researched but could not be fetched live from an official page over valid HTTPS on 2026-12-02. They
remain absent from the registry until an owner verifies them.

| Candidate | Reason |
| --- | --- |
| Punjab Labour & Human Resources Department complaint form (`labour.punjab.gov.pk/complaint_form`) | Connection reset from both research routes. A cached third-party copy shows only name, email, mobile and attachment fields. It does not state the complaint types accepted. |
| Punjab Employees Social Security Institution (`pessi.punjab.gov.pk`) | Unreachable live. Only a cached third-party copy was available. |
| EOBI (`eobi.gov.pk`) | HTTPS certificate failed verification. The complaint and helpline pages found by search use plain HTTP. |
| Ombudsperson Punjab for workplace harassment (`ombudsperson.punjab.gov.pk`) online registration | Unreachable live. The existing verified WDD referral remains without a link. |
| Punjab Women Protection Authority (`pwpa.punjab.gov.pk`) | Unreachable live. No complaint channel was confirmed. The existing 1043 helpline record from WDD is unchanged. |
| Punjab Police 15 | Already present as an emergency referral. Emergency contacts are excluded from complaint portals. |

## Examples

The sample generator uses synthetic worker records and a deterministic Phase 3 ledger
calculation. They contain no real identities, authorities or legal citations. Regenerate the six PDFs and their
page images from the repository root.

```bash
PYTHONPATH=backend uv run python docs/report_samples/phase45/generate.py
for sample in docs/report_samples/phase45/*.pdf; do
  pdftoppm -r 82 -png "$sample" "${sample%.pdf}"
done
```
