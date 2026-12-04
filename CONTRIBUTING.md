# Contributing to HaqMera

## Development workflow

1. Follow the [local quick start](README.md#quick-start) and try the worker flow you plan to change.
2. In your issue or pull request, describe the worker-facing problem and how to reproduce it. Include the affected language or script, device or browser and relevant feature flags. Use fictional data in examples and recordings.
3. Run the checks for your change and report the results. For storage changes, run the backend suite with the [Firestore emulator](README.md#checks-and-optional-firestore-emulator). For API changes, regenerate the schema and review the diff.

Run these targets from the repository root. `make setup` needs Python 3.12, uv, Node.js 22.13+ in the 22.x series, npm and network access. The [browser-test setup](README.md#checks-and-optional-firestore-emulator) installs Chromium. Leave port 3000 free for Playwright.

| Command | What it runs |
| --- | --- |
| `make setup` | Installs backend and frontend dependencies from their lockfiles. |
| `make lint` | Runs Ruff and the frontend TypeScript check. |
| `make format` | Applies Ruff formatting to `backend/` and `scripts/`. |
| `make test-backend` | Runs pytest. Live-provider tests are excluded by default and emulator-specific tests need the local emulator. |
| `make test-web` | Runs the Node proxy tests and mocked Playwright suite. |
| `make test` | Runs both test targets. |
| `make openapi` | Exports the FastAPI schema to `docs/openapi.json`. |

## Coding rules

- Use verified official sources for laws, wage rates, offices and contacts. Include the source, jurisdiction and verification date for factual changes. Keep test data fictional and report only observed test results. [Legal sources](docs/LEGAL_SOURCES.md)
- Keep personal data and secrets out of logs, fixtures and commits. Logs must exclude worker text, prompts, names, phone numbers, CNICs and locations. Derive the worker identity from the verified principal. [Security](docs/SECURITY.md)
- Keep wage calculations deterministic and sensitive changes confirm-before-save. Agents propose changes and the backend applies approved writes. Confirmations are single-use and expire. Keep complaint submission under the worker’s control. [Ledger](docs/LEDGER.md) · [Complaint workflow](docs/COMPLAINTS.md)
- Keep the three runtime agents `HaqMeraCore`, `PersonalAssistantAgent` and `RightsResolutionAgent`. Extend their existing tools and workflows. [Agent registry](docs/AGENT_REGISTRY.md)

## Add or update translations

1. Add or update `en` (English), `ur` (Urdu) and `pa` (Shahmukhi Punjabi) together in the feature’s existing copy table. Use Shahmukhi for displayed Punjabi. Keep interpolation tokens, worker-entered values and RTL number isolation intact. [Web copy](mobile/copy.ts) · [Locale helpers](mobile/locale.tsx) · [Voice copy](mobile/voice/copy.ts) · [Backend localization](backend/haqmera/core/localization.py)
2. Mark new Punjabi wording with a `Native review pending` comment near the copy and mention it in the pull request until a native Shahmukhi Punjabi speaker reviews it. Preserve the existing `needs_native_review` flag for unreviewed portal wording. Ask a native Urdu speaker to review Urdu wording too. [Portal translations](backend/haqmera/legal/portals.py)
3. Check the wording in context in all three languages, including right-to-left direction, interpolated dates and amounts, and spoken readback where the feature uses it.

[Code of conduct](CODE_OF_CONDUCT.md) · [Private security reporting](SECURITY.md)
