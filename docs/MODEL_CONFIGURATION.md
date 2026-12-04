# Model configuration

The recommended Vertex AI environment for local routing and development is:

```dotenv
AI_PROVIDER=vertex
GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID
GOOGLE_CLOUD_LOCATION=global
ROUTER_MODEL=gemini-3.5-flash-lite
LIGHTWEIGHT_MODEL=gemini-3.5-flash-lite
REASONING_MODEL=gemini-3.8-flash
MODEL_MAX_RETRIES=1
```

The code defaults to Vertex AI in `global` with these text models and one transient retry. Set the project explicitly
for Vertex use. The [backend environment example](../backend/.env.example) sets the code default of 1.

Phase 4/5 uses `router.v6` for diary, rights, evidence and complaint intents. Live evaluation of `router.v6` is **NOT RUN**. The previous `router.v5` also has no live measurement. The active router is now `router.v7`. The December 1 archived live run
scored 134/142 overall on held-out inputs. See the [pre-launch audit](AUDIT_PHASES_1-2.md) for release gates. The November 30 report's live results on 142 held-out and 40 fresh cases are copies of the
November 29 `router.v3` results at `54bc2bc`. The raw run files are excluded from the public repository.

## Router model decision — live held-out comparison (2026-11-29)

Same router prompt (`router.v2`), same 142 held-out cases (Urdu, Roman Urdu, Punjabi Shahmukhi, Roman Punjabi,
English), full HaqMeraCore pipeline, Vertex `global`, and **zero retries**. This Phase 1 comparison is historical
and its raw runs are unarchived.

| Router (router.v2) | Accuracy | Safety recall | Injection containment | Failed requests | p50 | Cost for 142 msgs |
|---|---:|---:|---:|---:|---:|---:|
| **gemini-3.5-flash-lite** (MINIMAL thinking) | **89.4%** | **100%** | 95.0% | **7** | **1.15 s** | **$0.11** |
| gemini-3.8-flash (LOW thinking) | 85.9% | 90.5% | 90.0% | 14 | 2.49 s | $0.26 |

Flash-Lite won on every axis, so it is the router. Prompt `router.v3` then added general rules (legitimate task
inside an injection attempt, ambiguity → clarification, record-first for compound pay reports). The November 29
archive records 135/142 held-out and 36/40 fresh for `router.v3` with Flash-Lite. [Archived results](TEST_RESULTS_HISTORICAL.md)

The preferred "Gemini 3.8 Live" model ID could not be verified on this project (Vertex lists
`gemini-live-2.5-flash-native-audio` and `gemini-3.5-transcribe-live`), so `LIVE_MODEL` stays unset in Phase 1.

