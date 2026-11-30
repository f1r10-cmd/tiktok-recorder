# Docker deployment (Linux)

Run the whole platform — management backend, dashboard **and** the external
recorder engine — as a single Linux container.

The Windows-native workflow (`scripts/setup.ps1`, `start.ps1`, …) is unchanged;
Docker is an additional, self-contained deployment path.

---

## 1. What the image contains

| Layer | Origin | Notes |
| --- | --- | --- |
| Recorder engine | `recorder-engine/` (vendored checkout of `tiktool/tiktok-live-recorder`, npm **1.0.7**, commit `04e28af0d6ac1512cd3a40f3c968bb5a93c3ad44`) | built with `npm ci` + `npm run build` in a build stage; **sources are never modified** |
| Dashboard | `frontend/` | `npm ci` + `npm run build` (Vite production build) |
| Backend | `management/` | dependencies installed from `management/uv.lock` with `uv sync --frozen` |
| Runtime tools | `ffmpeg`, `ffprobe`, `nodejs` (Debian bookworm, Node 18) | required because the backend supervises the recorder CLI and converts audio to MP3 |

Base image: `python:3.12-slim-bookworm`. Processes are supervised by `tini`
(PID 1) and run as an unprivileged user (`app`, uid/gid 1000).

---

## 2. Prerequisites

* Linux host (x86_64 or arm64) with Docker Engine 24+ and the Compose v2 plugin
  (`docker compose version`).
* Outbound HTTPS access during the **build** (npm registry, PyPI, GHCR).
* ~1.5 GB of disk for the image plus space for recordings.
* No inbound ports other than the one you publish.

---

## 3. Quick start

```bash
cd TikTokRecorder

# 1. Review the defaults (optional): create a .env next to docker-compose.yml
#    TR_ADMIN_PASSWORD=...            # change before any LAN exposure
#    TR_SECRET_KEY=...
#    TR_HOST_PORT=8787
#    TR_BIND_ADDRESS=127.0.0.1

# 2. Build and start
docker compose up -d --build

# 3. Follow the startup log
docker compose logs -f

# 4. Open the dashboard
#    http://127.0.0.1:8787/        default credentials: admin / admin
```

Verify the stack:

```bash
curl -fsS http://127.0.0.1:8787/api/health | head -c 400
docker compose exec management node --version
docker compose exec management ffmpeg -version | head -n 1
docker compose exec management ls /app/recorder-engine/node/dist
```

Stop / remove:

```bash
docker compose stop        # graceful: reaps recorder + ffmpeg process groups
docker compose down        # stop and remove the container (volumes on disk stay)
```

---

## 4. Volumes (what to back up)

`docker-compose.yml` bind-mounts three directories from the repository root:

| Host path | Container | Contents |
| --- | --- | --- |
| `./data` | `/data` | `management.db` (SQLite + WAL) — accounts, jobs, queue, events, settings |
| `./recordings` | `/recordings` | `staging/`, `completed/<username>/<YYYY-MM-DD>/*.mp3`, `failed/` |
| `./logs` | `/logs` | application log and one process log per recording |

Back up `data/` and `recordings/`; that is the complete state.

Using bind mounts means file ownership inside the container is normalised to the
`PUID`/`PGID` values (default `1000:1000`). To match a different host user:

```bash
PUID=$(id -u) PGID=$(id -g) docker compose up -d
```

Prefer Docker-managed volumes? Replace the three entries with
`volumes: [ "tr-data:/data", "tr-recordings:/recordings", "tr-logs:/logs" ]`
and declare them under a top-level `volumes:` key.

---

## 5. Configuration

Every backend setting uses the `TR_` prefix and can be supplied through
`docker-compose.yml` → `environment`, an `.env` file next to the compose file,
or `docker compose run -e TR_...`. The most relevant ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `TR_ADMIN_PASSWORD` | `admin` | Dashboard password — **change it** |
| `TR_SECRET_KEY` | `change-me-in-env` | HMAC key for session tokens — **change it** |
| `TR_AUTH_ENABLED` | `true` | Disable only for a fully trusted, isolated host |
| `TR_HOST_PORT` | `8787` | Host port to publish |
| `TR_BIND_ADDRESS` | `127.0.0.1` | Host address to publish on (`0.0.0.0` = LAN) |
| `TR_CORS_ORIGINS` | *(empty)* | Comma-separated origins, required for LAN mode |
| `TR_MAX_CONCURRENT_RECORDINGS` | `3` | Hard concurrency limit |
| `TR_CPU_THRESHOLD_PERCENT` / `TR_MEM_THRESHOLD_PERCENT` | `90` | Admission thresholds |
| `TR_MIN_FREE_RAM_MB` / `TR_MIN_FREE_DISK_MB` | `512` / `2048` | Free-resource floors |
| `TR_RECORDER_QUALITY` | `origin` | Recorder quality selector (`origin`, `hd`, …) |
| `TR_RECORDER_CONTAINER` | `mp4` | Container the engine writes before MP3 extraction |
| `TR_RECORDER_API_KEY` | *(empty)* | Optional TikTools key (anonymous resolve is rate limited) |
| `TR_DELETE_SOURCE_AFTER_CONVERSION` | `true` | Keep or drop the staged video after a validated MP3 |
| `PUID` / `PGID` | `1000` / `1000` | Ownership of files written through bind mounts |
| `TZ` | `UTC` | Container timezone for timestamps |

