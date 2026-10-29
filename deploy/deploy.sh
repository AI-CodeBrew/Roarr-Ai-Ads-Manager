#!/usr/bin/env bash
# Deploy or update Kluck on this server: pull the latest code, rebuild, restart, check health.
#   bash deploy/deploy.sh            # pull main and deploy
#   bash deploy/deploy.sh --no-pull  # deploy what's here (code shipped by deploy/ship.sh has no .git)
# A restart ends any agent run in progress (it's marked interrupted), so deploy at a quiet moment.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

COMPOSE=(docker compose -f docker-compose.prod.yml)

if [ ! -f .env ]; then
  echo "No .env here. Start from the example: cp deploy/.env.production.example .env" >&2
  exit 1
fi
grep -q '^POSTGRES_PASSWORD=change-me' .env && { echo "Set POSTGRES_PASSWORD in .env first." >&2; exit 1; }

if [ "${1:-}" != "--no-pull" ] && [ -d .git ]; then
  echo "==> Pulling the latest code"
  git pull --ff-only
fi

echo "==> Building images"
"${COMPOSE[@]}" build --pull

echo "==> Starting"
"${COMPOSE[@]}" up -d --remove-orphans

echo "==> Waiting for the backend"
for _ in $(seq 1 60); do
  status="$("${COMPOSE[@]}" ps --format '{{.Health}}' backend 2>/dev/null || true)"
  [ "$status" = "healthy" ] && break
  sleep 3
done
if [ "$status" != "healthy" ]; then
  echo "The backend didn't come up. Last logs:" >&2
  "${COMPOSE[@]}" logs --tail 80 backend >&2
  exit 1
fi

echo "==> Building the code-sandbox image (first time takes a minute)"
"${COMPOSE[@]}" exec -T backend python -c "
from app.config import get_settings
from app.sandbox.docker_sandbox import DockerManager
s = get_settings()
if s.sandbox_mode == 'docker':
    DockerManager(s).ensure_image()
    print('sandbox image ready')
else:
    print('sandbox mode is', s.sandbox_mode)
" || echo "(couldn't prebuild the sandbox image; it will build on first use)"

echo "==> Cleaning up old images"
docker image prune -f >/dev/null

domain="$(grep -E '^DOMAIN=' .env | cut -d= -f2- || true)"
echo
"${COMPOSE[@]}" ps
echo
if [ -n "$domain" ] && [ "$domain" != ":80" ]; then
  echo "Live at https://$domain"
else
  echo "Live at http://$(curl -fsS -m 3 http://169.254.169.254/latest/meta-data/public-ipv4 2>/dev/null || echo '<server ip>')"
fi
