# Implementation Status & Delivery Report

This document records the verified state of the TikTok Live Recorder
Management Platform as delivered. Everything below was executed on the target
Windows host — no result is projected or assumed.

## 1. Recorder engine (external, unmodified)

| Field | Value |
| --- | --- |
| Repository | `https://github.com/tiktool/tiktok-live-recorder.git` |
| Branch | `main` |
| Commit | `04e28af0d6ac1512cd3a40f3c968bb5a93c3ad44` |
| Subject | `fix: playable MP4 after abrupt stops, clear API key errors, FLV-first input` |
| npm package | `tiktok-live-recorder` v1.0.7 |
| CLI | `node dist/cli.js <username> [--out file] [--quality q] [--container mp4|flv|ts|mkv] [--max sec] [--verbose] [--api-key K]` |
| Exit codes | `0` success, `1` generic failure, `2` not live, `3` ffmpeg missing |
| License | MIT (preserved at `recorder-engine/LICENSE` and `recorder-engine/node/LICENSE`) |

The engine was cloned into `recorder-engine/`, dependencies were installed from
its lockfile, and `dist/cli.js` was built. **It was not rewritten, patched, or
replaced.** The engine produces a *video* container (MP4 by default); the
management backend converts that output to MP3 with FFmpeg.

## 2. Host verification (measured)

| Tool | Version |
| --- | --- |
| Python | 3.12.10 |
| uv | 0.13.10 |
| Node.js | v26.13.1 |
| npm | 11.20.0 |
| FFmpeg | 8.0.1 (full build) |
| FFprobe | 8.0.1 (full build) |

`scripts/health-check.ps1` result:

```text
[ OK ] python, uv, node, npm, ffmpeg, ffprobe
[ OK ] backend venv, recorder CLI, frontend build, recordings dir
Health check passed: 0 problems, 1 warning(s).
```

(The single warning is "backend not running on port 8787", expected when the
platform is stopped.)

## 3. Backend status

| Check | Result |
| --- | --- |
| Test suite (`pytest -q`) | **65 passed** |
| Lint (`ruff check .`) | **All checks passed!** |
| Format (`ruff format --check .`) | **48 files already formatted** |
| Frontend (`npm run build`) | `tsc -b && vite build` succeeds (50 modules, 187.71 kB JS) |
| Runtime `/api/health` | `status=ok` — node, recorder, ffmpeg, ffprobe, database all available |

Test coverage maps to the required areas: account CRUD, duplicate rejection,
bulk import, queue ordering and priority, concurrency limits and admission,
process lifecycle/failure, resource-threshold behaviour, output validation and
MP3 conversion, file-access restrictions (path traversal, safe deletion), API
authentication, restart recovery and persistence (`tests/test_recovery.py`), and
real-time event delivery over WebSocket (`tests/test_realtime.py`).

Stack: FastAPI + Uvicorn, SQLAlchemy 2.0 async + aiosqlite (WAL), Pydantic v2 /
pydantic-settings, psutil. State machine with an audited `RecordingEvent`
trail, atomic SQL job claiming, in-process event bus for WebSocket push,
scrypt password hashing and HMAC session tokens.

## 4. Frontend status

React 18 + TypeScript + Vite dashboard, built to `frontend/dist/`
(`tsc -b && vite build` succeeds). Served by the backend at `/` so a single
process runs the whole platform. Real-time updates over `/ws/events` with
exponential reconnect and a 5-second polling fallback. All data comes from the
live backend; there are no mock metrics or placeholder buttons.

## 5. End-to-end verification performed

Live backend (`scripts/start.ps1`) was exercised against real API endpoints:

- `GET /api/health` → `ok`, all components available.
- `POST /api/auth/login` → token issued; unauthenticated requests rejected with `401`.
- `GET /api/overview`, `/api/host/resources`, `/api/system/summary`, `/api/queue`, `/api/queue/status` → real data.
- Account CRUD: create, duplicate rejected (`409`), search, delete.
- Settings: `GET`/`PATCH /api/settings` read and update persisted values.
- Missing resources return `404`; download of a recording without output returns `404`.
- `GET /` serves the compiled dashboard HTML.
- WebSocket `/ws/events` (authorized) received `connection.ready`,
  `queue.updated`, `resources.updated`; unauthorized connections were rejected.

**Real recorder lifecycle:** an account and recording were created and the
genuine engine was spawned for a non-live username. Observed transition
`STARTING → VALIDATING → FAILED` with `exit_code=2` (not live) and a complete
event trail (`queued, start_requested, started, process_exit, validating,
failed`). This confirms real subprocess spawn, log capture, exit-code
handling, and the failure path.

**Restart recovery:** after `scripts/stop.ps1` + `scripts/start.ps1`, health
returned `ok`, previously stored recordings were intact, and the startup log
was clean.

**Shutdown:** `scripts/stop.ps1` terminates the backend process tree
(`taskkill /PID /T /F`) and removes the PID file. No orphan processes were left.

## 6. Issues found and fixed during final verification

