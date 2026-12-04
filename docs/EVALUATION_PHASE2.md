# Phase 2 QA and evaluation

The HTTP suite exercises the Personal Assistant through FastAPI's `TestClient`, with signed dev tokens and a fresh in-memory repository. It covers onboarding, consent, greeting, tour, employment, preferences, account and memory boundaries, plus explicit routing to the two registered specialists.

## Run from the repository root

```bash
uv run ruff check backend && uv run ruff format backend
uv run pytest backend/tests_p2
uv run pytest backend/tests backend/tests_a backend/tests_b backend/tests_p2

PYTHONPATH=backend uv run python -m evaluations.phase2.run_onboarding_eval --mode mock
PYTHONPATH=backend uv run python -m evaluations.phase2.run_greeting_eval --cases 240 --seed 20261129
```

Current pytest discovery includes `backend/tests_p2`. The results and findings below describe the original QA run. The [pre-launch audit](AUDIT_PHASES_1-2.md) records current mock, emulator and historical live evidence. The greeting runner exits with status 1 when any case fails and still writes both reports.

For live onboarding, use an existing Vertex project with Application Default Credentials. Set `GOOGLE_CLOUD_PROJECT` in the environment first. The command sends synthetic onboarding text on fallback turns and can incur model charges.

```bash
AI_PROVIDER=vertex PYTHONPATH=backend uv run python -m evaluations.phase2.run_onboarding_eval --mode live
```

The runners write JSON and Markdown under `backend/evaluations/results/` by default. Git ignores the generated reports. Use `--output-dir` for a different destination.

## What is measured

- The [onboarding dataset](../backend/evaluations/datasets/onboarding_scenarios.jsonl) contains 84 conversations, 14 per input group. The groups are Urdu script, Roman Urdu, English, Punjabi Shahmukhi, Roman Punjabi, and mixed input. Each case labels its turn transitions, extracted answers, final draft answers, and optional skips. Replay checks the draft, consent gate, approved profile, employment and preferences over HTTP.
- Mock onboarding uses the product parsers and a scripted extractor on fallback turns. Its fixtures exercise replies, quota errors, unavailability, and an attempted overwrite of an earlier answer. Live runs use the product Vertex client for fallback turns. The 12 scripted fault scenarios run in mock mode. The instruction-like inputs run in both modes.
- Onboarding latency is end-to-end wall time per scored scenario, including HTTP reads used for verification. A completed onboarding reached approval. Calls per completed onboarding count observed model attempts on those scenarios. The live runner reads provider usage via the request budget and uses the product pricing table for estimates where usage is available. Mock reports leave provider tokens and cost unset.
- The greeting runner generates local records with cent-level amounts, optional overtime, repeated dates, previous-month entries, missing wage records, and open, expired or resolved confirmations. An independent Decimal calculation checks fact keys, source membership, sums over the listed IDs, the numbers in their corresponding localized text lines, and the wording for missing records. Greeting latency includes the local HTTP request and oracle check. The seed and Pakistan date are recorded together.

## Observed results

| Run | Outcome | Observations |
|---|---|---|
| Ruff lint and format | Passed | 125 files left unchanged by the formatter |
| Phase 2 pytest | 75 passed, 8 failed | Seven product findings, with the exact-phrase case tested in two variants |
| Combined pytest | 377 passed, 8 failed, 3 skipped, 2 deselected | The eight failures were all in Phase 2 |
| Onboarding mock | 84/84 passed | 24 fake calls, 0.286 per completed onboarding |
| Onboarding live | 72/72 scored passed, 12 skipped | 12 Vertex calls with usage, 0.167 per completed onboarding, 69.59 ms p50 and 929.45 ms p95 end to end, approximately USD 0.00588 estimated |
| Greeting mock | 177/240 passed | The 63 failures had incorrect shortfall source IDs. The numerical checks and localized briefing text passed in all 240 cases |

Live output-language scores were Urdu 24/24, Punjabi 36/36, and English 12/12. Mock output-language scores were Urdu 28/28, Punjabi 42/42, and English 14/14. The live fallback used `gemini-3.5-flash-lite`. Most scenarios took the deterministic path, and live fallback coverage is limited to the cases in this dataset. Firestore, Firebase revocation, browser playback, and speech quality were outside these runs.

Generated reports from these runs are available in [evaluation results](../backend/evaluations/results/). The final greeting run used seed `20261129` and Pakistan date `2026-11-30`.

## Bugs found

| Product location | Input | Expected | Observed |
|---|---|---|---|
| `assistant/onboarding.py:213,457` | Approve review with `store_employment_details: false` after granting both consents earlier | HTTP 403 and zero employment writes | HTTP 403, but the employment record is already persisted |
| `assistant/account.py:39` | `delete my account` or ` DELETE MY ACCOUNT ` | HTTP 422 and the account data retained | HTTP 200 and the data deleted |
| `models/genai_client.py:112`, `assistant/onboarding.py:312` | Ambiguous province answer with a simulated transient connection failure | One provider attempt and a localized retry | Three transport attempts and a localized retry. The response reports one call |
| `assistant/parsing.py:289` | Structured wage of PKR `10000001` per day | Localized validation error and the wage question stays active | The draft advances to hours without an error |
| `assistant/greeting.py:48` | Device date is one day behind Pakistan, with a wage record on the Pakistan date | Today's total includes the record | The device date is used and today's total is omitted |
| `assistant/greeting.py:141` | One underpaid and one overpaid wage record on the same date | Shortfall cites only the underpaid record | Shortfall amount is correct and the source IDs include both records |
| `api/assistant.py:118` | Delete an existing non-primary employment record | Successful deletion and the primary profile stays intact | HTTP 405 |
