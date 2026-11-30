# Acceptance Tests and Definition of Done

Trae must report actual commands and outcomes. Do not claim unrun tests passed.

> This file is the acceptance *checklist* (what must hold). The verified,
> executed evidence for each gate is recorded in
> [`IMPLEMENTATION_STATUS.md`](./IMPLEMENTATION_STATUS.md). Backend gates
> (A–E, G process/security items, H) are covered by the automated suite in
> `management/tests/`; frontend items are verified by `tsc -b && vite build`
> plus the live dashboard/WebSocket smoke check described there.

## A. Backend and database
- [ ] Backend starts on Windows.
- [ ] Health endpoint returns 200.
- [ ] Resource endpoint returns CPU/RAM/disk metrics.
- [ ] Database initializes and persists across restart.
- [ ] Account CRUD works.
- [ ] Duplicate usernames return 409.
- [ ] Missing records return 404.
- [ ] Account deletion is blocked when recordings exist, unless explicit cascade policy is designed and tested.
- [ ] UTC timestamps are consistent.

## B. Existing recorder adapter
- [ ] Engine path and Node executable are validated.
- [ ] Adapter uses verified supported arguments/API.
- [ ] No `shell=True` or user-controlled shell interpolation.
- [ ] stdout/stderr are continuously drained.
- [ ] PID and exit code are tracked.
- [ ] Missing engine produces a useful error.
- [ ] Mock process start/stop/failure tests pass.
- [ ] Original recorder source remains unchanged.

## C. Job lifecycle and queue
- [ ] New job is persisted.
- [ ] Job queues when resource admission is denied.
- [ ] Eligible job starts through existing engine.
- [ ] Invalid state transitions are rejected.
- [ ] Queued job can be cancelled.
- [ ] Active job can be stopped.
- [ ] Failed job can be retried safely.
- [ ] Duplicate active job prevention works.
- [ ] One job's stop/failure does not affect another.

## D. Resource management
- [ ] CPU, RAM, disk and active process count are visible.
- [ ] Hard concurrency cap works.
- [ ] Resource thresholds block new jobs.
- [ ] Existing active recordings are not killed due to resource pressure.
- [ ] Scheduler resumes when capacity returns.

## E. Files
- [ ] Output paths are unique.
- [ ] Existing files are never overwritten.
- [ ] MP3 output is validated, not inferred from extension.
- [ ] Empty/invalid output is not marked completed.
- [ ] Download works only for authorized completed recordings.
- [ ] Path traversal attempts are rejected.
- [ ] Metadata matches the actual output file.

## F. Frontend
- [ ] Dashboard renders.
- [ ] Account create/edit/enable/disable/delete works.
- [ ] Recording start/stop/cancel/retry works.
- [ ] Queue and active states are visible.
- [ ] Recording history and details render.
- [ ] MP3 download works.
- [ ] WebSocket updates arrive.
- [ ] After reconnect, client refreshes current REST state.
- [ ] Errors and empty states are usable.

## G. Security and Windows
- [ ] Authentication protects management APIs.
- [ ] WebSocket access is authenticated.
- [ ] Passwords are hashed.
- [ ] Default bind is localhost.
- [ ] LAN mode is opt-in and documented.
- [ ] Firewall instructions are provided.
- [ ] Windows process-tree cleanup is tested or limitation documented.
- [ ] Setup and start scripts work on Windows PowerShell.

## H. Quality gates
- [ ] `uv run pytest` passes.
- [ ] `uv run ruff check .` passes.
- [ ] `uv run ruff format --check .` passes.
- [ ] Frontend tests pass if configured.
- [ ] `npm run build` passes.
- [ ] Mock recorder integration tests pass.
- [ ] No core feature is left as a placeholder.
- [ ] Known limitations are explicit.

## I. Linux / Docker deployment
- [ ] `Dockerfile` builds all three stages (engine, dashboard, runtime).
- [ ] `docker-compose.yml` is valid YAML and starts the service with
      `docker compose up -d --build`.
- [ ] Container `/api/health` returns `ok` (node, recorder, ffmpeg, ffprobe, db).
- [ ] Dashboard is served from `/` inside the container.
- [ ] `ffmpeg -version` and `node --version` succeed inside the container.
- [ ] State persists across `docker compose restart` (SQLite in `/data`,
      MP3s in `/recordings`).
- [ ] `docker compose stop` reaps the recorder **and** its ffmpeg child process
      group (no orphans).
- [ ] Every `COPY` source exists and none is excluded by `.dockerignore`.

> Static gates (YAML validity, `COPY` source existence, `.dockerignore`) are
> checked on any host. The build/run gates require a Docker-enabled Linux host;
> their static-verification status is recorded in
> [`IMPLEMENTATION_STATUS.md`](./IMPLEMENTATION_STATUS.md) §9.

## Final acceptance

The project is accepted only when a user can add an account, create a recording job from the dashboard, have it queued or started according to resource availability, observe and stop the process, and access a validated completed MP3 file — using the supplied existing recorder engine.
