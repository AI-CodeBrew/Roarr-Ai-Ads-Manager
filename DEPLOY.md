# Deploying Kluck to AWS (one EC2 instance)

Everything runs on one server with Docker Compose (`docker-compose.prod.yml`):

| Container         | What it does                                                                 |
|-------------------|------------------------------------------------------------------------------|
| `web`             | Caddy: serves the React app, proxies `/api` to the backend, HTTPS via Let's Encrypt |
| `backend`         | FastAPI + the agent (one worker; runs migrations on start)                   |
| `postgres`        | Database (Docker volume `pgdata`)                                            |
| `redis`           | Run events and streams (volume `redisdata`)                                  |
| `sandbox-gateway` | The only way out for the per-conversation code sandboxes                     |

Only ports 80 and 443 are public. Postgres, Redis and the backend are on the private Compose network.

## 1. AWS setup (once)

1. **EC2 instance**
   - Ubuntu Server 24.04 LTS, **t3.large** (2 vCPU, 8 GB). t3.medium works for light use.
   - 50 GB gp3 disk.
2. **Elastic IP**: allocate one and associate it with the instance, so the address survives restarts.
3. **Security group** (inbound rules):
   - 22/tcp from **your IP only**
   - 80/tcp from anywhere
   - 443/tcp from anywhere
   - 443/udp from anywhere (HTTP/3, optional)
4. **Files on S3** (recommended):
   - Create a bucket, e.g. `kluck-media`, in the instance's region, with Block Public Access on.
   - Create an IAM role for EC2 with this policy, and attach it to the instance (Actions → Security → Modify IAM role). No access keys go in `.env`.
     ```json
     {"Version": "2012-10-17", "Statement": [
       {"Effect": "Allow", "Action": ["s3:GetObject", "s3:PutObject", "s3:DeleteObject"],
        "Resource": "arn:aws:s3:::kluck-media/*"},
       {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::kluck-media"}]}
     ```
   - Without S3, files stay in the `media` Docker volume on the server, and `backup.sh` backs them up.
5. **Domain** (for HTTPS): add a DNS **A record**, e.g. `app.yourdomain.com` → the Elastic IP.

## 2. Install (once)

### From your computer, without GitHub access on the server (recommended)

From the project folder, with the instance's key file:

```bash
bash deploy/ship.sh ubuntu@<elastic-ip> path/to/key.pem
```

`ship.sh` copies the code over SSH (never `.env`, keys or local data). The first run then runs the installer described below; later runs update and redeploy. You can set the defaults once with `KLUCK_SERVER` and `KLUCK_KEY`.

### Or clone on the server with a deploy key


Open a shell on the server: EC2 console → the instance → **Connect** → **EC2 Instance Connect**, or
`ssh -i kluck.pem ubuntu@<elastic-ip>`.

Give the server read access to the repo with a deploy key:

```bash
ssh-keygen -t ed25519 -N "" -q -f ~/.ssh/kluck_deploy -C kluck-ec2 && cat ~/.ssh/kluck_deploy.pub
```

Add the printed key at GitHub → kluck-v2 → Settings → **Deploy keys** → Add deploy key (read-only). Then:

```bash
GIT_SSH_COMMAND="ssh -i ~/.ssh/kluck_deploy -o StrictHostKeyChecking=accept-new" \
  git clone git@github.com:zambeelai/kluck-v2.git && cd kluck-v2 && \
  git config core.sshCommand "ssh -i ~/.ssh/kluck_deploy" && bash deploy/install.sh
```

`install.sh` does the following:
1. Sets up the server with `setup-server.sh`: Docker, 4 GB swap, the AWS CLI, a firewall, and a daily backup cron.
2. Asks for the domain and the API keys. Keys are typed hidden.
3. Writes `.env` (readable only by you; git ignores it) with a generated database password.
4. Deploys.

## 3. Settings

All settings are in `.env` on the server. `deploy/.env.production.example` documents each one. To change one, run `nano .env`, then `bash deploy/deploy.sh --no-pull`.

To add a domain later:
1. Point its A record at the server.
2. In `.env`, set `DOMAIN=app.yourdomain.com`, `ACME_EMAIL=you@…`, `COOKIE_SECURE=true` and `CORS_ORIGINS=["https://app.yourdomain.com"]`.
3. Redeploy.

## 4. Deploy and update

```bash
bash deploy/deploy.sh              # pull, build, restart, wait for health, prebuild the sandbox image
```

To ship a new version, run the same command again. A restart ends any agent run in progress, so deploy at a quiet moment.

## Day to day

```bash
docker compose -f docker-compose.prod.yml ps                    # status
docker compose -f docker-compose.prod.yml logs -f backend       # logs
bash deploy/backup.sh                                           # backup now (also daily at 03:15)
```

To restore a database backup:

```bash
gunzip -c backups/db-YYYYMMDD-HHMMSS.sql.gz | \
  docker compose -f docker-compose.prod.yml exec -T postgres psql -U kluck kluck
```
