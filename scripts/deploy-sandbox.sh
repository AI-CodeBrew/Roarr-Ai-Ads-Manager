#!/usr/bin/env bash
# Build the sandbox image (sandbox/) on Fly's builders, push it to Fly's registry, and point the
# backend at it. No local Docker needed. Run from anywhere in the repo:
#   scripts/deploy-sandbox.sh
# Setting the backend's SANDBOX_FLY_IMAGE secret restarts the backend; new conversations get the
# new image, and existing ones get a fresh Machine on their next command.
set -euo pipefail
cd "$(dirname "$0")/.."

SANDBOX_APP="${SANDBOX_APP:-roarr-sandbox}"
BACKEND_APP="${BACKEND_APP:-roarr-ai}"

# The label is a hash of sandbox/, so an unchanged folder reuses its image.
hash=$(find sandbox -type f ! -path '*/__pycache__/*' ! -name '*.pyc' -print0 | sort -z | xargs -0 sha256sum | sha256sum | cut -c1-12)
label="sbx-$hash"
image="registry.fly.io/$SANDBOX_APP:$label"

(cd sandbox && fly deploy --config fly.toml --app "$SANDBOX_APP" --build-only --push --remote-only --image-label "$label")
echo "Pushed $image"
fly secrets set "SANDBOX_FLY_IMAGE=$image" --app "$BACKEND_APP"
