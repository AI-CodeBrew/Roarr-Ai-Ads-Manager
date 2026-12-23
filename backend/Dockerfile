# Built from the repo root (fly.toml, docker-compose.yml), so the image can include the sandbox's
# roarr SDK. With SANDBOX_MODE=local (Fly) the agent's code runs in this image's Python and imports
# the SDK from /sandbox/sdk (SDK_PATH in app/sandbox/backend.py). The root .dockerignore decides
# what is sent.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# Runtime dependencies only (tests and linters live in requirements-dev.txt, installed by CI), plus
# the packages sandbox code uses (pandas and co.).
COPY backend/requirements.txt ./
COPY sandbox/requirements.txt /tmp/sandbox-requirements.txt
RUN pip install -r requirements.txt -r /tmp/sandbox-requirements.txt

COPY sandbox/sdk /sandbox/sdk
COPY backend/ .

EXPOSE 8000
# Migrations run on start. One worker: agent runs execute in-process, so a second worker would not
# see the first one's runs. Proxy headers: the app sits behind Caddy (HTTPS) in production.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
