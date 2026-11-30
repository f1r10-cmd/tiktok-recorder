# TRAE MASTER IMPLEMENTATION PROMPT

You are the implementation engineer. Complete the TikTokRecorder management application in this workspace. Read `README.md` and every document in `docs/` before changing code. Treat those documents as the project's source of truth.

## Mission

Deliver a working Windows 10/11 application that manages recordings by controlling the **existing recorder project** supplied in `recorder-engine/`.

**Do not write a new TikTok recorder. Do not reimplement the existing tool's TikTok resolution, connection, or recording functionality.** Build only the management/orchestration layer around the existing tool.

## Mandatory first action: inspect, then implement

1. Inspect the complete workspace, including `management/`, `recorder-engine/`, and existing frontend files.
2. Read the recorder README, package manifest, CLI help, and relevant source files. Verify the exact supported invocation, output behavior, stop behavior, and exit codes. Never invent CLI flags or capabilities.
3. Inspect the existing backend, its tests, `pyproject.toml`, and `uv.lock`. Preserve working code and tests.
4. Write a short `docs/IMPLEMENTATION_STATUS.md` containing verified facts, gaps, and the exact integration interface you discovered.
5. Continue implementation immediately. Do not stop after an audit, plan, or status document. Do not ask for phase-by-phase approval.

If `recorder-engine/` is absent or incomplete, do not fabricate its behavior. Complete independent management features and clearly identify the one missing input needed for a real integration. Do not replace the tool with a homemade recorder.

## Product requirements

Implement the complete system described in:
- `docs/PROJECT_SPEC.md`
- `docs/ARCHITECTURE.md`
- `docs/RECORDER_ADAPTER.md`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/ACCEPTANCE_TESTS.md`
- `docs/WINDOWS_OPERATIONS.md`

Key user workflows:
1. Open the dashboard in a browser on the Windows host or an authorized LAN device.
2. Add/edit/enable/disable TikTok account usernames as management records.
3. Start a recording for an account.
4. See whether it is queued, starting, recording, stopping, finalizing, completed, failed, or interrupted.
5. Stop an active recording or cancel a queued one.
6. Retry a failed job.
7. View resource use, active process count, queue size, logs/events, and recording history.
8. Download completed MP3 files.
9. Configure paths and safe resource limits.

The Live Status Checker is manual-only and must only be implemented if the existing recorder has a verified supported capability. No periodic polling.

## Technical constraints

- Windows 10/11 is the primary target.
- Python backend uses `uv`; retain the existing FastAPI + SQLAlchemy async + SQLite foundation.
- Existing Node.js recorder is an external engine; never modify its source.
- React + TypeScript + Vite frontend.
- SQLite persistence.
- Local filesystem storage.
- FFmpeg/FFprobe may be used for conversion and validation if installed and required.
- No Docker, virtual machines, Kubernetes, cloud services, or paid APIs.
- Bind to localhost by default. LAN access must be explicitly configured and protected.
- No random User-Agent rotation, anti-bot evasion, access-control bypass, or unsupported TikTok endpoints.
- Do not log passwords, tokens, or sensitive stream URLs.
- Never interpolate user input into shell command strings. Use argument arrays and `shell=False`.
- Do not terminate healthy active recordings just because resource usage rises. Pause admission of new jobs instead.
- Do not claim a feature works unless implemented and tested.

## Engineering rules

- Keep route handlers thin; business logic belongs in services.
- Use typed request/response schemas.
- Validate all state transitions centrally.
- Use UTC timestamps consistently.
- Keep process stdout/stderr drains running so child processes cannot block on full pipes.
- Track child processes and clean them up on stop/shutdown.
- Use unique output paths and staging files; never overwrite an existing recording.
- Do not mark a recording completed until its output has been validated.
- Handle Windows path semantics and process-tree termination correctly.
- Use database migrations for schema evolution; do not assume `create_all()` upgrades an existing schema.
- Do not add dependencies unless justified. Update `uv.lock` using `uv`.
- Keep tests independent of real TikTok accounts. Use a mock child process and synthetic audio fixtures.
- Preserve existing working tests and add tests for new functionality.
- Avoid broad rewrites. Implement the smallest complete change consistent with the specification.

## Required completion work

Implement backend, recorder adapter, process supervision, queue, resource admission, file management, WebSocket events, authentication, frontend, Windows scripts, and documentation. Follow the execution order in `docs/IMPLEMENTATION_PLAN.md`.

After implementation:
1. Run backend tests with `uv run pytest`.
2. Run `uv run ruff check .` and `uv run ruff format --check .`.
3. Run frontend tests if configured and `npm run build`.
4. Run integration tests against a mock recorder.
5. Run a real recorder smoke test only if the supplied engine and a user-authorized test account are available. Do not ask for or store account passwords.
6. Fix failures rather than merely reporting them.
7. Verify Windows startup scripts and paths.
8. Update `docs/IMPLEMENTATION_STATUS.md` with completed features, exact commands/results, known limitations, and remaining manual setup.

## Do not stop early

Do not return only a proposal, architecture, TODO list, scaffold, or partial prototype. Continue until all feasible requirements are implemented and verified. If blocked by missing external tool behavior or unavailable Windows-only validation, finish all independent work and clearly separate verified results from unverified items.

## Final response format

Provide:
- What was implemented.
- How to install and start on Windows.
- Dashboard URL and LAN setup instructions.
- Recorder integration details based on verified source.
- Test/build results with exact commands.
- Required configuration values.
- Known limitations and anything the user must still do manually.
