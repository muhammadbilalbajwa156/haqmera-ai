# Historical frontend verification

The measurements below describe earlier frontend prototypes. For the current authenticated web app, see the [integration matrix](PHASE8.md) and [publication verification](../docs/OPEN_SOURCE_AUDIT.md#verification).

# Frontend audit verification — 1 December 2026

- TypeScript: `npm run typecheck` passed.
- Browser suite: **44 tests passed** with system Chromium, using Asia/Karachi time. This includes 54 rendering combinations (nine screens × English/Urdu × 320/390/430 px), plus registration, individual editing, reload, opt-in storage/sign-out/deletion, blocked/corrupt storage, Urdu payment proposals and confirmation, comma/precision/negation input cases, duplicate-date protection, case edits/status, attendance, long values, 320×480 dialogs, loading replay, and the existing connected/showcase journeys.
- Dispatch audit: all **36 PageAction values** have handlers.
- Production export and single-file showcase build: passed, with 15 embedded app assets.
- Standalone offline check: passed in an opaque browser origin with networking disabled; payment entry, report download, Urdu and Back worked with zero external requests or page errors.
- Production visual captures: 20 English/Urdu states (nine app pages plus loading) and three desktop/mobile showcase views; images were awaited and no page errors occurred. The Urdu loading capture waits for the Urdu state explicitly.
- Repository regressions: **90 Python tests passed, 2 live-provider tests skipped**; Ruff clean. No backend code or API contracts changed for this frontend audit.
- `git diff --check`: passed. No push was performed.

The cloud browser's administrator policy blocks direct `file://` navigation. The downloadable single-file HTML was instead read back and exercised by the successful opaque-origin/offline test; opening it directly on a physical desktop remains unverified. Native builds, physical-device usability, native sharing/cache/storage, actual browser dictation providers and authenticated live services remain outside these checks. No production authentication or official filing is claimed.

See `FRONTEND_AUDIT.md` for findings, fixes and the control inventory. Earlier verification is retained below for history.

---

# Interactive showcase verification — 30 November 2026

The app is embedded in a real interactive phone on a responsive hackathon-style web page. Tests cover synchronized page/app navigation, preserving profile edits across language/screen changes, Back dismissing dialogs before navigating, confirmed Reset, Home, focus mode, background motion/reduced motion, narrow-screen bounds, message validation, file selection and downloads inside the phone.

`npm run typecheck`, the web showcase build and the standalone offline smoke check passed. The complete Playwright run passed **27 tests**, including the original app regression checks and eight showcase scenarios. The standalone check runs in an opaque browser origin with networking disabled, enters a payment, downloads its report, switches to Urdu and navigates back without page errors or external requests. Backend regression verification remains 90 passed and two live-provider tests skipped, with Ruff clean. Native builds and live services remain unverified as described below.

# Verification — 29 November 2026

- `npm run typecheck`: passed.
- `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH=/usr/bin/chromium npm run test:web -- --workers=2`: **19 passed**.
- Browser rendering: all nine screens, English and Urdu, at 320/390/430-point widths (54 screen/language/width combinations), with no page errors, missing images/fonts or horizontal overflow.
- Connected flows: welcome/section/assistant navigation; real-date and amount validation; shared June Diary/Home totals; November CSV export; case drafts, evidence, references, follow-ups and report downloads; shared profile/contract data; receipt removal; explicit location requests and Google link generation; Urdu settings/readable view; export and confirmed local deletion.
- Initial Urdu screens were checked for stray English interface text. Only currency notation and case identifiers remain in Latin script.
- `EXPO_OFFLINE=1 npx expo export --platform web --output-dir dist`: passed.
- Production captures: 18 PNGs covering every screen in both languages. Final visual review corrected the Urdu Rights subtitle/wave overlap.
- Standalone HTML: all nine sections worked offline in Urdu after loading the bundled HTML. No browser page errors occurred.
- Repository regressions: **90 Python tests passed; 2 live-provider tests skipped**. `uv run ruff check backend` passed. Live Google calls were not needed for this UI work.

Map destinations, permissions and downloads are exercised with fictional data and intercepted external pages. These checks do not verify a real office, phone number, statutory wage, Google Maps travel estimate or official case submission. Native iOS/Android compilation, physical-device accessibility, system speech availability, native sharing/cache cleanup and authenticated API integration remain unverified. Live microphone transport and sign-in are preview flows. No GitHub push was performed.
