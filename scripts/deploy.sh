#!/usr/bin/env bash
# Build and deploy the API using credentials from your gcloud CLI session.
set -euo pipefail

: "${PROJECT:?Set the Google Cloud project ID}"
: "${REGION:?Set the Cloud Run and Artifact Registry region}"
: "${API_SERVICE:?Set the Cloud Run API service name}"
: "${IMAGE_REPOSITORY:?Set the Artifact Registry repository name}"
: "${BUILD_SERVICE_ACCOUNT:?Set the Cloud Build service account email}"
: "${API_SERVICE_ACCOUNT:?Set the Cloud Run service account email}"
: "${EVIDENCE_BUCKET:?Set the private evidence bucket name}"
: "${EVIDENCE_URL_SECRET_NAME:?Set the Secret Manager resource name for the evidence signing secret}"

cd "$(dirname "$0")/.."
TAG="$(git rev-parse --short HEAD)"
if [[ -n "$(git status --porcelain)" ]]; then
  echo "Commit your changes first so the image tag identifies the build source." >&2
  exit 1
fi

AI_PROVIDER="${AI_PROVIDER:-disabled}"
settings="ENVIRONMENT=production##AUTH_MODE=firebase##FIREBASE_PROJECT_ID=${FIREBASE_PROJECT_ID:-$PROJECT}"
settings+="##STORAGE_BACKEND=firestore##ENABLE_DEV_ENDPOINTS=false##GOOGLE_CLOUD_PROJECT=$PROJECT"
settings+="##AI_PROVIDER=$AI_PROVIDER##GOOGLE_CLOUD_LOCATION=${GOOGLE_CLOUD_LOCATION:-global}"
settings+="##EVIDENCE_BUCKET=$EVIDENCE_BUCKET##CORS_ORIGINS=${CORS_ORIGINS:-[]}"
secrets="EVIDENCE_URL_SECRET=${EVIDENCE_URL_SECRET_NAME}:latest"
case "$AI_PROVIDER" in
  disabled|vertex) pricing_path=backend/haqmera/observability/pricing.json ;;
  gemini_api)
    : "${GEMINI_API_KEY_SECRET_NAME:?Set the Secret Manager resource name for the Gemini key}"
    pricing_path=backend/haqmera/observability/gemini_api_pricing.json
    secrets+=",GEMINI_API_KEY=${GEMINI_API_KEY_SECRET_NAME}:latest"
    ;;
  *) echo "AI_PROVIDER must be disabled, vertex or gemini_api." >&2; exit 1 ;;
esac
settings+="##PRICING_TABLE_PATH=${PRICING_TABLE_PATH:-$pricing_path}"

for key in ROUTER_MODEL LIGHTWEIGHT_MODEL REASONING_MODEL RATE_LIMIT_PER_MINUTE SCHEDULER_AUDIENCE SCHEDULER_SERVICE_ACCOUNT; do
  if [[ -v "$key" ]]; then settings+="##$key=${!key}"; fi
done

gcloud builds submit --config cloudbuild.yaml --project "$PROJECT" --region "$REGION" \
  --service-account="projects/$PROJECT/serviceAccounts/$BUILD_SERVICE_ACCOUNT" \
  --substitutions="_TAG=$TAG,_REGION=$REGION,_REPOSITORY=$IMAGE_REPOSITORY"

gcloud run deploy "$API_SERVICE" \
  --image="$REGION-docker.pkg.dev/$PROJECT/$IMAGE_REPOSITORY/backend:$TAG" \
  --region="$REGION" --project="$PROJECT" --service-account="$API_SERVICE_ACCOUNT" \
  --allow-unauthenticated \
  --min-instances=0 --max-instances=5 --concurrency=16 --cpu=1 --memory=1Gi --timeout=300 \
  --update-env-vars="^##^$settings" --update-secrets="$secrets"

URL="$(gcloud run services describe "$API_SERVICE" --region="$REGION" --project="$PROJECT" --format='value(status.url)')"
curl -fsS "$URL/ready"
printf '\nDeployed %s to %s\n' "$TAG" "$URL"
