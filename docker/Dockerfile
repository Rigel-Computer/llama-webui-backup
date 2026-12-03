# Base image: pin it to a digest for reproducible builds, e.g.
#   docker pull python:3.12-slim
#   docker inspect --format '{{index .RepoDigests 0}}' python:3.12-slim
# and replace the line below with  FROM python:3.12-slim@sha256:<digest>
FROM python:3.12-slim

# tzdata so backup timestamps follow the TZ variable
RUN apt-get update && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

# watchdog pinned to one version, every download checked against its hash
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

# Unprivileged user. On a Linux host, UID must match the owner of the
# browser folder (see `id -u`); on Docker Desktop it does not matter.
ARG UID=1000
RUN useradd --uid "${UID}" --user-group --no-create-home --shell /usr/sbin/nologin webuibackup \
    && mkdir /backups && chown webuibackup:webuibackup /backups && chmod 700 /backups
# An empty named volume mounted at /backups takes over this owner and mode.

COPY llama_webui_backup.py /app/
USER webuibackup

CMD ["python", "-I", "-u", "/app/llama_webui_backup.py"]
