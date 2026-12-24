# Image for the agent's code sandbox: one Fly Machine per conversation
# (backend/app/sandbox/fly_sandbox.py). Built on Fly's builders and pushed by
# scripts/deploy-sandbox.sh, so no local Docker is needed.
FROM python:3.12-slim

# iptables: init.sh's firewall.
RUN apt-get update \
 && apt-get install -y --no-install-recommends iptables \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && useradd --create-home --uid 1000 agent \
 && mkdir -p /workspace && chown agent:agent /workspace

COPY sdk/roarr /opt/roarr/roarr
# COPY keeps file modes from the checkout (often 0600); the sandbox user must be able to read them.
RUN chmod -R a+rX /opt/roarr
ENV PYTHONPATH=/opt/roarr PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp

# The boot script and the per-command proxy rule run as root (the firewall); the agent's commands
# run as `agent`, who can't run them. sed: a Windows checkout can give the scripts CRLF line
# endings, which break their shebang.
COPY init.sh /usr/local/bin/sandbox-init
COPY allow-proxy.sh /usr/local/bin/sandbox-allow-proxy
RUN sed -i 's/\r$//' /usr/local/bin/sandbox-init /usr/local/bin/sandbox-allow-proxy \
 && chmod 0700 /usr/local/bin/sandbox-init /usr/local/bin/sandbox-allow-proxy
WORKDIR /workspace
CMD ["/usr/local/bin/sandbox-init"]
