# Turn-based voice

Phase 6 adds authenticated voice turns to the existing assistant. Audio and device transcripts use the same orchestrator as `/assistant/message`. The same approval and write paths apply to wages, diary records, rights guidance and complaint workflows. The legacy `POST /assistant/speech` endpoint still serves the greeting, tour and onboarding.

## Speech-to-text

The adapter uses Google Cloud Speech-to-Text v2 synchronous `recognize`, with ADC and the implicit recognizer `projects/{project}/locations/asia-southeast1/recognizers/_`. HaqMera selects `chirp_2` with one locale per request. The following capabilities were checked against Google's tables and probed with ADC in a historical test project on **2026-12-01**.

| HaqMera language | Recognizer locale | Behaviour |
| --- | --- | --- |
| Urdu `ur` | `ur-PK` | Pakistan Urdu, with punctuation and provider confidence where supplied. |
| English `en` | `en-IN` | South Asian English on the same regional model. The documented `en-PK` options are telephony models in other locations. |
| Punjabi `pa` | `ur-PK` | Experimental transcription of Punjabi speech using the Urdu recognizer. Responses expose `language: "pa"`, `provider_language: "ur-PK"` and `experimental: true`. |

Google lists `pa-Guru-IN` for Chirp and Chirp 2, including in `asia-southeast1`. Its table has no `pa-Arab-PK` or `pa-PK` entry. Chirp 3 lists `ur-PK` in the EU and US multi-regions. The Singapore Chirp 2 path provides both verified locales on one regional endpoint. Accuracy comparisons with other models, human recordings, noisy audio and live code-switching remain unmeasured. Roman and mixed-script device transcripts can use the existing text router and number parser. [Speech-to-Text v2 languages](https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages) · [Chirp 2](https://docs.cloud.google.com/speech-to-text/docs/models/chirp-2) · [Chirp 3](https://docs.cloud.google.com/speech-to-text/docs/models/chirp-3)

Use mono 16-bit PCM WAV (8–48 kHz), MP3, WebM/Opus or Ogg/Opus. The server checks both media type and container and measures duration before dispatch. The default limit is 1 MiB and 30 seconds per clip. Google documents up to 10 MB or one minute for synchronous audio and supports all four encodings with automatic decoding. [Recognizer format reference](https://docs.cloud.google.com/speech-to-text/docs/reference/rest/v2/projects.locations.recognizers) · [Google audio limits](https://docs.cloud.google.com/speech-to-text/docs/quotas)

The response includes `text`, requested `language`, nullable `confidence`, measured `duration_ms`, `status` (`ok`, `no_speech`, `error`), nullable `error`, `provider`, `model`, `provider_language`, `experimental` and `usage`. When the provider supplies confidence for every recognized segment, the API reports the lowest segment score. Silence or an empty recognition offers a retry or text entry. The client owns mic permission, recording time, cancellation and silence timers.

### Wage vocabulary adaptation

Google lists model adaptation for Chirp 2 `ur-PK` and `en-IN` in `asia-southeast1`. Requests use inline phrase sets, with no named resources. HaqMera applies a boost value of 5 to locale-specific public terms such as پندرہ سو, ساڑھے بارہ سو, `barah sau`, دیہاڑی, ٹھیکیدار, تنخواہ, اوور ٹائم, سوموار, چھنچھر and ایتوار. The lists contain public job and occupation vocabulary only. Punjabi uses a Shahmukhi phrase set with the Urdu recognizer. The request succeeded in both locales with inline boosting. The probe did not isolate whether Google used the numeric boost independently of the words. V2 supports custom classes in its adaptation schema. This release uses literal phrases because support and quality for classes in these locales were not measured. Chirp 3 uses prompt-based adaptation and ignores numeric boosts. [Language and model table](https://docs.cloud.google.com/speech-to-text/docs/speech-to-text-supported-languages) · [Chirp 2](https://docs.cloud.google.com/speech-to-text/docs/models/chirp-2#improve_accuracy_with_model_adaptation) · [Adaptation and custom classes](https://docs.cloud.google.com/speech-to-text/docs/adaptation-model) · [Chirp 3](https://docs.cloud.google.com/speech-to-text/docs/models/chirp-3)

The structured wage action and Live tool normalize spoken Pakistani amounts with Decimal. Examples include پندرہ سو (1,500), ساڑھے بارہ سو and ساڈھے باراں سو (1,250), and `barah sau` (1,200). Qualified or competing amounts such as “about 1,200” or “1,200 or 1,500” in the amount field get a clarification request. Free-form turns also pass common dialect spellings to Core's existing amount parser. Workers review the exact proposed payment and date. The backend writes only on approval.

### Phase 7 adaptation samples on 2026-12-01 UTC

The before/after probe used the same synthetic Chirp 3 HD Achernar audio within each row, converted to 16 kHz PCM. Each adapted request used six representative wage terms at boost 5. These are observations for three clips. ASR often standardizes number words to digits, so the amounts below use the recognized meaning.

| Spoken language and reference terms | Without adaptation | With adaptation | Provider latency before / after | Billed per arm |
| --- | --- | --- | ---: | ---: |
| Urdu, ٹھیکیدار، پندرہ سو، دیہاڑی | 1,500 and both target terms | Same text | 7,662 / 2,883 ms | 4 s |
| Punjabi, چھنچھر، ٹھیکیدار، ساڈھے باراں سو، دیہاڑی | چھن چھن, ٹھیکیدار, ساڑھے بارہ سو, دیہائی | چنچر, ٹھیکیدار, ساڈھے باراں سو, دیہاڑی | 6,464 / 3,159 ms | 5 s |
| English with Roman Urdu, contractor, barah sau, overtime | Contractor, Rs 1,200 and overtime | Same text | 3,779 / 2,764 ms | 4 s |

The three amounts were correct with and without adaptation. The Punjabi clip gained the intended wage term and number wording. The weekday was misspelled in both arms. These timings include service variance and provide no estimate of adaptation latency overhead on their own. Six recognition calls cost about USD 0.00693 at list prices. A second three-clip run with the complete production phrase sets recognized the intended amounts in all three languages and spelled چھنچھر correctly in the Punjabi clip. It used MP3 input with measured TTS / STT latencies of 1,829 / 3,409 ms (Urdu), 1,468 / 3,522 ms (Punjabi) and 1,635 / 2,729 ms (English), with 5 / 5 / 4 billed STT seconds. Estimated list-price cost was USD 0.00841 for these six synthesis and recognition calls. Human and noisy speech quality remain unmeasured. [Speech-to-Text pricing](https://cloud.google.com/speech-to-text/pricing) · [Text-to-Speech pricing](https://cloud.google.com/text-to-speech/pricing)

```bash
VOICE_P7_TEST_PROJECT=YOUR_PROJECT_ID uv run pytest -m live -s backend/tests_p7/voice
```

## Text-to-speech

The HaqMera persona uses Google’s `Achernar` (female, default) and `Achird` (male) in both Chirp 3 HD and Gemini 3.8 Live. Turn-based synthesis keeps its MP3 interface and uses `ur-IN`, `en-IN` and `pa-IN`; Google also lists `en-US` voices and lists no Chirp 3 HD `ur-PK` voice. Both names produced audio for Urdu, Shahmukhi Punjabi text and English on **2026-12-01**. For Punjabi, `pa-IN` is an India locale and HaqMera requires `allow_experimental: true`. Shared names establish consistent provider voice selection. Timbre and pronunciation equivalence across both services remains subject to listener testing. [Voice inventory](https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types) · [Chirp 3 HD control reference](https://docs.cloud.google.com/text-to-speech/docs/chirp3-hd) · [Live prebuilt voices](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/configure-language-voice)

Synthesis uses short phrases, punctuation for natural pauses and the existing speaking-rate setting. Google’s dedicated Chirp 3 guide documents synchronous SSML and pace control. An older note in the voice inventory conflicts with that guide. Our live MP3 and LINEAR16 calls accepted `speakingRate`; they did not exercise SSML. `speakable.first` is at most 160 characters and `speakable.more` holds additional chunks of at most 240 characters. Speak the first chunk, then fetch more on request. For a pending financial approval, present the entire `confirmation_readback` to the worker before enabling approval. Speaking rate is saved from `0.75` to `1.25` and defaults to `0.95`. Synthesis failed or quiet mode active yields `status: "text_only"`. Stop, mute and replay of buffered audio are client controls. The server's repeat cache is scoped to the user, session, text, voice and rate and expires after 120 seconds.

### Google TTS alternatives and consented custom voice

Provider documentation retrieved **2026-12-01 UTC**. Chirp 3 HD is the default because both prebuilt names worked in both transports, MP3 and pace preferences work with the existing API, and Punjabi can remain explicitly experimental. The other candidates have these trade-offs.

| Provider | Locale, style and published charges |
| --- | --- |
| Chirp 3 Instant Custom Voice | The separate consent-script list includes `en-IN` and `en-US` and omits Urdu and Punjabi. Google has closed new access requests and directs new customers to Gemini 3.8 TTS. Existing projects follow Google's two single-channel recordings, a reference and the approved locale's consent statement, each up to 10 seconds. Published cost is USD 60 per million characters. [Requirements and locale list](https://docs.cloud.google.com/text-to-speech/docs/chirp3-instant-custom-voice) · [Pricing](https://cloud.google.com/text-to-speech/pricing) |
| Cloud Gemini-TTS | Google lists `en-IN` and `en-US` as GA, `ur-PK` and `pa-IN` as preview, and supports style prompts on `gemini-2.5-flash-tts`, `gemini-2.5-pro-tts` and `gemini-3.1-flash-tts-preview`. Flash costs USD 0.50 per million text tokens and 10 per million audio tokens. Pro and 3.1 preview cost USD 1 and 20 respectively. The older 2.5 replication EAP uses a separate Google allowlist. [Cloud Gemini-TTS](https://docs.cloud.google.com/text-to-speech/docs/gemini-tts) · [Replication allowlist](https://docs.cloud.google.com/text-to-speech/docs/gemini-tts-voice-replication) · [Pricing](https://cloud.google.com/text-to-speech/pricing) |
| Vertex Gemini 3.8 TTS | `gemini-3.8-flash-tts` and `gemini-3.8-flash-lite-tts` use `speech_metadata.style` and synthesize WAV. The language table lists Punjabi, with no Shahmukhi-specific guarantee. The December list prices per million text/audio tokens are USD 0.50/9 and USD 0.50/6 respectively, changing on 2027-01-01 to USD 1/18 and USD 1/12. Two global Flash-Lite prebuilt calls with warm, slow delivery generated WAV from the Urdu and Shahmukhi samples in 4,040 and 1,822 ms (28/124 and 34/130 text/audio tokens, USD 0.00076 and 0.00080). This verifies synthesis access and output format. Dialect fidelity needs listener testing. [Vertex TTS model and format](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/text-to-speech/overview) · [Model pricing](https://cloud.google.com/model-garden/pricing) |

The `VOICE_CUSTOM_VOICE_` settings are a server-only staging hook. The runtime currently selects the prebuilt pair even when staging values are present. No speaker has supplied consent, and no custom voice was created or probed.

1. Obtain permission from an adult speaker for both services and ask the speaker to record Google's exact statement for a language they understand. For the current Vertex Voices API, record 60 seconds of clean reference speech and a separate verbatim consent take from that speaker. Export both as 24 kHz mono, 16-bit little-endian PCM WAV. Use Google's English or Urdu statement when appropriate. The Punjabi consent text provided by Google uses Gurmukhi. [Vertex replication and consent statements](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/text-to-speech/voice-replication)
2. After approval to provision, use the global Vertex Voices `v1beta1` create API with `VOICE_TYPE_REPLICATED`, the reference, and the consent recording. Use `store: false` for a seven-day verification key or authorize a stored voice explicitly. A stored voice expires one year after last use. Stage the returned identifier as the secret `VOICE_CUSTOM_VOICE_GEMINI_VOICE`. Existing Chirp 3 Instant Custom Voice projects can stage a legacy key using `VOICE_CUSTOM_VOICE_CHIRP_KEY`, whose documented language set does not cover this rollout. [Vertex replication](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/text-to-speech/voice-replication) · [Chirp 3 Instant Custom Voice](https://docs.cloud.google.com/text-to-speech/docs/chirp3-instant-custom-voice)
3. For Live, prepare a separate 10–20 second clean sample from that speaker and keep the consent recording private. Stage their server-mounted paths as `VOICE_CUSTOM_VOICE_LIVE_SAMPLE_PATH` and `VOICE_CUSTOM_VOICE_LIVE_CONSENT_PATH` and the verified-attestation flag as `VOICE_CUSTOM_VOICE_CONSENT_VERIFIED`. Live uses a per-session replicated voice sample. Its documented setup differs from the Vertex Voices identifier. Before activation, verify the project’s Live access and request format, support WAV playback for the reconfigured turn-based rollout, and review recordings across all three languages. [Live custom voice setup](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/live-api/configure-language-voice#use_a_custom_voice)

## Voice API

Paths below are relative to `/api/v1`. Pass the existing bearer credential. Responses use `ApiResponse`; endpoint data is under `data` and errors under `error`. Speech provider errors also appear in the endpoint data when the client can continue in text. Session and response IDs are 32-character hex strings. Utterance IDs are client-generated opaque strings of 1–100 ASCII letters, digits, underscores or hyphens.

| Method and path | Request and result |
| --- | --- |
| `POST /voice/session` | JSON with optional `session_id` and `language` (`ur`, `en`, `pa`). Omit the ID to create. Resume returns expiry, limits, usage, current reply, and any active owned proposal with `confirmation_readback` and `review_flags`. An explicit language switches the session's recognition hint. The saved language from preferences or a confirmed language action remains the assistant's reply preference. |
| `POST /voice/transcribe` | Multipart `session_id`, `audio` file, optional `utterance_id` and `language_hint`. Include a stable utterance ID for upload retries. |
| `POST /voice/message` | JSON `session_id`, `utterance_id` and `transcript`, with optional `language_hint` and `confidence`. Explicit controls send `action` and optional `action_payload`. Alternatively send multipart `session_id`, `utterance_id`, `audio` and optional `language_hint`. Returns `response_id`, `text`, `speakable`, transcription when applicable, the assistant envelope, and the pending confirmation and readback. |
| `POST /voice/synthesize` | JSON `session_id` and either `text` (up to 240 characters) or `response_id` with zero-based `chunk_index` (default `0`). Optional `allow_experimental` enables Punjabi. Synthesizing by response ID honors reply interruption. A successful result carries `audio.audio_base64` and `audio.mime_type`. |
| `POST /voice/interrupt` | JSON `session_id` and optional `response_id`. Marks that current reply interrupted. Stop local playback immediately. Including the reply ID protects a newer reply from a late stop. |
| `POST /voice/end` | JSON `session_id`. Ends the voice session and drops local reply/audio caches. Repeat ends are safe. |
| `GET /voice/preferences` | Returns existing `preferences`, `spoken_greeting_opt_in`, `autoplay` and `speaking_rate` plus `active_voice` and `voices` by app language. The voice descriptor includes `name`, `persona`, `language`, `tts_locale`, `tts_voice` and `experimental`. |
| `PATCH /voice/preferences` | Flat patch using existing keys such as `quiet_mode`, `assistant_voice`, `listening_timeout_seconds`, `voice_first`, `language` and `greeting_frequency`, plus the three voice-specific keys above. The response returns updated voice descriptors. Spoken greeting and autoplay default off. |
| `GET /voice/greeting` | Optional `event`, `client_platform` and `session_id`. Use `manual_replay` for an explicit replay. Returns the existing deterministic briefing, provenance, listening policy, `speakable`, `autoplay`, and a playback ID when registered. Follow `speak`, `requires_user_gesture` and `listen` and respect browser permission and autoplay rules. |
| `POST /voice/confirm-action` | JSON `session_id`, exact pending `confirmation_id`, approval `transcript`, `utterance_id`, and optional `confidence`. Exact yes/no phrases resolve via `/agent/confirm`. Low-confidence matches below 0.8 and qualified answers return `ask_again`. The UI may offer explicit approval controls. |

The additive `financial_readback` field contains proposed `amount_pkr`, work date and payment date where applicable. Read wages back with the amount and date from the actual proposal and the corresponding job where available. `review_flags` identifies amounts such as “pandrah sau”, “dedh hazar” and “1.5k”, relative dates such as “kal” and “parson”, and missing or low confidence. An amount or date requiring review always goes through an explicit approval. For a legacy wage proposal that cannot bind a named employer, `select_employer` asks the worker to start a new structured job-specific proposal. Preserve that status when showing approval buttons. Voice rechecks the primary job before delegating a legacy wage approval, while the legacy write resolves that job in its own transaction. A concurrent employment change between those steps can affect the assignment. The structured diary proposal carries the chosen employment ID. Complaint drafting and submission retain their own approval requirements.

Reuse the same utterance ID and request body after a transient error. Changed input with the same ID returns `IDEMPOTENCY_CONFLICT`. After a lost reply, resume the session to recover its active proposal. If the worker resolved the proposal meanwhile, a message replay returns `review_closed`. A `409` can also mean another turn has the session lease or a short-lived reply cache was lost on a replica change. An expired or ended session returns `404` for new work. A request with an invalid audio MIME type returns `415` and an oversized recording returns `413`.

Raw recordings are forwarded in memory to Google and are never persisted by HaqMera. Session metadata lives in owned Firestore session documents. The existing conversation-history consent controls assistant transcript retention. Cloud calls and logs use only bounded payloads and sanitized execution metadata. Audio and transient reply caches are process-local; replay by response ID can require recovery after cache eviction, process restart or replica change. The voice session's expiry is an access deadline; it does not delete the existing session document. Voice environment values are read through a separate `VOICE_` settings class.

| Variable | Default |
| --- | --- |
| `VOICE_SESSION_TTL_SECONDS` | 900, fixed from session creation |
| `VOICE_MAX_AUDIO_BYTES` | 1,048,576 |
| `VOICE_MAX_AUDIO_SECONDS` | 30 |
| `VOICE_STT_WAGE_ADAPTATION` | true. Set false for a controlled comparison. |
| `VOICE_MAX_OPERATIONS` | 48 distinct operation keys per session |
| `VOICE_SESSION_COST_LIMIT_USD` | 0.12 |
| `VOICE_CLOUD_TIMEOUT_SECONDS` | 10 |
| `VOICE_SPEECH_RATE_PER_MINUTE` | 12 per authenticated worker by default; production deploys set 24 (a spoken turn uses one message plus one to three synthesis calls); shared Firestore limit in production |

The historical live probes used workstation ADC. The Cloud Run identity needs `speech.recognizers.recognize` and project quota permission for the new recognizer path. Verify those grants using the runtime identity before rolling it out. [Google IAM reference](https://docs.cloud.google.com/iam/docs/roles-permissions/speech)

App integration mounts `haqmera.api.voice.router` at `/api/v1` and applies `MAX_MULTIPART_BYTES` at the request boundary for multipart `/voice/transcribe` and `/voice/message`.

## Cost

Estimates use Google list prices retrieved **2026-12-01**. Speech-to-Text v2 Standard starts at USD 0.016 per minute, metered in one-second increments. Chirp 3 HD costs USD 30 per million characters above the documented free tier. Estimates exclude discounts, free usage and infrastructure. [Speech-to-Text pricing](https://cloud.google.com/speech-to-text/pricing) · [Text-to-Speech pricing](https://cloud.google.com/text-to-speech/pricing)

Before dispatch, the API reserves against both request and session limits. Session usage includes measured STT and TTS audio, provider-billed STT seconds, TTS characters, cache hits, provider latency/model, failures, estimated speech and Gemini cost, model/tool calls and token totals. Unknown charges retain their reservation. Cached audio has zero synthesis cost. Deterministic greetings, case reads, exact approval parsing and explicit actions consume zero Gemini model calls.

### Live measurements on 2026-12-01

Three synthetic MP3 round-trips used `Achernar` at rate `0.95` and Singapore `chirp_2`. Latencies are workstation wall-clock measurements. Literal word accuracy is 1 minus word error rate, using case-folded word tokens and preserving grouped numeric tokens. The recognizer converted number words to digits in all three clips, and all three transcripts parsed to PKR 1,500. The sample measures a single synthetic utterance per locale.

| Locale | Reference | Exact recognized text | Literal accuracy | Audio | TTS / STT / total latency | TTS / STT list-price estimate |
| --- | --- | --- | --- | ---: | ---: | ---: |
| Urdu | آج مجھے پندرہ سو روپے ملے۔ | اج مجھے 1500 روپے ملے۔ | 50% (3 edits / 6 words) | 2.640 s | 1,618 / 2,157 / 3,775 ms | USD 0.00078 / 0.00080 |
| English | I received fifteen hundred rupees today. | I received Rs 1,500 today. | 50% (3 edits / 6 words) | 2.568 s | 1,529 / 2,077 / 3,607 ms | USD 0.00120 / 0.00080 |
| Punjabi fallback | اج مینوں پندراں سو روپے ملے۔ | اج مینو 1500 روپے ملے۔ | 50% (3 edits / 6 words) | 2.808 s | 1,246 / 2,461 / 3,707 ms | USD 0.00090 / 0.00080 |

The Punjabi reference was synthesized from Gurmukhi `ਅੱਜ ਮੈਨੂੰ ਪੰਦਰਾਂ ਸੌ ਰੁਪਏ ਮਿਲੇ।`. A separate live synthesis of the Shahmukhi reference using `pa-IN-Chirp3-HD-Achird` at `0.8` took 486 ms and cost an estimated USD 0.00084. Transcoding that clip into WAV, Ogg/Opus and WebM/Opus gave the same exact Punjabi transcript and literal score in each format. Recognition took 3,744, 2,366 and 2,208 ms respectively, with 3 billed seconds and USD 0.00080 estimated per request. The 4 synthesis and 6 recognition calls together totaled **USD 0.00852** at list prices and used zero Gemini calls.

```bash
PYTHONPATH=backend uv run python -m evaluations.phase6.run --mode mock
VOICE_LIVE_PROJECT=YOUR_PROJECT_ID uv run pytest -m live -s backend/tests_p6/voice/test_live.py
PYTHONPATH=backend uv run python -m evaluations.phase6.run --mode live --project YOUR_PROJECT_ID
```

Each live command runs three syntheses and three recognitions. The mock runner checks the 45 synthetic scenarios with scripted speech and routing where applicable.
