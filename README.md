# HaqMera AI · حق میرا

[![Apache-2.0 license](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
[![GitHub Actions CI](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)](.github/workflows/ci.yml)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](pyproject.toml)
[![Tests](https://img.shields.io/badge/tests-2%2C636_passing-2EA44F)](docs/TESTING.md)
[![Node.js 22](https://img.shields.io/badge/Node.js-22-339933?logo=nodedotjs&logoColor=white)](mobile/package.json)

**A voice-first worker-rights assistant for Pakistani daily-wage and informal workers.** Speak or type in Urdu, Shahmukhi Punjabi, or English to record work and pay. Review proposed changes before saving, check what’s owed against your work agreement, and use verified sources to prepare a complaint you can submit yourself. The assistant also accepts Roman Urdu and Roman Punjabi input.

GDG DevFest Pakistan 2026 Buildathon · Agents of Change

**Demo video:** [YouTube](https://youtu.be/Gn5sJ2dPTMw) · [Google Drive](https://drive.google.com/file/d/14-y93kBscrZI0onVSU0f153kh1nSw7vM/view) · [Submission and walkthrough](docs/SUBMISSION.md)

### Three ways to try it

| Preview | Who it is for | Link |
| --- | --- | --- |
| **Project overview** | Anyone: what HaqMera does, screenshots, architecture and setup | This README and [docs/](docs/README.md) |
| **Full app from zero** | Anyone: create a new account and use every feature from an empty profile | [haqmera-preview.vercel.app](https://haqmera-preview.vercel.app) |
| **Judges’ phone preview** | Judges: the app inside a phone frame with full control, plus a walkthrough | [haqmera-preview.vercel.app/judges](https://haqmera-preview.vercel.app/judges) |

**Voice:** the assistant is a live conversation. Tap the mic once, speak, and it answers out loud; tap again to stop. If the live line drops, your next question is answered the record-and-reply way without changing modes. Common questions about your own pay, profile and the app are answered instantly from a reviewed answer bank with about 1,950 pre-recorded Urdu, Punjabi and English clips.

**Tested:** 2,352 backend tests and 284 browser tests pass, and profile setup, the voice assistant and Gemini Live were verified on the live app in all three languages. [Test report](docs/TESTING.md)

| Voice profile setup · Urdu | Pay overview · English | Voice assistant · Punjabi | Rights guidance · Urdu |
| --- | --- | --- | --- |
| <img src="docs/images/ur-11-voice-onboarding.png" width="185" alt="Urdu voice profile setup: the assistant confirms the spoken name and asks the next question"> | <img src="docs/images/en-02-home.png" width="185" alt="Pay dashboard showing received and expected wages"> | <img src="docs/images/pa-03-assistant.png" width="185" alt="Shahmukhi Punjabi assistant with microphone and text controls"> | <img src="docs/images/ur-05-rights.png" width="185" alt="Urdu rights screen with employment and wage topics"> |

## Voice agent: measured improvement

Same 18 spoken and typed questions (Urdu, Punjabi, English) run against the live app before and after the final voice work:

| Measure | Before | After |
| --- | --- | --- |
| Typed answers correct | 12 / 18 | 18 / 18 |
| Live voice answers correct | 13 / 18 | 14 / 18 (all 6 English correct; misses are Punjabi speech-recognition cases) |
| Typed replies slower than 2 s | 5 | 1 |
| Pre-recorded answer clips | 0 | about 1,950 |

## Quick start

Use Python 3.12, uv, Node.js 22.13+ in the 22.x series, npm and Make. The first install needs network access. With AI disabled (`AI_PROVIDER=disabled`) and `local-dev` storage, you can sign in, enter work and pay, and explore the bundled rights sources without a cloud account. Gemini and cloud speech features require provider setup. [uv](https://docs.astral.sh/uv/) · [Deployment guide](docs/DEPLOY.md) · [Model configuration](docs/MODEL_CONFIGURATION.md)

**1. Start the API from the repository root.** On a fresh checkout, copy the root template and generate a signing key for your local development tokens. If you already have a `.env`, keep it and use the template to check its settings.

```sh
uv sync --frozen
cp .env.example .env
printf '\nDEV_AUTH_SECRET=%s\n' "$(uv run --frozen python -c 'import secrets; print(secrets.token_urlsafe(48))')" >> .env
make dev-backend
```

Open the [interactive API docs](http://localhost:8000/docs). The [readiness endpoint](http://localhost:8000/ready) reports `local-dev` storage and `disabled` AI. The [full backend environment reference](backend/.env.example) covers optional providers, limits and `LOCAL_DATA_FILE` for persisting records across restarts.

**2. Start the web app in a second terminal.** From the repository root, configure Expo and install frontend dependencies.

```sh
cp mobile/.env.example mobile/.env.local
(cd mobile && npm ci)
make dev-web
```

Open [localhost:3000](http://localhost:3000). `make dev-web` exports Expo and serves it through the local proxy, which forwards `/api/` to FastAPI. To test the frontend in isolation, `npm run web` from `mobile/` starts Expo on the same port. Stop the proxy before using it. [Frontend guide](mobile/README.md)

**3. Sign in with a development token.** From the repository root, run the command below and paste its output into **Development token** on the sign-in screen. The token expires after 15 minutes.

```sh
PYTHONPATH=backend uv run --frozen python -m haqmera.security.dev_tokens demo-worker
```

### Checks and optional Firestore emulator

`make setup` runs both dependency installs. `make lint` runs Ruff and TypeScript checks. `make test` runs the backend and browser suites. Install Chromium once and stop the dev web server so Playwright can serve its own test build on port 3000.

```sh
(cd mobile && npx playwright install chromium)
make lint
make test
```

The quick start and `docker-compose.yml` use local storage. For Firestore integration tests, install the Google Cloud CLI’s `cloud-firestore-emulator` component and Java 21. Start the emulator in one terminal, then run the tests from the repository root in another. `demo-haqmera` is the local emulator project name.

```sh
gcloud emulators firestore start --host-port=127.0.0.1:8150 --project=demo-haqmera
```

```sh
FIRESTORE_EMULATOR_HOST=127.0.0.1:8150 GOOGLE_CLOUD_PROJECT=demo-haqmera make test-backend
```

### GitHub Codespaces

The [dev container](.devcontainer/devcontainer.json) installs Python, uv and Node.js, runs `make setup` and forwards ports 3000 and 8000. Use the quick-start environment steps and start both services. The Codespaces browser preview can show the app and API docs. For development-token sign-in, open the Codespace in VS Code Desktop and use the private port forward at `localhost:3000`, which matches the app’s loopback sign-in check. [Codespaces port forwarding](https://docs.github.com/en/codespaces/developing-in-a-codespace/forwarding-ports-in-your-codespace?tool=vscode)

## How it works

The Expo app sends worker requests to FastAPI. Cloud Run hosts the production API, Firebase Authentication verifies sign-in, and Firestore stores worker records. [Architecture](docs/ARCHITECTURE.md) · [Deployment](docs/DEPLOY.md)

| Runtime agent | Role |
| --- | --- |
| `HaqMeraCore` | Resolves language, handles explicit actions and clear emergency signals, and uses structured Gemini routing where needed. |
| `PersonalAssistantAgent` | Helps with onboarding, worker profiles, wages, the HaqDiary ledger and emergency guidance. |
| `RightsResolutionAgent` | Connects rights questions to verified sources and guides evidence review, complaint preparation and case tracking. |

The Expo app calls a FastAPI backend. The backend calculates pay, checks consent and applies approved changes. The cloud deployment uses Cloud Run, Firebase Authentication, Firestore and private Cloud Storage. Verified legal coverage focuses on Punjab, and Punjabi speech is experimental. [Architecture](docs/ARCHITECTURE.md) · [Agent registry](docs/AGENT_REGISTRY.md) · [Voice](docs/VOICE.md) · [Legal sources](docs/LEGAL_SOURCES.md)

| Path | Contents |
| --- | --- |
| `backend/haqmera/` | API, runtime agents, ledger, rights workflows, voice and storage adapters |
| `backend/tests*/` and `backend/evaluations/` | Backend test suites, evaluation runners and datasets |
| `mobile/` | Expo app, browser tests and judges’ showcase |
| `docs/` and `scripts/` | Developer documentation, audit evidence, demo and deploy tooling |

[Documentation index](docs/README.md) · [Contributing](CONTRIBUTING.md) · [License](LICENSE) · [Notice](NOTICE) · [Security disclosure](SECURITY.md)
