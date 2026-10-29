FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

# Runtime dependencies only (tests and linters live in requirements-dev.txt, installed by CI).
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY . .

EXPOSE 8000
# Migrations run on start. One worker: agent runs execute in-process, so a second worker would not
# see the first one's runs. Proxy headers: the app sits behind Caddy (HTTPS) in production.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*'"]
