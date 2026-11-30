# Implementation Plan

Execute these phases in order, without waiting for user approval between phases.

## Phase 0 — Workspace and source audit
- Inspect actual workspace and existing backend.
- Inspect recorder engine source and prove its CLI/API behavior.
- Preserve working code and tests.
- Record findings and gaps in `docs/IMPLEMENTATION_STATUS.md`.

## Phase 1 — Backend consolidation
- Verify FastAPI app factory, settings, async DB, models, lifespan.
- Ensure Windows-safe paths and configuration.
- Add migrations if schema evolution is required.
- Keep existing tests passing.

## Phase 2 — Account management
- CRUD API and service.
- Username normalization and uniqueness.
- Correct 404/409/422 behavior.
- Unit/API tests.

## Phase 3 — Recorder adapter
- Implement only the verified existing recorder interface.
- Configurable Node executable and entrypoint.
- Safe subprocess invocation and output capture.
- Mock-process tests.

## Phase 4 — Process manager
- Per-job process handles.
- Concurrent stdout/stderr draining.
- Graceful stop and Windows process-tree escalation.
- Startup/shutdown cleanup.
- Failure and orphan-process tests.

## Phase 5 — Recording lifecycle and job manager
- Central state machine and valid transitions.
- Persist transitions and events.
- Queue, cancellation, retry, duplicate prevention.
- Scheduler must avoid double-claiming jobs.
- Tests for concurrency and transitions.

## Phase 6 — Resource manager
- CPU, RAM, disk and active process monitoring.
- Configurable thresholds and hard cap.
- Conservative admission decisions.
- Queue new work when resource constrained; never kill healthy active jobs.
- Tests using mocked resource measurements.

## Phase 7 — Files and recording API
- Staging/completed directories.
- Unique filenames and safe path handling.
- MP3 conversion only when required and supported.
- Audio validation, metadata, download.
- Recording list/detail/events/start/stop/cancel/retry APIs.

## Phase 8 — Realtime events
- WebSocket authentication.
- Structured event envelope.
- Client reconnect and REST state refresh.
- Tests for event publication.

## Phase 9 — Security
- Single-operator authentication suitable for LAN.
- Secure password hashing.
- Session/token protection and WebSocket auth.
- Path traversal protection.
- Localhost default binding.
- Safe CORS and host configuration.
- Sanitized logs and errors.

## Phase 10 — Frontend
- React + TypeScript + Vite.
- Dashboard, Accounts, Recordings, Detail, Settings.
- REST data fetching and WebSocket updates.
- Loading, empty, validation, and error states.
- Simple desktop-first UI.

## Phase 11 — Windows operations
- `setup.ps1`, `start.ps1`, optional `stop.ps1`.
- `uv sync`, frontend dependency installation/build.
- Node and FFmpeg path validation.
- Clear startup diagnostics.
- LAN setup instructions and firewall guidance.

## Phase 12 — Verification and delivery
- Backend tests, Ruff, formatting.
- Frontend tests/build.
- Mock recorder integration suite.
- Windows-specific process/path checks.
- Real recorder smoke test only if explicitly available and authorized.
- Update final documentation and status report.

## Priority

Reliability and correct process supervision are more important than visual polish. Do not add unnecessary charts, animation, plugins, cloud features, or complex abstractions.
