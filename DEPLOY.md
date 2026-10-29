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

## 2. Server setup (once)

```bash
ssh -i kluck.pem ubuntu@<elastic-ip>
git clone https://github.com/zambeelai/kluck-v2.git && cd kluck-v2
bash deploy/setup-server.sh        # Docker, swap, AWS CLI, firewall, daily backup cron
exit                               # log out and back in so docker works without sudo
```

For a private repo, clone with a GitHub deploy key or a fine-grained token that has read-only access.

## 3. Configure

```bash
cd kluck-v2
cp deploy/.env.production.example .env
nano .env
```

Set at least the following:
- `DOMAIN`, `ACME_EMAIL` and `CORS_ORIGINS`. Before DNS is ready, use `DOMAIN=:80` with `COOKIE_SECURE=false` and open `http://<ip>`.
- `POSTGRES_PASSWORD`: generate one with `openssl rand -hex 24`.
- Your provider keys, `MODEL` and `DIRECTOR_MODEL`.
- `S3_BUCKET` and `AWS_REGION`, if you use S3.

`.env` never leaves the server; git ignores it.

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
