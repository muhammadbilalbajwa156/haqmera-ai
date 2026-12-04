#!/usr/bin/env bash
# Deploy the Expo export and same-origin HTTP/WebSocket proxy to Cloud Run.
set -euo pipefail
: "${PROJECT:?Set the Google Cloud project ID}"
: "${REGION:?Set the Cloud Run region}"
: "${WEB_SERVICE:?Set the Cloud Run web service name}"
: "${WEB_SERVICE_ACCOUNT:?Set the Cloud Run web service account email}"
: "${HAQMERA_API_ORIGIN:?Set the HTTPS origin of the backend}"
: "${EXPO_PUBLIC_FIREBASE_API_KEY:?Set the public Firebase web key}"

if [[ ! "$HAQMERA_API_ORIGIN" =~ ^https://[a-zA-Z0-9.-]+(:[0-9]+)?$ ]]; then
  echo "HAQMERA_API_ORIGIN must be an HTTPS origin without a path." >&2
  exit 1
fi

HERE="$(cd "$(dirname "$0")/.." && pwd)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
(cd "$HERE" && EXPO_PUBLIC_LOCAL_DEV_LOGIN=false EXPO_PUBLIC_API_BASE=/api/v1 EXPO_PUBLIC_LIVE_URL= npm run build:web)
cp -r "$HERE/dist" "$STAGE/dist"
cp "$HERE/Dockerfile.web" "$STAGE/Dockerfile"
mkdir "$STAGE/scripts"
cp "$HERE/scripts/dev-proxy.mjs" "$STAGE/scripts/"
gcloud run deploy "$WEB_SERVICE" --source "$STAGE" --project "$PROJECT" --region "$REGION" \
  --service-account "$WEB_SERVICE_ACCOUNT" \
  --allow-unauthenticated --min-instances=0 --max-instances=3 --memory=256Mi --cpu=1 --timeout=300 \
  --update-env-vars="HAQMERA_API_ORIGIN=$HAQMERA_API_ORIGIN"
gcloud run services describe "$WEB_SERVICE" --project "$PROJECT" --region "$REGION" --format='value(status.url)'
