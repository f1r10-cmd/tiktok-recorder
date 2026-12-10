# Product Specification

## 1. Product purpose

TikTokRecorder is a local web-based management interface for an existing TikTok Live recording tool. It is not a new recorder and must not duplicate the existing engine.

The user needs a simple way to create, start, stop, monitor, and organize multiple recording processes.

## 2. Users and deployment

- One primary operator.
- Linux with Docker Compose is the target host.
- Dashboard is usable locally and optionally from the user's LAN.
- No public internet exposure by default.
- No Kubernetes, cloud infrastructure, or paid APIs required.

## 3. Functional scope

### Accounts
- Add, list, edit, enable/disable, and delete account records.
- Normalize usernames by trimming whitespace and removing one leading `@`.
- Reject blank/invalid names and duplicates.
- Only enabled accounts are checked when the operator opts into automatic monitoring.

### Recording jobs
- Create a job for an account.
- Start immediately if admission policy allows; otherwise queue it.
- Stop active jobs.
- Cancel queued jobs.
- Retry eligible failed jobs.
- View status, timestamps, duration, file size, process information, and event history.
- Prevent duplicate active jobs for the same account by default.

### Process management
- Start the existing recorder with verified arguments.
- Capture stdout/stderr continuously.
- Track PID and exit code.
- Stop gracefully when supported; escalate after a configurable timeout.
- Prevent orphan processes and isolate each job's process handles/output path.
- Recover state after backend restart without assuming old processes are alive.

### Resource management
Monitor CPU, available/used RAM, disk free space, active recorder count, and queue length.
Use configurable thresholds and a hard maximum concurrency limit.
Resource pressure blocks new starts; it does not automatically kill active jobs.

### Files
- User-facing completed audio is MP3.
- Use staging and completed directories.
- Validate audio before completion.
- Store metadata in SQLite.
- Support safe download and explicit deletion.
- Prevent path traversal and arbitrary filesystem access.

### Live status
Opt-in backend monitoring uses the public status contract from `check`. OFFLINE means waiting, LIVE queues one automatic job per observed episode, and UNKNOWN never re-arms monitoring. Respect provider rate limits and access restrictions.

## 4. Non-goals

- Implementing a new TikTok resolver/recorder.
- Bypassing access controls, anti-bot protections, or rate limits.
- Random User-Agent rotation.
- Video downloading or video library features unless already inseparable from the existing tool and explicitly required.
- Cloud hosting or remote account credential storage.
- Analytics-heavy dashboard, animations, or decorative UI.

## 5. UI requirements

Keep the UI lightweight, practical, and desktop-first.

Pages:
1. Dashboard: totals, active jobs, queue, CPU/RAM/disk, recent events.
2. Accounts: account table and create/edit/enable/disable/delete/start actions.
3. Recordings: searchable/filterable history, status, duration, file size, download.
4. Recording detail: state/event timeline, sanitized error, process/output information.
5. Settings: engine paths, storage paths, resource thresholds, concurrency, stop timeout, LAN/auth settings.

Use REST for initial/current state and WebSocket for live updates. WebSocket reconnect must recover by fetching REST state; do not rely on event history alone.

## 6. Job states

Use explicit states:
- `QUEUED`
- `RESOLVING` (only if the existing tool exposes a distinct resolution step; otherwise omit)
- `STARTING`
- `RECORDING`
- `STOPPING`
- `FINALIZING`
- `VALIDATING`
- `COMPLETED`
- `FAILED`
- `CANCELLED`
- `INTERRUPTED`

Define legal transitions in one service/state machine. Every meaningful transition creates a `RecordingEvent`.

## 7. Reliability

- A process exit code alone does not prove a valid recording.
- Do not mark complete before output validation.
- Never overwrite output.
- Avoid blocking the async event loop.
- Handle app shutdown and Linux process groups.
- Make recovery decisions explicit and auditable.
