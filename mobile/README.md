# HaqMera web app

Use Node.js 22.13+ in the 22.x series. The repository’s [quick start](../README.md#quick-start) runs the Expo export and FastAPI together with local development-token sign-in. The [environment template](.env.example) describes Expo’s public settings. The [deployment guide](../docs/DEPLOY.md) covers Firebase sign-in and cloud hosting.

From `mobile/`, use the Expo development server for frontend-only work.

```sh
npm ci
npm run web
```

The Expo server uses port 3000. To exercise the real local API, use `make dev-web` from the repository root. It builds the app and serves it through the same-origin `/api/` proxy.

Run `make lint` and `make test-web` from the repository root. Install Chromium and stop the dev server before running browser tests on port 3000. [Test setup](../README.md#checks-and-optional-firestore-emulator) · [Screen verification](VERIFICATION.md) · [Integration status](PHASE8.md)
