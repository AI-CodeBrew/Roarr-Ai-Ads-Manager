#!/usr/bin/env bash
# First install on a fresh Ubuntu server, interactive: sets up the server, asks for the settings and
# keys (keys are typed hidden and written only to .env, mode 600), then deploys.
#   bash deploy/install.sh
# Safe to run again: it keeps an existing .env unless you say otherwise.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

bash deploy/setup-server.sh

imds() {  # EC2 instance metadata (IMDSv2); empty off EC2
  local t
  t="$(curl -fsS -m 2 -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' 2>/dev/null)" || return 0
  curl -fsS -m 2 -H "X-aws-ec2-metadata-token: $t" "http://169.254.169.254/latest/meta-data/$1" 2>/dev/null || true
}

write_env=yes
pg_password=""
if [ -f .env ]; then
  # Keep the database password: the database volume was created with it.
  pg_password="$(grep -E '^POSTGRES_PASSWORD=' .env | cut -d= -f2- || true)"
  read -rp "A .env already exists. Keep it? [Y/n] " keep
  [[ "${keep:-y}" =~ ^[Nn] ]] || write_env=no
fi

if [ "$write_env" = yes ]; then
  ip="$(imds public-ipv4)"
  region="$(imds placement/region)"
  echo
  echo "Web address. Enter a domain whose DNS A record points at ${ip:-this server} for HTTPS,"
  echo "or leave it empty to start on plain http://${ip:-<server-ip>} (you can add the domain later)."
  read -rp "Domain: " domain
  email=""
  while [ -n "$domain" ] && [ -z "$email" ]; do read -rp "Email for the HTTPS certificate (Let's Encrypt): " email; done

  echo
  echo "API keys. Typing is hidden; press Enter to skip one."
  ask() { local v; read -rsp "$1: " v; echo >&2; printf '%s' "$v"; }
  openai="$(ask OPENAI_API_KEY)"
  anthropic="$(ask ANTHROPIC_API_KEY)"
  gemini="$(ask GEMINI_API_KEY)"
  deepseek="$(ask DEEPSEEK_API_KEY)"
  exa="$(ask EXA_API_KEY)"

  echo
  read -rp "Default chat model [openai:gpt-6-luna]: " model
  model="${model:-openai:gpt-6-luna}"
  read -rp "Director model for images/videos [openai:gpt-6-luna]: " director
  director="${director:-openai:gpt-6-luna}"
  read -rp "S3 bucket for files (empty = keep files on this server): " bucket

  if [ -n "$domain" ]; then
    site="https://$domain"; cookie_secure=true; caddy_domain="$domain"
  else
    site="http://${ip:-localhost}"; cookie_secure=false; caddy_domain=":80"
  fi

  umask 077
  cat > .env <<EOF
# Written by deploy/install.sh on $(date -u +%F). Never commit this file.
DOMAIN=$caddy_domain
ACME_EMAIL=$email
COOKIE_SECURE=$cookie_secure
CORS_ORIGINS=["$site"]

POSTGRES_PASSWORD=${pg_password:-$(openssl rand -hex 24)}

ANTHROPIC_API_KEY=$anthropic
OPENAI_API_KEY=$openai
GEMINI_API_KEY=$gemini
DEEPSEEK_API_KEY=$deepseek
EXA_API_KEY=$exa

MODEL=$model
DIRECTOR_MODEL=$director

S3_BUCKET=$bucket
S3_PREFIX=kluck-v2/
AWS_REGION=$region

SANDBOX_MODE=docker
EOF
  chmod 600 .env
  echo "Saved .env (only your user can read it)."
fi

# The docker group from setup-server.sh applies to new logins; use it now without logging out.
sg docker -c "bash deploy/deploy.sh --no-pull"