- `scripts/start.ps1` declared a parameter named `$Host`, which collides with
  PowerShell's read-only automatic variable and aborted the script. Renamed to
  `-ListenHost` with an internal `$BindHost`.
- Windows shells/services frequently do not inherit an updated `PATH`, so an
  installed `node` was reported as missing. `app/config.py` now resolves
  `node`/`ffmpeg`/`ffprobe` via `PATH` first and then well-known install
  directories; `scripts/health-check.ps1` applies the same fallback.

## 7. Known limitations

- **Live-status checking** is not implemented as a separate prober: the
  recorder engine itself reports "not live" (exit code `2`) when it runs, which
  is surfaced as a failed recording. No anti-bot evasion is performed.
- **Real successful recordings** require a genuinely live TikTok account and
  (depending on the engine) a TikTools API key configured via `TR_RECORDER_API_KEY`.
  Automated tests cover the full success pipeline through the bundled mock
  recorder; no real TikTok account is used.
- **Frontend testing:** the dashboard is verified by a strict TypeScript
  type-check plus a production Vite build (`npm run build`) and the live
  dashboard/WebSocket smoke check. No browser-level unit-test harness (Vitest +
  DOM) is installed, so UI behaviour is exercised through the API/WebSocket
  integration tests rather than component tests.
- The default credentials are `admin` / `admin` and must be changed via
  `TR_ADMIN_PASSWORD` (and `TR_SECRET_KEY`) before LAN exposure.

## 8. How to run

```powershell
# one-time setup (checks tooling, installs deps, builds engine + frontend)
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

# start / stop / verify
powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -Open
powershell -ExecutionPolicy Bypass -File scripts\stop.ps1
powershell -ExecutionPolicy Bypass -File scripts\health-check.ps1
```

Dashboard: `http://127.0.0.1:8787/` — API docs: `http://127.0.0.1:8787/docs`.

## 9. Linux / Docker deployment

An additional, self-contained deployment path delivers the entire platform —
FastAPI backend, React dashboard **and** the external recorder engine (Node.js +
FFmpeg) — as a single Linux container.

| Artifact | Purpose |
| --- | --- |
| `Dockerfile` | Three-stage build: `recorder-build` (engine CLI), `frontend-build` (Vite), `runtime` (`python:3.12-slim-bookworm` + ffmpeg + nodejs + `tini` + `gosu`) |
| `docker-compose.yml` | One-command startup, `TR_*` configuration, three bind volumes, healthcheck, `stop_grace_period`, log rotation |
| `docker/entrypoint.sh` | Normalises volume ownership to `PUID`/`PGID` and drops privileges via `gosu` |
| `.dockerignore` | Keeps `.env`, `data/`, `logs/`, `recordings/`, `node_modules` and build output out of the image |
| `.gitattributes` | Forces LF line endings for shell/Docker/YAML files so scripts run inside Linux containers |

Key design points:

- The recorder engine is **built from its vendored sources** (`npm ci` +
  `npm run build`) at the recorded commit `04e28af0d6ac1512cd3a40f3c968bb5a93c3ad44`;
  it is not patched or replaced, and its LICENSE/README are copied into the
  image for attribution.
- Python dependencies are installed from `management/uv.lock` with
  `uv sync --frozen --no-install-project --no-dev`.
- `PROJECT_ROOT` resolves to `/app` inside the image, so the recorder entrypoint
  (`/app/recorder-engine/node/dist/cli.js`), workdir
  (`/app/recorder-engine/node`) and frontend dist (`/app/frontend/dist`) match
  the backend defaults — no path overrides are needed beyond the storage
  redirects (`TR_DATA_DIR=/data`, `TR_RECORDINGS_DIR=/recordings`,
  `TR_LOGS_DIR=/logs`).
- The dashboard uses same-origin relative URLs (`/api/...`, `/ws/events` when
  served by the backend), so it works behind the container without extra
  configuration.
- On stop, recorder processes are signalled **as a process group**
  (`start_new_session=True` + `os.killpg`, SIGTERM then SIGKILL), so the
  recorder, its Node.js process and its FFmpeg grandchild are reaped together —
  no orphaned processes or partial writes.

### Verification performed on this host

Docker is **not installed on the Windows development host**, so the image could
not be built here. The Docker deliverables were therefore verified **statically**:

| Check | Result |
| --- | --- |
| `docker-compose.yml` parsed with `yaml.safe_load` | **valid** — service keys, volumes and ports parse correctly |
| Every `COPY` source in `Dockerfile` exists on disk | **17/17 present** (engine sources, frontend, `management` lockfile, licences, entrypoint) |
| `.dockerignore` does not exclude any `COPY` source | confirmed |
| Backend after the POSIX process-group change (`pytest -q`) | **65 passed** |
| Lint / format after the change | **ruff check clean, 48 files formatted** |

The image itself must be built on a Docker-enabled Linux host:

```bash
docker compose up -d --build
curl -fsS http://127.0.0.1:8787/api/health
```

See [DOCKER.md](./DOCKER.md) for the full operator guide.

