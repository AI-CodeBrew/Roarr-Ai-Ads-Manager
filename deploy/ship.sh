#!/usr/bin/env bash
# Ship this folder to the server and deploy, from your own computer (no GitHub access needed on the
# server). The first run installs the server and asks for settings; later runs just update.
#   bash deploy/ship.sh                       # uses the defaults below
#   bash deploy/ship.sh ubuntu@1.2.3.4 ~/.ssh/roarr-ai.pem
# Never sends .env, keys, local data or build output; the server's own .env and backups stay put.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

SERVER="${1:-${ROARR_SERVER:-ubuntu@13.39.159.65}}"
KEY="${2:-${ROARR_KEY:-roarr-ai.pem}}"
[ -f "$KEY" ] || { echo "Key file not found: $KEY" >&2; exit 1; }
chmod 400 "$KEY"
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new)

echo "==> Preparing $SERVER"
"${SSH[@]}" "$SERVER" 'command -v rsync >/dev/null || { sudo apt-get update -y && sudo apt-get install -y rsync; }; mkdir -p ~/roarr-v2'

echo "==> Sending the code"
rsync -az --delete \
  --include '.env.example' --include '.env.production.example' \
  --exclude '.git/' --exclude '.env' --exclude '.env.*' \
  --exclude '*.pem' --exclude '*.key' \
  --exclude 'var/' --exclude 'backups/' --exclude 'node_modules/' --exclude 'node_modules' \
  --exclude 'dist/' --exclude '.venv/' --exclude '__pycache__/' --exclude '.pytest_cache/' \
  --exclude '.ruff_cache/' --exclude '.mypy_cache/' --exclude '*.tsbuildinfo' --exclude 'dump.rdb' \
  --exclude '*.tgz' --exclude '.DS_Store' --exclude '.idea/' --exclude '.vscode/' --exclude 'roarr-report*' \
  -e "${SSH[*]}" ./ "$SERVER:roarr-v2/"

echo "==> Deploying"
"${SSH[@]}" -t "$SERVER" 'cd ~/roarr-v2 && if [ -f .env ]; then bash deploy/deploy.sh --no-pull; else bash deploy/install.sh; fi'