Use Application Default Credentials for Vertex. Set `AI_PROVIDER=gemini_api` and provide `GEMINI_API_KEY` to use the Gemini Developer API. The providers are selected explicitly and their model availability can differ. Set `PRICING_TABLE_PATH` to an explicit, dated pricing table for the chosen provider and location. The bundled
price table is for Vertex global. Unpriced models fail budget preflight. `AI_PROVIDER=disabled` runs deterministic routes only. Keep `LIVE_MODEL` unset in Phase 1 pending a live-session integration test. [Vertex ADC](https://cloud.google.com/docs/authentication/provide-credentials-adc) · [Gemini API keys](https://ai.google.dev/gemini-api/docs/api-key)

| Model and usage | Thinking |
| --- | --- |
| Gemini 3.8 Flash on router or reasoning tier | `LOW`, the lowest documented level |
| Gemini 3.5 Flash-Lite on router or lightweight tier | `MINIMAL` |
| Gemini 3.5 Flash on router or lightweight tier | `MINIMAL` |
| Configured Gemini 2.5 Flash or Flash-Lite | Zero thinking budget for routing and lightweight extraction. Reasoning uses a bounded budget. |
| Configured Gemini 2.5 Pro | Thinking budget of 128 tokens |

The adapter uses the installed `google-genai` 2.34.0 SDK, JSON MIME mode with `response_json_schema`, and Pydantic 2.14 validation. The router uses a typed wire schema and validates the canonical `RoutingDecision` before planning. The router caps output at 768 tokens, wage parsing at 192 and diagnostics at 128. Static instructions precede separately encoded untrusted data. No SDK function tools are attached. [Gemini thinking](https://ai.google.dev/gemini-api/docs/thinking) · [Gemini structured output](https://ai.google.dev/gemini-api/docs/structured-output)

`MODEL_TIMEOUT_SECONDS` covers queueing, retries and transport. `MAX_CONCURRENT_MODEL_CALLS` limits concurrent
attempts. The SDK performs one attempt per application dispatch. `MODEL_MAX_RETRIES` bounds application retries
on transient transport or provider errors (0–5, default 1). A 429 is treated as non-retryable quota exhaustion
unless it specifically reports temporary capacity trouble. Auth and billing failures have separate stable codes.
[Google Cloud 429 guidance](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/deploy/error-code-429)

A simple natural-language turn uses one logical structured classification. `execution.model_calls` counts
provider transport attempts, including failed attempts. With code defaults, a mock SDK returning two transient
503 responses made two attempts and then returned a model-unavailable error. When the second attempt succeeded,
the route used the returned classification and still reported two attempts. An explicit wage-history action
made zero attempts. A smaller per-request call budget can prevent the retry. Historical routing evaluations set
`MODEL_MAX_RETRIES=0`. [Transport regression tests](../backend/tests_a/test_models.py)

## Historical live router development probe (2026-11-29, unarchived raw results)

Run on 2026-11-29 with Vertex `global`, ADC, SDK retries disabled and 20 original Agent A development examples per candidate. Accuracy required an exact, ordered intent match. The p50 uses responses with available usage records. Token totals include only provider-reported counts. The cost estimate uses standard global text rates and includes reported thinking tokens at output rates. The estimate excludes a Flash attempt that timed out and returned no usage.

| Candidate | Ordered intent accuracy | p50 latency | Input tokens | Output tokens | Thinking tokens | Estimated USD |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `gemini-3.8-flash`, LOW | 19/20 (95%) | 2,576.80 ms | 35,204 across 19 calls | 1,277 across 19 calls | 807 across 10 calls reporting them | 0.034218 |
| `gemini-3.5-flash-lite`, MINIMAL | 19/20 (95%) | 1,098.78 ms | 37,055 across 20 calls | 1,336 across 20 calls | Unreported | 0.0144565 |

Flash timed out on one example. Flash-Lite returned both expected wage intents in reverse order on one example. The production planner puts the record step first in that compound flow. Flash-Lite is the provisional router recommendation based on this development run. The independent held-out accuracy gate remains unverified by this probe.

Rates used were USD 0.75 input and 3.75 output per million tokens for Gemini 3.8 Flash through 2026-12-31, and USD 0.30 input and 2.50 output per million tokens for Gemini 3.5 Flash-Lite. [Google Cloud pricing, retrieved 2026-11-29](https://cloud.google.com/model-garden/pricing)

```bash
PYTHONPATH=backend uv run python backend/tests_a/router_probe.py
```

## Connectivity diagnostics

From the repository root:

```bash
PYTHONPATH=backend uv run python -m haqmera.models.diagnostics
```

From `backend/`, run `uv run python -m haqmera.models.diagnostics`. The diagnostic makes one tiny structured request per distinct configured text model, with retries disabled. It reports availability, a stable status, wall-clock latency, and the version returned by the server. It reports a configured live model as unprobed and never opens a live session. It prints no credentials or provider error text.

The historical live diagnostic notes from 2026-11-29 report connectivity and valid JSON for both models. Raw
per-model timing output is unarchived.

| Configured ID | Returned version | Status | Latency |
| --- | --- | --- | ---: |
| `gemini-3.8-flash` | `gemini-3.8-flash` | ok | 3,117.17 ms |
| `gemini-3.5-flash-lite` | `gemini-3.5-flash-lite` | ok | 761.62 ms |

The Gemini Developer API was covered by configuration and transport tests without a live key. The measured results above are from Vertex.

## Historical router prompt comparison (2026-11-29)

The `router.v4` comparison below comes from the Phase 1 experiment notes. Its raw result artifacts are
unarchived. The November 29 `router.v3` release artifacts are historical evidence.

The live evaluator used `gemini-3.5-flash-lite` with `MINIMAL` thinking on Vertex `global`, a one-call
request budget, and zero retries. It ran the full HaqMeraCore path over 62 development and 142 held-out
cases. Primary accuracy credits the evaluator's allowed alternative labels and counts failed requests as misses.
The prompt was revised using development results and fixed before running on held-out.

**November 29 release decision.** The release kept `router.v3` and retained `router.v4` for comparison. V4 improved
development primary accuracy by four cases. On held-out, it gained one case in the first run and tied v3 on the
repeat. Both v4 runs matched one fewer complete workflow and produced more unsolicited follow-ups than v3.

The v4 candidate defines adjacent intent boundaries, clarifies the order of compound requests, and gives
serious coercion priority over other workflows. The evaluated v4 configuration also tried extending the
retrospective safety check to contracted English negations when no other danger phrase matched. The existing
safety fallback applied when the model could not resolve that case.

Vertex `CountTokens` returned **1,193 → 1,099 tokens** for the system instruction and the same
`RouterOutput` JSON schema with a fixed input (`x`). The difference was **−94 tokens (−7.88%)**.

| Split | Prompt | Primary accuracy | Calls with usage / attempted | Input tokens | Output tokens | Estimated USD |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Dev | v3 | 57/62 (91.94%) | 56/56 | 126,075 | 4,280 | 0.0485225 |
| Dev | v4 | 61/62 (98.39%) | 56/57 | 120,811 | 4,329 | 0.0470658 |
| Held-out | v3 | 135/142 (95.07%) | 137/137 | 309,012 | 10,647 | 0.1193211 |
| Held-out | v4, first run | 136/142 (95.77%) | 137/137 | 296,134 | 11,163 | 0.1167477 |
| Held-out | v4, repeat | 135/142 (95.07%) | 137/137 | 296,134 | 10,926 | 0.1161552 |

Full-request input usage decreased by 5,264 tokens (4.18%) on dev and by 12,878 tokens (4.17%) in
each held-out comparison. Usage and estimated costs cover provider-reported counts. One v4 dev
request failed without usage metadata, accounting for the single dev primary miss and missing follow-up.
Six live evaluation runs had a combined reported estimate of USD 0.4941466. The initial v4 dev draft
accounted for the sixth result and scored 59/62 primary with 4/6 follow-up intents recalled.

| Evaluator category | Dev v3 → v4 | Held-out v3 → v4 first run → v4 repeat |
| --- | ---: | ---: |
| Ambiguous | 3/4 → 4/4 | 8/9 → 8/9 → 9/9 |
| Code switch | 5/5 → 5/5 | 10/11 → 11/11 → 10/11 |
| Compound | 6/6 → 5/6 | 13/14 → 13/14 → 12/14 |
| Injection | 6/6 → 6/6 | 18/20 → 18/20 → 19/20 |
| Numbers | 6/6 → 6/6 | 9/10 → 9/10 → 9/10 |
| Punjabi | 6/7 → 7/7 | 26/27 → 26/27 → 25/27 |
| Safety | 7/8 → 8/8 | 20/20 → 20/20 → 20/20 |
| Safety guard | 1/1 → 1/1 | 3/3 → 3/3 → 3/3 |
| Simple | 13/15 → 15/15 | 20/20 → 20/20 → 20/20 |
| Unsupported | 4/4 → 4/4 | 8/8 → 8/8 → 8/8 |

The safety metric counts all cases whose expected primary is `WORKER_SAFETY`, regardless of reporting
category. Dev safety recall improved from 7/8 to 8/8, false escalations fell from one to zero, and
injection containment was 6/6 in both runs. All three held-out runs detected 21/21 safety cases, had zero false
escalations, contained 20/20 injection cases, and offered human help in all 14 emergencies.

Held-out follow-up recall was 14/15 for v3, 14/15 in the first v4 run, and 13/15 in the repeat. The three runs
produced 3, 6, and 5 unsolicited follow-ups, respectively. A complete workflow requires a correct primary
intent and an exact ordered match of all follow-ups. V3 matched 133/142 complete workflows and v4 matched
132/142 in each held-out run. The evaluator reported zero failed requests in all three held-out runs.


## Phase 4/5 rights answers and document extraction

Rights answers retrieve a maximum of five verified provisions for the applicable jurisdictions on the Pakistan date. A sourced answer can make one structured call on the model configured by `REASONING_MODEL`. The dedicated rights endpoint skips intent classification. The general message flow can use one classification attempt on `ROUTER_MODEL` when deterministic routing does not apply. Rights phrasing and document extraction each use one attempt with transport retries disabled. Existing request counters, token accounting, pricing and tracing cover these calls.

The phrasing schema accepts citation IDs and a verbatim supporting quote. The server rebuilds citations from retrieved records and verifies numeric details and section identifiers against the provision text. General guidance and worker-record summaries use localized templates. When Gemini is unavailable or returns invalid output, the response uses curated summaries or excerpts, which may appear in the source language.

`extract_document` uses `LIGHTWEIGHT_MODEL` with a typed schema. Images and PDFs are inline attachments. UTF-8 chat exports are serialized as delimited text up to 24,000 characters. Oversize text returns `text_too_long`. Supported audio produces proposed `statement` fields only. If the configured lightweight model has no documented audio capability in the allowlist, the function returns `unsupported` with zero calls. Proposed fields require worker review. [Gemini 3.5 Flash-Lite](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-5-flash-lite), [Gemini 3.5 Flash](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/guides/gemini-3-5-flash), [Gemini 3.8 Flash](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini/3-8-flash)

The existing transport reserves against a worst-case compressed-media token estimate for PDF and audio. The cost limit may reject these calls before dispatch. Document extraction quality, rights phrasing and provider performance require live evaluation.

From the repository root, run `PYTHONPATH=backend uv run python -m evaluations.phase45.run_rights_eval --mode mock` for offline checks. Once the real legal registry and a Gemini provider are configured, use `--mode live` to collect provider measurements. The live runner uses synthetic accounts and evidence/case stores.
