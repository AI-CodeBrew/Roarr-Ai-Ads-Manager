#!/usr/bin/env bash
# One-time setup of a fresh Ubuntu 24.04 server (EC2) for Kluck. Run as the default user (ubuntu):
#   curl -fsSL https://raw.githubusercontent.com/... | bash      (or copy this file and run it)
#   bash deploy/setup-server.sh
# Installs Docker Engine + Compose, adds swap, the AWS CLI (for backups to S3), a daily backup cron,
# and a firewall that allows only SSH and the web. Safe to run again.
set -euo pipefail

if [ "$(id -u)" -eq 0 ]; then SUDO=""; else SUDO="sudo"; fi
USER_NAME="${SUDO_USER:-$(id -un)}"
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "==> Packages"
$SUDO apt-get update -y
$SUDO apt-get install -y ca-certificates curl gnupg git unzip ufw

echo "==> Docker Engine + Compose plugin"
if ! command -v docker >/dev/null 2>&1; then
  $SUDO install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | $SUDO gpg --dearmor --yes -o /etc/apt/keyrings/docker.gpg
  $SUDO chmod a+r /etc/apt/keyrings/docker.gpg
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    | $SUDO tee /etc/apt/sources.list.d/docker.list >/dev/null
  $SUDO apt-get update -y
  $SUDO apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
$SUDO systemctl enable --now docker
$SUDO usermod -aG docker "$USER_NAME"

echo "==> Swap (4 GB): headroom for builds, ffmpeg and sandboxes"
if ! grep -q '^/swapfile ' /proc/swaps; then
  $SUDO fallocate -l 4G /swapfile
  $SUDO chmod 600 /swapfile
  $SUDO mkswap /swapfile
  $SUDO swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | $SUDO tee -a /etc/fstab >/dev/null
fi

echo "==> AWS CLI (backups to S3 use the instance's IAM role)"
if ! command -v aws >/dev/null 2>&1; then
  tmp="$(mktemp -d)"
  arch="$(uname -m)"
  curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-${arch}.zip" -o "$tmp/awscli.zip"
  unzip -q "$tmp/awscli.zip" -d "$tmp"
  $SUDO "$tmp/aws/install" --update
  rm -rf "$tmp"
fi

echo "==> Firewall: SSH, HTTP, HTTPS only (the EC2 security group should match)"
$SUDO ufw allow OpenSSH >/dev/null
$SUDO ufw allow 80/tcp >/dev/null
$SUDO ufw allow 443/tcp >/dev/null
$SUDO ufw allow 443/udp >/dev/null
$SUDO ufw --force enable >/dev/null

echo "==> Daily database backup at 03:15 (server time)"
cron_line="15 3 * * * cd $REPO_DIR && bash deploy/backup.sh >> $REPO_DIR/backups/backup.log 2>&1"
mkdir -p "$REPO_DIR/backups"
# (A fresh server has no crontab yet: `crontab -l` fails then, which is fine.)
existing="$($SUDO crontab -u "$USER_NAME" -l 2>/dev/null | grep -v 'deploy/backup.sh' || true)"
printf '%s\n%s\n' "$existing" "$cron_line" | sed '/^$/d' | $SUDO crontab -u "$USER_NAME" -

echo
echo "Done. Log out and back in (so your user can run docker without sudo), then:"
echo "  cd $REPO_DIR"
echo "  cp deploy/.env.production.example .env && nano .env"
echo "  bash deploy/deploy.sh"