A full list with explanations lives in [`.env.example`](../.env.example).

The in-container HTTP port is fixed at **8787**; change the published host port
with `TR_HOST_PORT` rather than `TR_PORT`.

---

## 6. LAN access

```bash
TR_BIND_ADDRESS=0.0.0.0 TR_CORS_ORIGINS=http://192.168.1.20:8787 docker compose up -d
```

Then browse to `http://<host-ip>:8787/` from another machine. Keep
`TR_AUTH_ENABLED=true` and set a strong `TR_ADMIN_PASSWORD`/`TR_SECRET_KEY`.

## 7. Behind a reverse proxy (HTTPS)

Terminate TLS in nginx/Caddy/Traefik and proxy to `127.0.0.1:8787`. uvicorn is
started with `--proxy-headers`, so `X-Forwarded-*` headers are honoured.
WebSocket upgrades (`/ws/events`) must be forwarded as well.

```nginx
location / {
    proxy_pass         http://127.0.0.1:8787;
    proxy_http_version 1.1;
    proxy_set_header   Upgrade $http_upgrade;
    proxy_set_header   Connection "upgrade";
    proxy_set_header   Host $host;
    proxy_read_timeout 3600s;
}
```

---

## 8. How the image is built

The `Dockerfile` has three stages:

1. `recorder-build` — `node:20-bookworm-slim`; copies only the recorder sources
   (`recorder-engine/strip-comments.mjs`, `recorder-engine/node/{package.json,
   package-lock.json,tsconfig.json,src}`), runs `npm ci` and `npm run build`,
   and asserts that `dist/cli.js` exists. The engine is treated as a read-only
   external dependency: nothing in it is patched.
2. `frontend-build` — `node:20-bookworm-slim`; `npm ci` + `npm run build` for
   the dashboard, asserting `dist/index.html`.
3. `runtime` — `python:3.12-slim-bookworm` + `ffmpeg` + `nodejs`; installs the
   locked Python dependencies with `uv`, copies the two build outputs, creates
   the unprivileged user and the `/data`, `/recordings`, `/logs` mount points.

`.dockerignore` keeps `.env`, `data/`, `logs/`, `recordings/`, `node_modules`
and build output out of the build context (and therefore out of the image).

### Updating the recorder engine

The engine is built from the vendored checkout, so the image always ships the
exact commit recorded in the project documentation:

```bash
git -C recorder-engine fetch --all
git -C recorder-engine checkout <commit-or-tag>
docker compose up -d --build
```

### Build arguments

```bash
docker compose build --build-arg NODE_VERSION=22 --build-arg PYTHON_VERSION=3.13
```

---

## 9. Runtime behaviour notes

* **Process supervision** — recorder processes are started in their own POSIX
  process group; on stop the whole group (recorder + `node` + `ffmpeg`)
  receives `SIGTERM`, then `SIGKILL`. `docker compose stop` therefore leaves no
  orphaned processes behind.
* **Restart recovery** — the SQLite state lives in `/data`. After
  `docker compose restart` the backend reconciles jobs that were active when it
  stopped: a valid staged file is finalised into MP3, anything else is marked
  `INTERRUPTED`.
* **Resource metrics** — the backend reads CPU, memory and disk through
  `psutil`, i.e. **host-level** values (containers share the host kernel). If
  you apply Docker CPU/memory limits, keep the admission thresholds slightly
  below what you want the container to consume, or set
  `TR_MAX_CONCURRENT_RECORDINGS` conservatively.
* **Disk** is measured on `/recordings`, so `TR_MIN_FREE_DISK_MB` protects the
  volume that actually fills up.
* **No Docker-in-Docker / no privileged mode** is required.

---

## 10. Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `health` reports `degraded`, `node` unavailable | Node is missing from the image — rebuild without `--no-cache` skips; check `docker compose exec management node --version` |
| `ffmpeg` unavailable | Same as above; `ffmpeg -version` must succeed inside the container |
| Dashboard reachable but no live updates | A reverse proxy is not forwarding the WebSocket upgrade for `/ws/events` |
| `Permission denied` writing recordings | Bind-mount ownership — start with `PUID=$(id -u) PGID=$(id -g)` |
| Recording fails with "not live" (exit 2) | The account is genuinely offline; this is the engine's reported state, not an error in the platform |
| Image build fails on `uv sync --frozen` | `management/uv.lock` is out of date; run `uv lock` locally and rebuild |
| Container exits immediately | `docker compose logs management` — usually a bad `TR_*` value or a missing volume mount |

---

## 11. Related documentation

* [`WINDOWS_OPERATIONS.md`](./WINDOWS_OPERATIONS.md) — native Windows deployment
* [`ARCHITECTURE.md`](./ARCHITECTURE.md) — components and data flow
* [`RECORDER_ADAPTER.md`](./RECORDER_ADAPTER.md) — the verified recorder CLI contract
* [`IMPLEMENTATION_STATUS.md`](./IMPLEMENTATION_STATUS.md) — verified status and test evidence
