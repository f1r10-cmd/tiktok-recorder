# syntax=docker/dockerfile:1
#
# TikTok Live Recorder Management Platform - Linux container image.
#
# The image bundles three things, each built in its own stage:
#   1. the EXTERNAL recorder engine (tiktok-live-recorder, Node.js) - built from
#      the read-only sources under recorder-engine/, never modified;
#   2. the React dashboard (Vite production build);
#   3. the management backend (FastAPI) plus FFmpeg and Node.js, which are
#      required at runtime because the backend supervises the recorder CLI.
#
# The container is stateless: mount /data, /recordings and /logs to persist the
# SQLite database, the MP3 output and the logs.

ARG NODE_VERSION=20
ARG PYTHON_VERSION=3.12
ARG UV_IMAGE=ghcr.io/astral-sh/uv:latest

###############################################################################
# Stage 1 - build the external recorder engine (read-only external dependency)
###############################################################################
FROM node:${NODE_VERSION}-bookworm-slim AS recorder-build
WORKDIR /src

# Only the sources needed to build the CLI are copied. The engine's own
# LICENSE/README are added to the runtime image for attribution.
COPY recorder-engine/strip-comments.mjs ./recorder-engine/strip-comments.mjs
COPY recorder-engine/node/package.json recorder-engine/node/package-lock.json ./recorder-engine/node/
COPY recorder-engine/node/tsconfig.json ./recorder-engine/node/
COPY recorder-engine/node/src ./recorder-engine/node/src

RUN cd recorder-engine/node \
 && npm ci --no-audit --no-fund \
 && npm run build \
 && test -f dist/cli.js

###############################################################################
# Stage 2 - build the React dashboard
###############################################################################
FROM node:${NODE_VERSION}-bookworm-slim AS frontend-build
WORKDIR /src/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./
RUN npm run build \
 && test -f dist/index.html

###############################################################################
# uv provider - the binary is copied into the runtime stage.
# Declared as a named stage because BuildKit does not allow variable expansion
# in "COPY --from=<image>".
###############################################################################
FROM ${UV_IMAGE} AS uv

###############################################################################
# Stage 3 - runtime image
###############################################################################
FROM python:${PYTHON_VERSION}-slim-bookworm AS runtime

LABEL org.opencontainers.image.title="TikTok Live Recorder Management" \
      org.opencontainers.image.description="Management, queueing and monitoring platform for the external tiktok-live-recorder engine." \
      org.opencontainers.image.source="https://github.com/tiktool/tiktok-live-recorder" \
      org.opencontainers.image.licenses="MIT"

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    NODE_NO_WARNINGS=1 \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    TZ=UTC

# ffmpeg/ffprobe : audio extraction, probing and the recorder's own muxing
# nodejs         : runs the external recorder CLI (engines: node >=18)
# tini           : PID 1 that reaps zombies and forwards signals
# gosu           : drops privileges after fixing volume ownership
# curl           : container healthcheck
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates \
      curl \
      ffmpeg \
      gosu \
      nodejs \
      passwd \
      tini \
 && rm -rf /var/lib/apt/lists/* \
 && node --version \
 && ffmpeg -version | head -n 1

# --- Python dependencies, installed from the workspace lockfile -------------
COPY --from=uv /uv /uvx /usr/local/bin/

WORKDIR /app/management
COPY management/pyproject.toml management/uv.lock ./
# --no-dev: pytest/ruff are development-only; keep them out of the runtime image.
RUN uv sync --frozen --no-install-project --no-dev

# --- Application source -----------------------------------------------------
COPY management/ ./

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH=/app/management

# --- External recorder engine (built in stage 1) + licence/attribution ------
COPY --from=recorder-build /src/recorder-engine/node/dist /app/recorder-engine/node/dist
COPY recorder-engine/node/package.json /app/recorder-engine/node/package.json
COPY recorder-engine/LICENSE /app/recorder-engine/LICENSE
COPY recorder-engine/node/LICENSE /app/recorder-engine/node/LICENSE
COPY recorder-engine/node/README.md /app/recorder-engine/node/README.md

# --- Dashboard (built in stage 2) ------------------------------------------
COPY --from=frontend-build /src/frontend/dist /app/frontend/dist

# --- Runtime user, entrypoint and writable volume mount points --------------
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh

# Normalise CRLF -> LF (the workspace is Windows-first) and make it executable.
RUN sed -i 's/\r$//' /usr/local/bin/entrypoint.sh \
 && chmod +x /usr/local/bin/entrypoint.sh \
 && groupadd --gid 1000 app \
 && useradd --uid 1000 --gid 1000 --create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data \
             /recordings/staging /recordings/completed /recordings/failed \
             /logs \
 && chown -R app:app /data /recordings /logs /opt/venv \
 && chmod -R a+rX /app

# Container-internal HTTP settings. The published host address/port are chosen
# in docker-compose.yml; the in-container port stays 8787.
ENV TR_HOST=0.0.0.0 \
    TR_PORT=8787 \
    TR_DATA_DIR=/data \
    TR_RECORDINGS_DIR=/recordings \
    TR_LOGS_DIR=/logs \
    TR_FRONTEND_DIST=/app/frontend/dist

EXPOSE 8787

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS "http://127.0.0.1:${TR_PORT}/api/health" >/dev/null || exit 1

# tini -> entrypoint (fixes volume ownership, drops privileges) -> uvicorn.
# Every child recorder/ffmpeg process is started in its own process group so a
# container stop reaps the whole tree and never leaves orphans behind.
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8787", "--proxy-headers", "--forwarded-allow-ips", "*"]
