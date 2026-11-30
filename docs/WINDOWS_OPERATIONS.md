# Windows Setup and Operations

## Target

Windows 10/11, single host. No Docker or virtual machines.

## Required local tools

- Python version compatible with the existing backend and its dependencies.
- `uv`.
- Node.js version compatible with the supplied recorder.
- npm (if required by the recorder/frontend).
- FFmpeg and FFprobe if the engine output requires conversion or validation.

Trae must inspect the actual project and choose compatible versions rather than blindly upgrading dependencies.

## Setup expectations

The generated `setup.ps1` should:
1. Verify Python, uv, Node.js, npm, and required media tools.
2. Create/sync the backend environment using `uv sync` from the backend project directory.
3. Install frontend dependencies using the lockfile (`npm ci` when package-lock exists).
4. Validate recorder engine paths.
5. Create storage/log directories.
6. Initialize or migrate the database safely.
7. Print clear next steps.

Do not copy Linux `.venv`, `node_modules`, caches, or compiled artifacts from Fedora. Install Windows-native dependencies.

## Start expectations

`start.ps1` should:
- Validate configuration.
- Start the backend and frontend/served frontend in a predictable way.
- Keep logs accessible.
- Avoid spawning duplicate application instances.
- Print the local dashboard URL.
- Provide a clear shutdown method.

Production preference: build the frontend and serve its static files through the backend or a documented local web server. Development mode may use Vite separately.

## Configuration

Use a documented `.env.example` or equivalent configuration file. At minimum configure:
- database path
- recordings root
- staging path
- Node executable
- recorder entrypoint
- FFmpeg/FFprobe executable paths
- CPU/RAM/disk admission thresholds
- hard maximum concurrent recordings
- graceful-stop timeout
- bind host and port
- authentication/session secret

Do not commit real secrets. Provide a generated-secret setup path.

## LAN access

Default to `127.0.0.1`.

LAN mode must be explicitly enabled and documented:
- Bind to the intended LAN interface or `0.0.0.0` only after warning.
- Require authentication.
- Restrict CORS to configured dashboard origins.
- Configure Windows Defender Firewall for the required port and private network profile only.
- Do not expose the app through router port forwarding or public internet.
- Explain how to find the host's LAN IP without transmitting it externally.

## Windows process handling

Use Windows-aware subprocess handling. Do not assume POSIX signals/process groups. Use a tested process-tree strategy (for example, Windows process groups or `taskkill /T` only with a validated PID and safe argument array) and document its behavior. Do not kill unrelated processes.

## Storage and backup

- Keep database and recordings in configurable user-controlled directories.
- Never automatically delete recordings to free space.
- Warn and stop admitting new jobs when free space is below the configured threshold.
- Explain how to back up the SQLite database and completed recordings.
