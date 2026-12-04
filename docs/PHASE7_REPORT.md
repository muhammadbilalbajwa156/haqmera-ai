# Phase 7 historical verification report

## 1. Voice

A production test matrix ran three times across Urdu, Shahmukhi Punjabi and English. The path was text-to-speech → speech-to-text → `/voice/message`, then confirmation, the reply audio and Gemini Live. It found and fixed:

| Problem found in production | Fix |
| --- | --- |
| "How much did I get this month?" answered "no payments" right after a voice wage was saved. Voice saves to HaqDiary, and history read only the older wage list. | History now totals both stores, without double-counting linked entries. |
| Rights answers read the English statute quote and citation metadata aloud in an Urdu or Punjabi voice. | Voice speaks the verified plain-language summary and guidance. The screen still shows the full quote and source. Mixed replies speak every part except the quotes. |
| Dates were spoken as "02-12-2026". | Dates are spoken as "2 دسمبر 2026" or "2 December 2026". |
| "السلام علیکم" got a bare menu. | The reply now opens with "وعلیکم السلام!". |
| A very short or unclear clip returned an empty reply. | The reply is a spoken retry prompt: "please say it again or type it". This is new copy and needs native review. |
| 12 voice requests per minute could block a fast conversation. A turn uses 1 message plus 1–3 audio chunks. | Production limit raised to 24 per minute. |
| Live answered "needs review" without numbers when two receipts looked duplicated. | Live now gives the recorded total and asks the worker to check the diary. |

Results of the final pass before billing closed:
- Smoke test: 20/20.
- Voice matrix: every Urdu and Punjabi check passed. That covers speech recognition, wage readback, confirmation, the saved record, rights, summary, greeting and Live.
- English: the wage and summary flows passed. The English rights question and English Live failed only because billing had just closed. The follow-up results appear below.

Live answered by voice in all three languages. Urdu said "اس مہینے آپ کو 1500 روپے ملے۔". Punjabi said "تن ہزار روپے ملے۔ کی ایہہ رقم تواڈے حساب نال ٹھیک اے؟".

## 2. Help nearby

- Answers come from an offline, sourced registry with 7 verified Punjab offices in 3 districts: Lahore, Rahim Yar Khan and Multan. The offices cover labour, harassment, mines and workers' welfare. Vehari and Khushab are unverified and excluded.
- Each office shows its official government source link. A lookup makes zero model calls.
- Endpoints and tools:
  - `GET /api/v1/places/help-nearby`
  - the assistant intent "qareeb labour office batao"
  - the Live tool `find_help_nearby`
- Driving distance uses Google Routes with one rounded (0.01°) location shared once. It is **off by default** (`PLACES_ROUTES_ENABLED`). Turning it on needs a Maps privacy notice in the app and an exclusion of this endpoint from request logs.

## 3. Legal library

- Vertex AI Search indexes four official Punjab sources:
  - Payment of Wages Act
  - Minimum Wages Act 2019
  - 2025 minimum-wage Gazette
  - Labour Code 2026, labelled "commencement not verified; not applied"
- Quotes are exact and hash-verified. A search makes zero model calls and costs about $0.004 at list price.
- 7 of 8 real test questions found the right section.
- It is consulted only when the normal rights answer has no verified provision. Voice speaks only the localized summary.
- To turn it on, configure your resources, set `LEGAL_LIBRARY_ENABLED=true` and grant the engine-scoped viewer role. The role is documented in the [legal library guide](LEGAL_LIBRARY.md).

## 4. Phone channel and push (P7D) — not integrated

Research findings:
- Google's phone gateway gives only US numbers.
- Dialogflow CX has no Urdu or Punjabi speech support.
- A local Pakistani line needs a carrier SIP quote.

The phone channel did not ship with this release. FCM support is described separately in [Push](PUSH.md).

## Tests

Historical Firestore emulator runs reported 1,966 and 1,761 passing tests across two revisions.

## Update, morning of 2 December

The follow-up deployment added help nearby and the legal library, with cloud legal search disabled. The API smoke test reported 20/20 checks. The voice matrix in Urdu, Punjabi and English reported 35/35, including English rights and Live. Help nearby returned the sourced Lahore office in all three languages.
