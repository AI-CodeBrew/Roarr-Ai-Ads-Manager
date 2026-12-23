# Image for the agent's code sandbox. The backend builds it automatically, tagged with a
# hash of this folder, so any change here triggers a rebuild on the next run.
FROM python:3.12-slim

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && useradd --create-home --uid 1000 agent \
 && mkdir -p /workspace && chown agent:agent /workspace

COPY sdk/roarr /opt/roarr/roarr
# COPY keeps file modes from the checkout (often 0600); the sandbox user must be able to read them.
RUN chmod -R a+rX /opt/roarr
ENV PYTHONPATH=/opt/roarr PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp

USER agent
WORKDIR /workspace
CMD ["sleep", "infinity"]
