#!/usr/bin/env bash
# Back up the database (and, when files aren't on S3, the media volume). Run daily by cron (set up by
# setup-server.sh), or by hand: bash deploy/backup.sh
# Keeps 14 days locally in backups/ and copies each backup to S3 when S3_BUCKET is set in .env
# (using the instance's IAM role).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

COMPOSE=(docker compose -f docker-compose.prod.yml)
stamp="$(date -u +%Y%m%d-%H%M%S)"
mkdir -p backups

env_value() { grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- ; }
bucket="$(env_value S3_BUCKET)"
prefix="$(env_value S3_PREFIX)"
prefix="${prefix:-kluck-v2/}"

db="backups/db-$stamp.sql.gz"
"${COMPOSE[@]}" exec -T postgres pg_dump -U kluck --no-owner kluck | gzip > "$db"
echo "$(date -u +%FT%TZ) database -> $db ($(du -h "$db" | cut -f1))"

if [ -z "$bucket" ]; then
  media="backups/media-$stamp.tgz"
  docker run --rm -v kluck_media:/data/media:ro -v "$PWD/backups:/out" alpine \
    tar czf "/out/$(basename "$media")" -C /data media
  echo "$(date -u +%FT%TZ) media -> $media ($(du -h "$media" | cut -f1))"
fi

if [ -n "$bucket" ] && command -v aws >/dev/null 2>&1; then
  aws s3 cp --only-show-errors "$db" "s3://$bucket/${prefix}backups/$(basename "$db")"
  echo "$(date -u +%FT%TZ) copied to s3://$bucket/${prefix}backups/"
fi

find backups -name 'db-*.sql.gz' -mtime +14 -delete
find backups -name 'media-*.tgz' -mtime +14 -delete
