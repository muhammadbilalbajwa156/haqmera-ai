<div align="center">

<img src="docs/images/banner.png" alt="HaqMera AI: voice-first worker-rights assistant in Urdu, Punjabi and English" width="100%">

# حق میرا · HaqMera AI

### Your wages. Your rights. In your own voice.

**A voice-first assistant that helps Pakistan's daily-wage workers record their work and pay, know what they are owed, and understand their rights — by speaking Urdu, Punjabi or English.**

[![Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue)](LICENSE)
![Gemini](https://img.shields.io/badge/Gemini-Live_voice-8E75B2?logo=googlegemini&logoColor=white)
![Cloud Run](https://img.shields.io/badge/Google_Cloud-Run_·_Firestore_·_Firebase-4285F4?logo=googlecloud&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![Expo](https://img.shields.io/badge/Expo-React_Native-000020?logo=expo&logoColor=white)
![Languages](https://img.shields.io/badge/languages-اردو_·_پنجابی_·_English-2EA44F)

**GDG DevFest Pakistan 2026 Buildathon · Agents of Change**

▶️ **[Watch the demo video](https://youtu.be/Gn5sJ2dPTMw)**

</div>

---

## The problem

Millions of construction workers, domestic workers, farm hands and labourers in Pakistan are paid in cash, by the day, with no written record. When an employer pays less or not at all, the worker has nothing to show — and most legal help is in English, on paper, and hard to read.

## What HaqMera does

| | |
| --- | --- |
| 🎙️ **Talk, don't type** | Tap the mic once and have a real conversation. The assistant answers out loud in Urdu, Shahmukhi Punjabi or English, and understands Roman Urdu and Roman Punjabi too. |
| 📒 **HaqDiary** | Record attendance, hours and payments by voice. Nothing is saved until the worker says yes. |
| 💰 **Know what you're owed** | Pay is worked out from the agreed wage and recorded days — received, expected and outstanding. |
| ⚖️ **Verified rights** | Answers about wages and labour law come only from verified Punjab sources, with the source shown. No invented laws. |
| 📝 **Complaint help** | Gathers evidence and prepares a complaint draft the worker reviews and submits themselves. Nothing is sent automatically. |
| 📍 **Help nearby** | Finds labour offices and legal help close to the worker. |
| 📄 **Reports** | A monthly earnings report the worker can download and show. |

## Screenshots

| Voice profile setup · Urdu | Pay overview · English | Voice assistant · Punjabi |
| :---: | :---: | :---: |
| <img src="docs/images/ur-11-voice-onboarding.png" width="220" alt="Urdu voice profile setup"> | <img src="docs/images/en-02-home.png" width="220" alt="Pay dashboard"> | <img src="docs/images/pa-03-assistant.png" width="220" alt="Punjabi voice assistant"> |
| **Rights guidance · Urdu** | **Complaint help · English** | **Help nearby · Punjabi** |
| <img src="docs/images/ur-05-rights.png" width="220" alt="Urdu rights screen"> | <img src="docs/images/en-07-complaints.png" width="220" alt="Complaint preparation"> | <img src="docs/images/pa-08-maps.png" width="220" alt="Help nearby map"> |

## Three agents, one conversation

```mermaid
flowchart LR
    W["🧑‍🔧 Worker<br/>speaks or types"] --> C["<b>HaqMeraCore</b><br/>orchestrator<br/>language · safety · routing"]
    C --> P["<b>Personal Assistant</b><br/>profile · wages · HaqDiary<br/>reports · app help"]
    C --> R["<b>Rights & Resolution</b><br/>verified law · evidence<br/>complaint drafts · cases"]
    P --> A["✅ Worker approves<br/>every change"]
    R --> A
```

- **HaqMeraCore** works out the language, catches emergencies, and sends each request to the right agent.
- **Personal Assistant** handles the worker's profile, wages, diary, reports and questions about the app.
- **Rights & Resolution** answers rights questions from verified sources and helps prepare complaints.

**Safety by design:** money is never saved without an explicit yes, laws and amounts are never guessed, complaints are never sent for the worker, and personal details are kept out of logs.

## Built with Google

Gemini (Live voice, routing and reasoning) · Vertex AI embeddings for instant answers · Cloud Speech-to-Text and Text-to-Speech · Cloud Run · Firestore · Firebase Authentication · Cloud Storage · Secret Manager

## The voice agent

Common questions — "what's my daily wage?", "how do I mark attendance?", "how do I make a report?" — are answered instantly from a reviewed bank of 582 answers and 3,600+ phrasings, with about 1,950 pre-recorded clips in three languages. Everything else goes to Gemini.

Same 18 spoken and typed questions, measured on the live app before and after the final voice work:

| Measure | Before | After |
| --- | :---: | :---: |
| Typed answers correct | 12 / 18 | **18 / 18** |
| Live voice answers correct | 13 / 18 | **18 / 18** |
| Typed replies slower than 2 s | 5 | **0** |
| Pre-recorded answer clips | 0 | **~1,950** |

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

## How it works (details)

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
