# Deploy HaqMera

The local stack can run without cloud services. A production install uses your own Google Cloud and Firebase project, IAM identities, Firebase application and API origin. The commands below can create billable resources when run.

## Run without Docker

Follow the [local quick start](../README.md#quick-start) for FastAPI, the Expo web proxy and development-token sign-in. The direct setup defaults to in-memory metadata and local evidence files. Set `LOCAL_DATA_FILE=.local_data/haqmera.local.json` in the root `.env` to persist metadata. For the Gemini Developer API, set `AI_PROVIDER=gemini_api`, provide your key and select the Developer API pricing table. [Backend environment reference](../backend/.env.example)

To use Firebase login with a local backend, add Firebase to your Google Cloud project or create a Firebase project on its free Spark plan. Enable **Authentication → Sign-in method → Email/Password**, register a web app in **Project settings → Your apps**, and copy its browser `apiKey` to `EXPO_PUBLIC_FIREBASE_API_KEY` in `mobile/.env.local`. Set `AUTH_MODE=firebase` and `FIREBASE_PROJECT_ID` in the root `.env`, and use `gcloud auth application-default login` with an identity permitted to read Firebase users. Rebuild the client with `EXPO_PUBLIC_LOCAL_DEV_LOGIN=false`. Add localhost to Firebase's authorized domains where needed. The backend rejects Firebase Auth emulator tokens. [Firebase password authentication](https://firebase.google.com/docs/auth/web/password-auth)

## 1. Choose a project and enable APIs

Create a Google Cloud project, attach your billing account, and choose regions for Cloud Run, Firestore and Cloud Storage. Use the same project for Firebase unless you intend to configure separate IAM. Install the Google Cloud and Firebase CLIs and sign in with your deployment identity.

```bash
export PROJECT=YOUR_PROJECT_ID REGION=YOUR_REGION
export API_SERVICE=YOUR_API_SERVICE IMAGE_REPOSITORY=YOUR_ARTIFACT_REPOSITORY
export BUILD_SA_ID=YOUR_BUILD_SA_ID API_SA_ID=YOUR_API_SA_ID
export BUILD_SERVICE_ACCOUNT="$BUILD_SA_ID@$PROJECT.iam.gserviceaccount.com"
export API_SERVICE_ACCOUNT="$API_SA_ID@$PROJECT.iam.gserviceaccount.com"
export EVIDENCE_BUCKET=YOUR_GLOBALLY_UNIQUE_BUCKET
export EVIDENCE_URL_SECRET_NAME=YOUR_SIGNING_SECRET_NAME

gcloud services enable --project="$PROJECT" \
  run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  firestore.googleapis.com storage.googleapis.com secretmanager.googleapis.com \
  identitytoolkit.googleapis.com securetoken.googleapis.com

gcloud artifacts repositories create "$IMAGE_REPOSITORY" --project="$PROJECT" \
  --location="$REGION" --repository-format=docker
```

Use `AI_PROVIDER=vertex` and enable `aiplatform.googleapis.com` for Vertex AI. Select serving model IDs and `GOOGLE_CLOUD_LOCATION` for your project. With `AI_PROVIDER=gemini_api`, set `GEMINI_API_KEY_SECRET_NAME` to a Secret Manager resource holding your Gemini Developer API key. The deploy script defaults to deterministic mode with `AI_PROVIDER=disabled`. For Developer API mode it selects the bundled Developer API rate table. Check that any alternate model IDs are supported and priced. [Vertex AI documentation](https://cloud.google.com/vertex-ai/generative-ai/docs/learn/overview)

## 2. Create Firestore, private storage and secrets

Create a Firestore **Native mode** `(default)` database in your chosen region. Deploy the repository’s indexes and deny-all client rules before exposing the app. The Python server uses service-account IAM to access Firestore. Wait for the composite indexes to finish building.

```bash
firebase deploy --only firestore --project "$PROJECT"
gcloud firestore fields ttls update expire_at --collection-group=rate_limits \
  --enable-ttl --project="$PROJECT"

gcloud storage buckets create "gs://$EVIDENCE_BUCKET" --project="$PROJECT" \
  --location="$REGION" --uniform-bucket-level-access --public-access-prevention

openssl rand -hex 32 | gcloud secrets create "$EVIDENCE_URL_SECRET_NAME" \
  --project="$PROJECT" --replication-policy=automatic --data-file=-
```

The signing key is shared across API replicas for short-lived evidence URLs. For Gemini Developer API, create a separate secret and grant the API service account access to that secret as well. Keep credentials out of web builds. Configure and test storage lifecycle and soft-delete policies against your worker-facing deletion and retention promises. Evidence retention metadata alone does not delete stored objects. [Cloud Run secrets](https://cloud.google.com/run/docs/configuring/services/secrets)

## 3. Grant service accounts narrowly scoped access

```bash
gcloud iam service-accounts create "$API_SA_ID" --project="$PROJECT"
gcloud iam service-accounts create "$BUILD_SA_ID" --project="$PROJECT"

gcloud projects add-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:$API_SERVICE_ACCOUNT" --role=roles/datastore.user
gcloud storage buckets add-iam-policy-binding "gs://$EVIDENCE_BUCKET" \
  --member="serviceAccount:$API_SERVICE_ACCOUNT" --role=roles/storage.objectUser
gcloud secrets add-iam-policy-binding "$EVIDENCE_URL_SECRET_NAME" --project="$PROJECT" \
  --member="serviceAccount:$API_SERVICE_ACCOUNT" --role=roles/secretmanager.secretAccessor
gcloud artifacts repositories add-iam-policy-binding "$IMAGE_REPOSITORY" \
  --project="$PROJECT" --location="$REGION" \
  --member="serviceAccount:$BUILD_SERVICE_ACCOUNT" --role=roles/artifactregistry.writer
gcloud projects add-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:$BUILD_SERVICE_ACCOUNT" --role=roles/logging.logWriter
```

Grant the Cloud Build identity read access to the [Cloud Build source staging bucket](https://cloud.google.com/build/docs/securing-builds/configure-user-specified-service-accounts) if the build requires it. The deployment identity needs Cloud Build build-submission access, Cloud Run deployment access (including permission to configure public invocation), Artifact Registry read access and `iam.serviceAccounts.actAs` on the build and API identities. Keep provisioning permissions on the provisioning identity.

For Firebase Auth, create a project-level custom role with `firebaseauth.users.get`, `firebaseauth.users.update`, and `firebaseauth.users.delete` for the API identity. Verification checks disabled and revoked accounts. The update and delete permissions support worker-initiated session revocation and account deletion. Apply those permissions in the Firebase project if it is separate. Enable Vertex only when needed and give the API identity `roles/aiplatform.user` in the model project. [Firestore IAM](https://cloud.google.com/firestore/docs/security/iam) · [Identity Toolkit permissions](https://docs.cloud.google.com/iam/docs/roles-permissions/identitytoolkit)

## 4. Configure Firebase and deploy the API

Add Firebase to the project, enable Email/Password authentication, register a web app, and add the deployed web domain under Authentication's authorized domains. Obtain the public browser API key from that web app configuration. Restrict the key to the APIs and allowed sites required by your Firebase sign-in flow, and verify registration, refresh and password reset. [Firebase key guidance](https://firebase.google.com/docs/projects/api-keys)

With the deployment variables exported and a clean Git checkout:

```bash
export FIREBASE_PROJECT_ID="$PROJECT"
./scripts/deploy.sh
export HAQMERA_API_ORIGIN="$(gcloud run services describe "$API_SERVICE" \
  --project="$PROJECT" --region="$REGION" --format='value(status.url)')"
curl -fsS "$HAQMERA_API_ORIGIN/ready"
```

The API accepts traffic at Cloud Run so the browser can present Firebase credentials. Worker routes verify those credentials in the app. Use the same-origin proxy below to keep browser CORS simple. For a direct cross-origin HTTP client set `CORS_ORIGINS` to a JSON list of permitted origins.

## 5. Deploy the web app

In `mobile`, run `npm ci` and export `EXPO_PUBLIC_FIREBASE_API_KEY` from your Firebase web app settings. Both scripts take `HAQMERA_API_ORIGIN` from the environment and rebuild the Expo export using the same-origin API path.

**Cloud Run**

Create a dedicated web runtime service account with no access to worker data. Give your deployment identity permission to act as that account. The Cloud Run source build requires its build identity to have `roles/run.builder`. Enable Artifact Registry and Cloud Build as above. [Cloud Run source deployment](https://docs.cloud.google.com/run/docs/deploying-source-code)

```bash
export WEB_SERVICE=YOUR_WEB_SERVICE
export WEB_SERVICE_ACCOUNT=YOUR_WEB_SA@YOUR_PROJECT_ID.iam.gserviceaccount.com
./scripts/deploy-web.sh
```

The web container forwards HTTP and WebSocket connections to the API. Configure both services with enough timeout for your Live settings.

**Vercel**

Create an **Other** framework project in your Vercel account or team, then authenticate with the Vercel CLI.

```bash
export VERCEL_PROJECT=YOUR_VERCEL_PROJECT
export VERCEL_SCOPE=YOUR_VERCEL_TEAM_OR_ACCOUNT
./scripts/deploy-vercel.sh
```

The script links to that project and publishes a static export with an HTTP API rewrite. For Live voice, set `EXPO_PUBLIC_LIVE_URL` to the API’s direct `wss://YOUR_API_HOST/api/v1/voice/live` endpoint before building and add the web deployment’s HTTPS origin to the backend’s `VOICE_LIVE_ALLOWED_ORIGINS` JSON array. Cloud Run can also serve both HTTP and WebSockets behind the same web origin. [Vercel rewrites](https://vercel.com/docs/rewrites)

## Optional services and operation

- **Speech and Gemini Live.** Enable `speech.googleapis.com` and `texttospeech.googleapis.com` for turn-based speech. Give the API identity the Speech Client role for recognition and enable the required service usage permission on the billing project. With Vertex AI enabled and a supported regional model, set `VOICE_LIVE_ENABLED=true`. Check the provider, location and rollout limits in [Voice](VOICE.md) and [Live voice](VOICE_LIVE.md).
- **Legal library and Maps.** Enable and provision search via the [legal library guide](LEGAL_LIBRARY.md). For optional Maps lookups and driving distances, configure the APIs, runtime identity, quotas, and privacy notice described in [Places](PLACES.md).
- **Scheduled jobs and notifications.** When you enable Cloud Scheduler, use a dedicated caller account to send OIDC requests to `POST /internal/jobs/run-due`. Set `SCHEDULER_SERVICE_ACCOUNT` to that account’s email and set the job’s OIDC audience and `SCHEDULER_AUDIENCE` to the exact same API origin. Grant the job creator permission to act as the caller. For FCM permissions and validation mode, see [Push](PUSH.md).

Apply optional runtime variables on Cloud Run with `gcloud run services update "$API_SERVICE" --project "$PROJECT" --region "$REGION" --update-env-vars ...` or the Cloud Console. Test sign-in, wage entry, a PDF download and cross-account isolation with fictional accounts. See the [operations notes](PRODUCTION.md) and [cloud usage](CLOUD_USAGE.md).
