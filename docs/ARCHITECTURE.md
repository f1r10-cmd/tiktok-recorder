# Architecture

## 1. High-level components

```text
Browser (React + TypeScript)
        |
        | REST + WebSocket
        v
FastAPI Management Backend
  ├── Account Service
  ├── Live Monitor (opt-in)
  ├── Recording Service / State Machine
  ├── Job Manager / Queue
  ├── Resource Manager
  ├── Process Manager
  ├── Recorder Adapter
  ├── File Service / Validator
  ├── Recovery Service
  └── SQLite (SQLAlchemy async)
        |
        | safe subprocess invocation
        v
Existing Node.js Recorder Engine
        |
        v
Staging audio -> validate/convert if required -> completed MP3
```

## 2. Component boundaries

- **Frontend:** presentation and user actions only. It does not start OS processes.
- **FastAPI routes:** authentication, validation, service invocation, response serialization.
- **Account Service:** account CRUD and username normalization.
- **Live Monitor:** checks enabled accounts sequentially, queues on LIVE, re-arms on OFFLINE, respects provider errors and rate limits. The SQLite live latch prevents repeating an already observed live episode.
- **Recording Service:** job creation, lifecycle transitions, retry/cancel rules.
- **Job Manager:** queue and admission scheduling.
- **Resource Manager:** resource measurements and start/hold decisions.
- **Process Manager:** child process lifecycle, output draining, PID/exit handling, shutdown cleanup.
- **Recorder Adapter:** translates a recording request into the exact verified interface of the supplied Node.js tool.
- **File Service:** staging, validation, metadata, safe download/deletion.
- **Recovery Service:** reconciles persisted active jobs with actual processes and output files on startup.
- **Database:** durable account/job/event/settings metadata.

## 3. Runtime flow

1. User submits a recording request or the live monitor observes a new LIVE episode.
2. Backend validates account and checks for duplicate active jobs.
3. Recording row and `QUEUED` event are persisted.
4. Job Manager asks Resource Manager whether a new process may start.
5. If allowed, state advances to `STARTING`; adapter builds a verified argument list.
6. Process Manager starts the Node.js recorder without a shell and drains stdout/stderr.
7. On verified recording activity, state becomes `RECORDING`.
8. User stop or natural process exit triggers finalization.
9. File Service checks output existence, size, audio stream, and duration.
10. If necessary and supported, FFmpeg converts to MP3 in staging.
11. Validated output is atomically moved to a unique completed path.
12. Recording becomes `COMPLETED`; otherwise `FAILED` with a sanitized reason.

## 4. Queue and resource admission

- Use an asyncio-safe queue or persisted queued jobs with a scheduler loop.
- The database is the source of truth for job status; in-memory queue state is rebuildable.
- A configurable hard concurrency cap always applies.
- Resource admission checks CPU, available RAM, free disk, and active process count.
- Use conservative thresholds and avoid reacting to one noisy sample; use a short rolling average or consecutive samples.
- When pressure is high, stop admitting new jobs. Do not kill existing healthy recordings.
- When resources recover, scheduler may resume queued work.
- Ensure only one scheduler claims a job at a time.

## 5. Database entities

### Account
`id`, `username` (unique), `enabled`, `created_at`, `updated_at`.

### Recording
`id`, `account_id`, `status`, `started_at`, `ended_at`, `duration_seconds`, `output_path`, `file_size`, `process_id`, `exit_code`, `error_message`, `created_at`, `updated_at`.

Add fields only when useful and document them. Do not persist secrets or unnecessary stream URLs.

### RecordingEvent
`id`, `recording_id`, `event_type`, `message`, `created_at`.

### Settings
Prefer validated application settings from environment/config file. Persist only settings that must be editable through the UI. Protect secrets; do not store plaintext passwords.

## 6. API contract

Suggested endpoints; preserve existing route conventions where already implemented.

- `GET /api/health`
- `GET /api/host/resources`
- `GET /api/accounts`
- `POST /api/accounts`
- `GET /api/accounts/{id}`
- `PATCH /api/accounts/{id}`
- `DELETE /api/accounts/{id}`
- `GET /api/recordings`
- `POST /api/recordings`
- `GET /api/recordings/{id}`
- `POST /api/recordings/{id}/start`
- `POST /api/recordings/{id}/stop`
- `POST /api/recordings/{id}/cancel`
- `POST /api/recordings/{id}/retry`
- `GET /api/recordings/{id}/events`
- `GET /api/recordings/{id}/download`
- `GET /api/settings`
- `PATCH /api/settings`
- `WS /ws/events`

Use pagination and filters. Return consistent error schemas. Never expose internal stack traces or unrestricted filesystem paths.

## 7. WebSocket event envelope

Use a consistent envelope such as:

```json
{
  "type": "recording.started",
  "timestamp": "2026-01-01T12:00:00Z",
  "recording_id": "recording-id",
  "data": {}
}
```

Events may include `recording.created`, `recording.queued`, `recording.started`, `recording.stopped`, `recording.completed`, `recording.failed`, `recording.progress`, `resources.updated`, and `queue.updated`.

WebSocket is a live notification channel, not durable storage. Persist meaningful job events in SQLite.

## 8. Failure boundaries

- Engine unavailable: show a clear configuration error; keep jobs recoverable.
- Child process fails: record exit details, validate any partial output, mark failed/interrupted.
- Backend restarts: reconcile process and output state; never assume PID alone proves identity.
- Disk low: prevent new jobs; do not delete user files automatically.
- WebSocket disconnect: client reconnects and reloads REST state.
- Database busy: use bounded retry where safe; do not silently drop state changes.
