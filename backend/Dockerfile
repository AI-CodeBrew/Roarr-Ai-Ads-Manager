# Built from the repo root (fly.toml), so the image can include the sandbox's roarr SDK. Production
# runs the agent's code in Fly sandbox Machines (SANDBOX_MODE=fly); the SDK and pandas are here for
# SANDBOX_MODE=local, which imports the SDK from /sandbox/sdk (SDK_PATH in app/sandbox/backend.py).
# The root .dockerignore decides what is sent.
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
# see the first one's runs. app/serve.py listens on IPv4 (Fly's proxy and health checks) and IPv6
# (sandbox Machines, over Fly's private network); `uvicorn --host ::` would be IPv6 only.
CMD ["sh", "-c", "alembic upgrade head && exec python -m app.serve"]
