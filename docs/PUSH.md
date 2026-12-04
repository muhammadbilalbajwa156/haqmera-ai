# Spoken reminders and alerts

Phase 7 delivers the existing Phase 3 in-app reminders and alerts to opted-in devices. Push payloads carry generic localized text and an opaque notice ID. Opening a notice uses worker authentication and the saved Phase 3 text. HaqMera's existing voice endpoint can synthesize that text after a user gesture. No audio or private reminder detail is delivered in a push.

## Firebase evidence on 2026-12-01

- FCM HTTP v1 uses an OAuth 2.0 bearer from ADC or a service account with `firebasecloudmessaging.messages.create`. The send endpoint accepts `validate_only` for validation without delivery. The historical probe used an already-enabled FCM API. [Auth](https://firebase.google.com/docs/cloud-messaging/send/v1-api) · [Send and validate](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages/send) · [IAM permission](https://docs.cloud.google.com/iam/docs/roles-permissions/firebasecloudmessaging)
- The live ADC call with `validate_only: true` and a deliberately invalid registration token returned HTTP 400 `INVALID_ARGUMENT` in **0.280 s** after token refresh. A separate dry run targeting a deliberately invalid FID returned HTTP 404 `NOT_FOUND` with `UNREGISTERED` in **0.242 s**. The calls establish both target shapes and validation, with no device delivery or live browser receipt. Firebase prices FCM at no charge. Firestore scans and receipts, Cloud Run, Scheduler and speech synthesis follow their own billing. [Pricing](https://firebase.google.com/docs/projects/billing/firebase-pricing-plans) · [HaqMera voice pricing](VOICE.md#cost)
- New browser clients should use the Firebase Installation ID from `register()` and `onRegistered()`. Web push uses a secure context, service worker, user permission and the public VAPID key. FCM v1 has a `fid` target and keeps the deprecated `token` target during migration. HaqMera accepts either. A client should use one registration method per installation. ADC, Google credentials and the private VAPID key stay server-side. [Web setup](https://firebase.google.com/docs/cloud-messaging/web/get-started) · [FCM targets](https://firebase.google.com/docs/reference/fcm/rest/v1/projects.messages) · [Web receipt and click handling](https://firebase.google.com/docs/cloud-messaging/web/receive-messages)

## App contract

Each worker route requires the normal Firebase bearer and uses only its verified UID.

| Request | Contract |
| --- | --- |
| `POST /api/v1/push/devices` | Register or refresh an opaque `device_id` with exactly one of `fid` or `token`, plus `opt_in: true`. Optional `quiet_start` and `quiet_end` are local HH:MM and default to 22:00 and 07:00 in Asia/Karachi. Equal values disable the device's quiet window. Returns 204 and supports five devices per worker. Updating the same ID replaces a rotated registration without dropping delivery receipts. |
| `DELETE /api/v1/push/devices` | JSON `{"device_id":"<opaque installation ID>"}` returns 204. Remove the authenticated worker's registration before signing out or switching UID. Clear local flags and unsubscribe or rotate the browser registration on shared devices. |
| `GET /api/v1/push/notices/{notice_id}` | After click and sign-in, fetch the authenticated worker's notice. Returns `language`, `title`, `body`, and `speakable.first` / `speakable.more`. The missing/foreign notice response is 404. Global quiet mode yields no speech chunks. |

A web click handler forwards the opaque ID to the app at its normal same-origin location. Render the authorized title and body and pass each returned speech chunk to `POST /api/v1/voice/synthesize` in an owned voice session set to the returned language. Use a tap-to-hear control when the browser blocks audio. The existing voice route checks quiet mode, and Punjabi speech stays behind its existing experimental opt-in. Clear account-scoped data and cancel late requests on sign-out. The authenticated app UI can always show in-app notifications if push or speech is unavailable.

## Dispatcher

`POST /internal/jobs/push` uses the existing scheduler OIDC verifier and reports counts only. The existing due-jobs handler can run the same dispatcher after it has updated monitoring and generated reminders. The service scans recent unread notification records across accounts and validates the stored UID against the Firestore path. The per-device claim rechecks unread state, account deletion, opt-in, enrollment time, quiet mode and quiet hours inside an account transaction. Quiet-hour notices can be delivered after the window if still unread and recent. Messages have a 60-second provider TTL.

A durable receipt precedes each real submit. It prevents overlapping scheduler runs from sending duplicates. A crash or unknown provider response can leave a receipt for a push that never arrived. A confirmed invalid registration is removed only if its generation still matches. Validation runs do not consume receipts or remove registrations. A counted `accepted` indicates FCM accepted the request or dry run. Browser receipt and audio playback are separate.

`PUSH_ENABLED` defaults to `false`. Set `PUSH_PROJECT` to the Firebase project ID. `PUSH_VALIDATE_ONLY` defaults to `true`. The defaults are a 24-hour notification window, 120 recent records scanned, 30 sends per run and a five-second HTTP timeout. A large burst can push older notices outside the newest scan window. Those notices remain in-app. These values are configurable through `PUSH_MAX_AGE_HOURS`, `PUSH_SCAN_LIMIT`, `PUSH_MAX_SENDS` and `PUSH_HTTP_TIMEOUT_SECONDS`.

### Deployment requirements

- Enable `fcm.googleapis.com` in the Firebase project and grant the API service account a custom role with `firebasecloudmessaging.messages.create`. Keep Firestore client rules closed.
- Configure HTTPS, the Firebase Messaging web app, the service worker and public VAPID key. Handle registration and unregistration callbacks and explicit worker opt-in. Verify that the click handler retrieves the notice only after Firebase restores auth.
- Check quiet hours, default quiet mode, account switch, registration rotation and authenticated voice playback on an owned device. Owner-run live receipt tests require explicit authorization to turn off dry run. Keep the Phase 3 in-app notice as the fallback.
