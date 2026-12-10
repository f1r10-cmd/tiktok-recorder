# TikTokRecorder — Management Platform

A Linux-hosted management and automation platform for an **existing** TikTok
Live recorder. It does not record streams itself: it supervises the external
recorder engine, queues and schedules jobs, admits work based on host
resources, persists everything in SQLite, and drives a web dashboard.

## Core rule

The recorder is an external, unmodified dependency
(`tiktool/tiktok-live-recorder`, cloned into `recorder-engine/`). The platform
orchestrates it — process supervision, queueing, resource-aware admission,
persistence, MP3 post-processing and the dashboard.

## Quick start (Docker / Linux)

On any Linux host with Docker Engine 24+ and the Compose v2 plugin, the whole
platform — backend, dashboard **and** the recorder engine (Node.js + FFmpeg) —
runs as one container:

```bash
git submodule update --init --recursive
TR_MONITOR_ENABLED=true docker compose up -d --build     # enable automatic monitoring
docker compose logs -f           # follow the log
docker compose down              # stop (reaps recorder + ffmpeg process groups)
```

Then open `http://127.0.0.1:8787/`. State is kept in `./data` (SQLite),
`./recordings` (MP3 output) and `./logs`. See
[docs/DOCKER.md](docs/DOCKER.md) for configuration, LAN access, reverse-proxy
(HTTPS) setup and troubleshooting.

## Workspace layout

```text
TikTokRecorder/
├── management/        # FastAPI backend (app/, tests/, pyproject.toml)
├── frontend/          # React + TypeScript + Vite dashboard (builds to dist/)
├── recorder-engine/   # External recorder engine — do not modify
│   └── node/dist/cli.js
├── recordings/        # staging/ completed/ failed/ (managed at runtime)
│   ├── staging/
│   └── completed/
├── data/              # SQLite database (management.db)
├── logs/              # backend + application logs, backend.pid
├── docker/            # entrypoint.sh used by the container image
├── docs/              # specification, architecture, operations, status, Docker
├── Dockerfile         # Linux container image (backend + dashboard + engine)
├── docker-compose.yml # one-command Linux deployment
├── .env.example
├── MASTER_PROMPT.md
└── README.md
```

## Automatic live monitoring

Set `TR_MONITOR_ENABLED=true` in .env or in the Compose command.
Only enable accounts you own or have permission to record. Enabled accounts are
checked in the backend using the public status contract from
[f1r10-cmd/check](https://github.com/f1r10-cmd/check/tree/59e5bde1595c358d2d3afdde6a9f3a4a97cb534f).
No second server or database is required. OFFLINE means waiting; LIVE queues a
recording once per observed live episode; UNKNOWN does not imply OFFLINE.
Checks are sequential, spaced by at least five seconds, with 60–120 seconds
between checks per account when capacity permits. HTTP 429 honors Retry-After;
403 pauses checks. The Accounts table shows live monitor status and check times.
Disabling global monitoring does not stop manual recording. Disabling an account
stops future checks, but does not stop an already-running recorder. A short
offline interval missed between checks cannot distinguish two broadcasts.
This branch is based on remote main and retains its MP3 output pipeline.

## Features

- **Accounts**: CRUD, enable/disable, search, bulk import (TXT/CSV), duplicate
  prevention (case-insensitive).
- **Recordings**: start/stop/restart, multiple concurrent jobs, PID and process
  metadata, captured stdout/stderr, exit codes, orphan prevention, output
  validation, restart recovery.
- **Queue & concurrency**: configurable maximum, priorities, cancellation,
  duplicate prevention, SQLite-persisted, race-free job claiming, restart-safe.
- **Resources**: CPU/RAM/disk monitoring with configurable thresholds; blocks
  new admissions under pressure but never kills healthy recordings.
- **Output**: recorder video container → FFmpeg MP3, staging → validate →
  completed tree organised by account and date, download and delete.
- **Dashboard**: overview, resource monitoring, accounts, recordings, queue and
  system status — all from real backend data.
- **Real-time**: WebSocket push with reconnect and polling fallback.

## Documentation

- `docs/PROJECT_SPEC.md` — product requirements and scope.
- `docs/ARCHITECTURE.md` — component boundaries and data flow.
- `docs/RECORDER_ADAPTER.md` — strict rules for using the existing recorder.
- `docs/IMPLEMENTATION_PLAN.md` — execution order.
- `docs/ACCEPTANCE_TESTS.md` — definition of done and verification.
- `docs/DOCKER.md` — Linux/Docker deployment, configuration and troubleshooting.
- `docs/IMPLEMENTATION_STATUS.md` — verified delivery status and report.

## Deployment facts

- Target: Linux with Docker Compose.
- Backend Python dependencies are managed with `uv`.
- Recorder engine is Node.js, invoked through a safe adapter (no shell).
- Database: SQLite. Frontend: React + TypeScript + Vite.
- Final user-facing format: MP3 (converted from the engine's video output).
- The container image bundles FFmpeg and Node.js; no Kubernetes, cloud services
  or paid APIs are required, and the service binds to localhost by default.
