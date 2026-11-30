# TikTokRecorder — Management Platform

A Windows-hosted management and automation platform for an **existing** TikTok
Live recorder. It does not record streams itself: it supervises the external
recorder engine, queues and schedules jobs, admits work based on host
resources, persists everything in SQLite, and drives a web dashboard.

## Core rule

The recorder is an external, unmodified dependency
(`tiktool/tiktok-live-recorder`, cloned into `recorder-engine/`). The platform
orchestrates it — process supervision, queueing, resource-aware admission,
persistence, MP3 post-processing and the dashboard.

## Quick start (Windows)

```powershell
# one-time setup: verifies tooling, installs deps, builds engine + frontend
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

# run
powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Open
powershell -ExecutionPolicy Bypass -File scripts\stop.ps1
powershell -ExecutionPolicy Bypass -File scripts\health-check.ps1
```

Open the dashboard at `http://127.0.0.1:8787/` (API docs at `/docs`). The
default login is `admin` / `admin` — change it via `TR_ADMIN_PASSWORD` in
`.env` before exposing the app (see `.env.example`).

## Quick start (Docker / Linux)

On any Linux host with Docker Engine 24+ and the Compose v2 plugin, the whole
platform — backend, dashboard **and** the recorder engine (Node.js + FFmpeg) —
runs as one container:

```bash
docker compose up -d --build     # build and start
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
├── scripts/           # setup.ps1, start.ps1, stop.ps1, health-check.ps1
├── docker/            # entrypoint.sh used by the container image
├── docs/              # specification, architecture, operations, status, Docker
├── Dockerfile         # Linux container image (backend + dashboard + engine)
├── docker-compose.yml # one-command Linux deployment
├── .env.example
├── MASTER_PROMPT.md
└── README.md
```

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
- `docs/WINDOWS_OPERATIONS.md` — Windows setup, runtime and LAN guidance.
- `docs/DOCKER.md` — Linux/Docker deployment, configuration and troubleshooting.
- `docs/IMPLEMENTATION_STATUS.md` — verified delivery status and report.

## Deployment facts

- Targets: Windows 10/11 natively, **or** any Linux host via Docker / Compose.
- Backend Python dependencies are managed with `uv`.
- Recorder engine is Node.js, invoked through a safe adapter (no shell).
- Database: SQLite. Frontend: React + TypeScript + Vite.
- Final user-facing format: MP3 (converted from the engine's video output).
- The container image bundles FFmpeg and Node.js; no Kubernetes, cloud services
  or paid APIs are required, and the service binds to localhost by default.
