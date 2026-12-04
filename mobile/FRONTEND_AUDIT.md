# Frontend audit — 1 December 2026

Scope: the nine requested English/Urdu app screens, branded loading state, and interactive phone showcase. Local workflows run without the Python backend or Google credentials. No repository push was made.

## Findings resolved

| Finding | Result |
| --- | --- |
| Login/Register only advanced into fictional data | Local profile creation, validation and explicit continuation; sample exploration remains available. |
| Reload lost all edits | Opt-in browser storage for a completed profile, wage records, cases and contract; unsupported storage gives an actionable notice and export remains usable. |
| Signing out deleted records | Sign-out returns to Welcome and preserves local records. Reset/Delete are separate confirmed actions. |
| Editing one empty-profile field validated unrelated fields | Individual edits validate their own field; onboarding confirmation validates the complete profile. |
| Fixed dates for new payments/cases/reminders | Current local date defaults; sample historical datasets remain explicitly separate. |
| Daily record could be added twice | Duplicate work dates are rejected; users edit the existing day. Historical agreed amounts remain unchanged by profile edits. |
| Assistant could partially read comma-formatted or over-precise amounts | Complete-token validation handles valid grouping and rejects malformed/over-precise input; negated receipt messages do not create a payment draft. |
| Urdu numerals failed numeric validation | Urdu/Arabic digits normalize deterministically before amount/hour validation; money remains integer paisa. |
| Assistant controls led to backend notices and permanent checking | Working local text replies, workflow shortcuts and reviewable payment drafts. No automatic financial mutation. Session duration is elapsed time. |
| Missing microphone support blocked the flow | Explicit browser dictation with permission/error/unsupported fallbacks to typing; Mute/Interrupt/End clean up audio/dictation. |
| Daily tab never appeared selected; monthly tab repeated rows | Selected-state semantics, attendance view and distinct monthly totals. |
| Case details/status could not be edited | Case rows open editable details; status updates feed the selected case timeline. |
| Closing dialogs could briefly stack with the next one | Conditional modal mounting removes the stale closing sheet. |
| Forms could exceed short viewports | Bounded dialogs and scrollable fields; 320×480 checks in both languages. |
| Long values could spill from compact cards | Compact profile/case/destination fields truncate; complete values remain editable. |
| Documents offered removal only | Local open/share and removal; image/PDF selection limited to 10 MB. Files remain session-only. |
| Loading reference missing | Font-independent vector artwork, green/orange wordmark, pale workers, waves, progress indicator, Urdu copy and reduced-motion support. Startup and finite replay are connected. |

## Screen and control audit

| Screen | Controls and connected result |
| --- | --- |
| Welcome | English/Urdu choice; Punjabi availability explanation; Login/Register, sample/continue/new profile; Skip; assistant entry. |
| Onboarding | Six individual field editors, bulk edit, numeric/required validation, confirmation, Back and assistant entry. |
| Home | Profile and notifications; wage recording; complaint draft; attendance; Rights/Contract/Documents/More; all six navigation actions; language and speech controls. |
| Assistant | Topic retained from entry page; text submit and local replies; payment review form; primary workflow shortcut; dictation fallback, Mute, Interrupt, Repeat, file picker, More and End/Back. |
| Diary | Daily/attendance/monthly tabs; month selection; record creation/editing and date validation; attendance/advance explanation; uploads; CSV download. June edits share Home totals. |
| Rights | Employment/minimum wage/hours/safety guidance; official-source links; contract creation/validation/download; assistant entry. Unverified statutory rates are never fabricated. |
| Cases | List/selection/details/status; draft creation; user-supplied official reference; evidence; follow-up date; notifications; report download; timeline from selected case. No official filing is simulated. |
| Maps | Category/search destination; explicit geolocation; denial fallback; external search/directions; spoken-navigation/phone verification guidance; language and assistant entry. The illustrated map is labeled. |
| Settings | Profile editing; language; system voices; greetings/quiet mode; readable/high-contrast view; tour replay; JSON export; confirmed deletion and sign-out; Back. |
| Showcase/loading | Screen/language synchronization; Back dismisses overlays before navigation; Home, focus, reduced motion, confirmed Reset, loading replay and error/reload controls. Preview bridge remains source/channel checked. |

The final browser suite passed 44 tests; all 36 PageAction values have handlers. Automated checks cover complete journeys and the listed control families. External links are intercepted, documents/identities are fictional, and API credentials are unnecessary. Rendering checks cover all nine pages in both languages at 320/390/430 px, including local font/image completion, page errors and horizontal overflow. New checks cover registration, reload, storage failure, corrupted snapshots, local Urdu assistant drafts/cancellation/confirmation, duplicate dates, case updates, attendance, short dialogs, long values and loading replay.

## Practical limits

This is a tested browser frontend preview, not a production identity system. Device storage is optional and is not encrypted sign-in. Native iOS/Android builds, physical-device accessibility, native storage/sharing and real device speech/permissions remain unverified. Browser dictation depends on the browser and may use its speech provider; typing/local workflows work without it. Google Maps links and official websites need normal browser internet access. Office details, legal rates, official filing and live Gemini remain outside this frontend audit.

See `VERIFICATION.md` for the final observed checks. Rebuild with `npm run build:showcase`; verify the single-file offline output with `npm run test:showcase-build`.
