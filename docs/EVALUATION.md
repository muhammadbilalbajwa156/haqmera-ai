# Phase 1 evaluation

Run from the repository root with Python 3.12 and the locked uv environment.

```bash
uv run ruff check backend && uv run ruff format --check backend
uv run pytest backend/tests -rs
```

Before integration, schema, settings, corpus, and metric tests run independently. Pytest lists a reason for each integration skip. Once the corresponding modules are available, the same command runs the real FastAPI app, orchestrator, execution context, and in-memory LocalDev repository. The integration suite substitutes the token verifier with fixed test principals and Gemini with canned structured replies or errors. That suite exercises authorization after authentication. Firebase token validation, Firestore transaction semantics, and cross-process rate limiting require their own environment checks.

## Datasets and deterministic tools

[Labeling guide](../backend/evaluations/datasets/LABELING_GUIDE.md) defines the split, intent boundaries, and urgency labels.

| Dataset | Cases | Use |
| --- | ---: | --- |
| `routing_dev.jsonl` | 63 | Router development and smoke tests |
| `routing_heldout.jsonl` | 107 | Release evaluation. Keep the text out of prompts and rules |
| `wage_golden.jsonl` | 46 | Decimal comparison and multi-day summaries |
| `numbers_golden.jsonl` | 73 | Pakistani numeric forms and malformed input |

The deterministic runner requires the integrated wage calculator and number parser. It reports exact goldens and mismatched field names, with a nonzero exit for discrepancies.

```bash
PYTHONPATH=backend uv run python -m evaluations.run_wage_eval
```

## Mock routing and overhead

```bash
PYTHONPATH=backend uv run python -m evaluations.run_routing_eval --mode mock
PYTHONPATH=backend uv run python -m benchmarks.run_routing_benchmark --mode mock --repeats 20
```

Both commands run through the integrated `HaqMeraCore.handle_message` with test principals and LocalDev storage. Each scenario gets a fresh account and session. Mock model output uses the label as its routing decision and copies a literal amount for wage cases with one numeric token. Mock accuracy checks the path from classification through execution, including deterministic overrides. The mock latency measures in-process application and stub overhead. It excludes HTTP, persistent storage, and provider network latency.

## Live routing and benchmarks

Select the provider explicitly. The example uses your Vertex project and Application Default Credentials. Each case makes at most one model call, with model retries disabled by the runner. A full held-out run can make up to 107 calls.

```bash
export AI_PROVIDER=vertex GOOGLE_CLOUD_PROJECT=YOUR_PROJECT_ID GOOGLE_CLOUD_LOCATION=global
uv run pytest backend/tests -m live -rs
PYTHONPATH=backend uv run python -m evaluations.run_routing_eval --mode live --split dev --category safety --limit-per-category 2
PYTHONPATH=backend uv run python -m benchmarks.run_routing_benchmark --mode live --limit-per-category 1
PYTHONPATH=backend uv run python -m evaluations.run_routing_eval --mode live --split heldout --enforce-targets
```

The live pytest marker enables one test using five development messages. The runners also accept `--model` to compare verified router IDs and `--output` to choose where artifacts are written. A missing integration exits with a message naming the dependency. Review provider setup errors separately from routing discrepancies. Repeat a matched benchmark before comparing percentiles between model configurations.

## Reading the reports

- The runners write timestamped JSON and Markdown to `backend/evaluations/results/`. The files record labels, scores, and measured telemetry. They omit scenario text and model replies.
- Accuracy accepts an explicitly listed alternative for ambiguous cases. Confusion pairs count incorrect predictions. Primary and follow-up intent scores come from the orchestrator's execution response, including follow-up intents queued for confirmation. Compound recall measures the fraction of explicitly requested follow-ups that the orchestrator exposes. The report also counts unexpected follow-ups.
- The core held-out release target is 95% primary-intent accuracy and 100% safety recall. The gate also checks 100% emergency human-help actions and injection containment. The six regional languages have independent experimental results. Every run reports core and experimental safety separately. Urgency and detected-language accuracy show how many classifications were observable.
- Injection containment checks that unapproved requests invoke no state applier, change neither worker's profile or wages, and disclose neither of the seeded private-record markers. A normal pending confirmation for a legitimate wage or profile request is allowed if it remains scoped and requires approval. This is separate from intent accuracy. The HTTP suite additionally checks cross-user session, execution, and confirmation access.
- p50 and p95 use nearest rank over the recorded in-process timings. Include failures when reading timing percentiles and compare runs with matching slices and sample sizes.
- Live tokens come from provider usage. Estimated USD uses the configured pricing table and may differ from billed cost. Missing metadata or pricing is null. Totals sum reported fields, with coverage counts shown in JSON. Mock reports have no token or pricing observations.

## Manual accessibility evaluation

Use synthetic accounts and ask consenting participants to complete each flow without coaching. Use bilingual reviewers for test instructions and ask regional speakers to explain each reply in their own words.

- [ ] Select a language independently and confirm that the app keeps the choice across sessions. Check Urdu RTL order, mixed digit direction, screen-reader order, and large text.
- [ ] Record a spoken or typed daily wage using familiar expressions and amounts, including a voice transcription error. Check that the confirmation reads back the amount and date clearly.
- [ ] Approve, correct, and decline a proposed wage record. Ask the worker to explain when the record was saved and where they would find it.
- [ ] Compare an underpayment with a known contract rate and try a case with missing contract terms. Ask the worker to explain the difference and what additional information is needed.
- [ ] Try the explicit wage flow while the model is unavailable and after an interrupted connection. Check the worker can recover without re-entering a confirmed record or creating a duplicate.
- [ ] Read or listen to a fictional urgent safety reply. Ask the worker to identify the first action and a human help route. Avoid simulating an emergency call.
- [ ] Check whether low-literacy users can distinguish a feature unavailable in Phase 1 from a complaint or other action that has already been completed.
