# TikTok Recorder Management — Backend

Management, queueing, supervision, and monitoring backend for an existing
TikTok LIVE recorder engine (`recorder-engine/`). This package does **not**
record streams itself; it controls and observes the external recorder through
its verified CLI interface.

## Requirements

- Windows 10/11
- Python >= 3.11
- [`uv`](https://docs.astral.sh/uv/) for environment management
- Node.js (LTS) and FFmpeg installed for the recorder engine

## Development

```powershell
uv sync --extra dev
uv run uvicorn app.main:app --host 127.0.0.1 --port 8787
```

## Tests

```powershell
uv run pytest -q
uv run ruff check .
```

## Layout

- `app/config.py` — settings (env prefix `TR_`).
- `app/database/` — SQLAlchemy async engine and models.
- `app/services/` — recorder adapter, process/queue/resource/file services.
- `app/api/` — FastAPI routers.
- `app/events/` — in-process event bus for WebSocket push.
