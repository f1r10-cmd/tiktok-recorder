# Existing Recorder Integration Contract

## Non-negotiable

The supplied Node.js recorder is the recording engine. Its source repository is read-only from the management application's perspective. Do not fork, patch, rewrite, or duplicate it as part of this project.

## Required discovery

Before implementing the adapter, inspect:
- README and usage documentation.
- `package.json` scripts and dependencies.
- CLI entrypoint and argument parser.
- Public TypeScript exports, if SDK integration is preferable.
- Output filename and directory behavior.
- Supported audio/container formats.
- Stop and signal handling.
- stdout/stderr behavior and exit codes.
- Whether it supports duration limits or progress reporting.

Run its help command if safe. Do not make a real TikTok request during routine tests.

## Integration choice

Choose the simplest stable interface:
1. Prefer documented CLI if it has reliable arguments and process behavior.
2. Otherwise use a small Node wrapper only if the existing project exposes a documented API.
3. Do not import undocumented internal modules or invent CLI flags.

Document the exact invocation and source location in `docs/IMPLEMENTATION_STATUS.md`.

## Adapter responsibilities

- Validate configured Node executable and recorder entrypoint.
- Build an argument array, not a shell string.
- Set a controlled working directory and environment.
- Use `asyncio.create_subprocess_exec` or an equivalent safe process API.
- Use `shell=False`.
- Drain stdout and stderr concurrently.
- Redact sensitive values from logs.
- Return PID, start time, exit code, and output metadata.
- Support graceful stop only if the engine documents or demonstrably supports it.
- Escalate to process-tree termination after a timeout.
- Isolate each recording's output path.
- Avoid overwriting existing files.

## MP3 behavior

The product's completed audio format is MP3. First verify whether the existing engine can produce MP3 directly.

If it cannot:
- Identify its actual supported output format.
- Use FFmpeg to extract/transcode audio to MP3 only if the resulting workflow is reliable.
- Keep conversion in staging.
- Validate output with FFprobe or another reliable inspection method.
- Preserve the source/partial file until conversion succeeds, subject to storage policy.
- Never label an unvalidated file as a completed MP3.

Do not assume that changing a filename extension converts a media file.

## Tests

Use a mock Node script or test child process to simulate:
- Normal start and exit.
- stdout/stderr output.
- Graceful stop.
- Stop timeout and forced termination.
- Non-zero exit.
- Missing executable.
- Missing entrypoint.
- Process unexpectedly exiting.
- No output / empty output.
- Output file created and validated.

Tests must not require a live TikTok account.
