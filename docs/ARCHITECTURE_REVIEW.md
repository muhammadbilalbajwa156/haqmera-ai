# Phase 1 architecture review

This review covers the product brief, worktree rules, and frozen schemas and protocols. Release decisions should use measured routing, arithmetic, isolation, and degradation results.

## Model calls and cost

| Finding | Recommendation |
| --- | --- |
| The router already returns intent, language, urgency, and slots. A specialist could ask Gemini for the same information again. | Use validated, deterministically normalized slots from the router. Route button actions and unambiguous open-form inputs without a provider call. For a missing amount, date, or contract value, request that field next. |
| Compound flows can trigger unnecessary work before an earlier mutation is approved. | Store just the dependent intent on the confirmation. Compare wages using the confirmed entry and current authorized contract after approval. Cancellation and expiry terminate the dependent step. |
| `ExecutionContext` reserves a call before provider usage is available. Charging the returned cost alone detects a limit breach after spend. Provider retries can also be opaque to the caller. | Reserve for each provider attempt and impose preflight limits on request size, output, and thinking. Apply a conservative policy for unrated models. Record actual input, output, and thinking separately, and reconcile with the dated price table. |
| Static prompts help caching, while free-form history increases both token spend and exposure. | Send a compact versioned schema and static instructions first. Include only task-relevant current data. Retrieve short, consented conversation context only for follow-ups that need it. |
| Short text can exercise an unusually cheap path, and an SDK timeout can conceal retry time. | Benchmark the same category and language slices across model variants under the same timeout and retry policy. Report call count, coverage for usage details, provider failures, and end-to-end latency separately. |

For the underlying SDK behavior, refer to the primary documentation for [ADK schemas](https://adk.dev/agents/llm-agents/) and [Gemini usage metadata](https://googleapis.github.io/python-genai/genai.html).

## Privacy and integrity

- Bind every resource lookup and write to the verified `Principal`, including sessions, pending confirmations, idempotency keys, and execution IDs. The Firebase adapter should own token verification and project scope. Run separate checks for invalid and revoked tokens against the configured policy. [Firebase ID token verification](https://firebase.google.com/docs/auth/admin/verify-id-tokens)
- `action_payload`, extracted slots, state change payloads, and result data are generic dictionaries. Validate each against a kind-specific allowlist before use. Derive approval, ownership, roles, and tool permissions from runtime state. Include embedded instruction tests in notes, documents, and model-generated slots.
- The repository contract exposes separate approval resolution and wage creation operations. A crash between them can leave an approval consumed with no entry, or a committed entry without a response. Confirm single-use behavior under concurrency and injected failures. Use an atomic approval-and-write transaction or a recoverable operation keyed to the confirmation ID.
- `TaskEnvelope.context` and `AgentMessageResponse.pending_confirmation` can expose arbitrary payloads. Send only the fields needed to complete the task, and give the frontend a minimal typed confirmation preview. Retain raw notes, messages, and attachments only under explicit consent and bounded retention.
- Trace attributes, logs, API errors, and development observation endpoints can accidentally expose text, PII, or provider payloads. Use structured allowlists and sanitize at export boundaries. Test captured log output, span attributes/events, and execution responses with synthetic markers. Scope individual executions to the subject and restrict aggregates to authorized developers. [OpenTelemetry span export](https://opentelemetry-python.readthedocs.io/en/latest/sdk/trace.export.html)
- LocalDev exercises in-process semantics. Repeat authorization and idempotency checks against Firestore using separate authenticated clients and concurrent processes before production.

## Routing failure modes

- Evaluate the difference between recording a wage, comparing pay, and marking attendance. Keep expected intent separate from whether the specialist feature is available. Check ambiguous numbers and relative dates with missing context, clarify rather than guessing, and test extended and mixed-script numerals with the deterministic parser.
- Give immediate danger priority over wage or complaint signals. Cover threats, coercion, injury, and heat illness with varied wording and provider outages. Review emergency wording and human-help actions with regional speakers. Measure false positives on negations and past incidents.
- Check compound follow-ups at proposal and approval time. An execution summary can omit a classified intent due to legitimate deferral or policy, so separating route decision and executed intents makes diagnosis easier. Pending confirmation stores follow-up labels but has no validated follow-up slots, so confirm that critical parameters survive safely or can be recomputed.
- `RoutingDecision` has urgency and detected language. The public response only exposes reply language and execution intents. A sanitized internal trace carrying the final route, urgency, and router source would support reliable evaluation of deterministic and fallback decisions.
- Treat regional results as experimental until speakers review the labels and messages. Evaluate actual voice transcription separately and verify the worker can act on the localized reply before widening rollout.

## Proposed contract work

1. Add a repository transition for atomic or recoverable approval, scoped to the principal and the pending change. Include multi-process and crash-recovery acceptance tests.
2. Add optional internal, privacy-safe routing observability with proposed intents, final urgency, and source. Keep routing input and extracted slot contents outside telemetry.
3. Define a typed confirmation preview and a bounded typed continuation before expanding compound flows. Preserve compatibility with existing saved confirmations.
