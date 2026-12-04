#!/usr/bin/env bash
# Deploy a static Expo export to a project in your Vercel scope.
set -euo pipefail
: "${VERCEL_PROJECT:?Set your Vercel project name}"
: "${VERCEL_SCOPE:?Set your Vercel account or team slug}"
: "${HAQMERA_API_ORIGIN:?Set the HTTPS origin of the backend}"
: "${EXPO_PUBLIC_FIREBASE_API_KEY:?Set the public Firebase web key}"

API="$HAQMERA_API_ORIGIN"
if [[ ! "$API" =~ ^https://[a-zA-Z0-9.-]+(:[0-9]+)?$ ]]; then
  echo "HAQMERA_API_ORIGIN must be an HTTPS origin without a path." >&2
  exit 1
fi

HERE="$(cd "$(dirname "$0")/.." && pwd)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
(cd "$HERE" && EXPO_PUBLIC_LOCAL_DEV_LOGIN=false EXPO_PUBLIC_API_BASE=/api/v1 npm run build:web)
cp -r "$HERE/dist/." "$STAGE/"
# Expo places some fonts under assets/node_modules, which Vercel skips while uploading.
if [[ -d "$STAGE/assets/node_modules" ]]; then
  mv "$STAGE/assets/node_modules" "$STAGE/assets/nm"
fi
cat > "$STAGE/vercel.json" <<JSON
{
  "framework": null,
  "rewrites": [
    { "source": "/assets/node_modules/:path*", "destination": "/assets/nm/:path*" },
    { "source": "/api/:path*", "destination": "${API}/api/:path*" },
    { "source": "/judges", "destination": "/showcase.html" },
    { "source": "/((?!api/|_expo/|assets/|showcase).*)", "destination": "/index.html" }
  ],
  "headers": [
    { "source": "/(.*)", "headers": [ { "key": "X-Content-Type-Options", "value": "nosniff" }, { "key": "Referrer-Policy", "value": "no-referrer" } ] }
  ]
}
JSON
cd "$STAGE"
npx --yes vercel link --yes --project "$VERCEL_PROJECT" --scope "$VERCEL_SCOPE"
npx --yes vercel deploy --prod --yes --scope "$VERCEL_SCOPE"
