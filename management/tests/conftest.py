"""Shared pytest fixtures.

The suite never contacts TikTok and never runs a real recording: the recorder
is replaced by ``tests/mock_recorder.py`` executed through the real adapter and
process manager, and MP3 probe/convert are stubbed so the pipeline is
deterministic.
"""

from __future__ import annotations

import asyncio
import os
import sys
import time
from pathlib import Path

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.config import Settings
from app.main import create_app
from app.services.file_service import FileService, ProbeResult

MOCK_RECORDER = Path(__file__).parent / "mock_recorder.py"


def build_settings(tmp_path: Path, **overrides) -> Settings:
    values = dict(
        root_dir=tmp_path,
        data_dir=tmp_path / "data",
        recordings_dir=tmp_path / "recordings",
        logs_dir=tmp_path / "logs",
        frontend_dist=tmp_path / "no-frontend",
        node_path=sys.executable,
        recorder_entrypoint=MOCK_RECORDER,
        recorder_workdir=tmp_path,
        auth_enabled=True,
        admin_username="admin",
        admin_password="secret",
        secret_key="test-secret-key",
        max_concurrent_recordings=2,
        scheduler_interval_seconds=0.2,
        stop_timeout_seconds=5.0,
        start_grace_seconds=5.0,
        # Relax admission thresholds so host load never makes the suite flaky.
        # Tests that exercise admission override ``evaluate`` explicitly.
        cpu_threshold_percent=100.0,
        mem_threshold_percent=100.0,
        min_free_ram_mb=0,
        min_free_disk_mb=0,
    )
    values.update(overrides)
    return Settings(**values)


@pytest.fixture
def settings_factory(tmp_path):
    """Build ``Settings`` for tests that manage their own app lifecycle."""

    def _make(**overrides) -> Settings:
        return build_settings(tmp_path, **overrides)

    return _make


@pytest.fixture
def mock_media(monkeypatch):
    """Replace real ffprobe/ffmpeg work with deterministic stand-ins."""

    async def fake_convert(self, source, destination, key):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(b"\xff\xfb" + b"\x00" * (32 * 1024))
        return True, None

    def fake_probe(self, path: Path) -> ProbeResult:
        if not path.is_file():
            return ProbeResult(ok=False, reason="missing")
        if path.stat().st_size < 1024:
            return ProbeResult(ok=False, reason="too small")
        is_mp3 = path.suffix.lower() == ".mp3"
        return ProbeResult(
            ok=True,
            duration=3.0,
            has_audio=True,
            has_video=not is_mp3,
            format_name="mp3" if is_mp3 else "mov,mp4",
        )

    monkeypatch.setattr(FileService, "probe", fake_probe)
    monkeypatch.setattr(FileService, "convert_to_mp3", fake_convert)


@pytest_asyncio.fixture
async def app(tmp_path, mock_media, monkeypatch):
    monkeypatch.setenv("MOCK_RECORDER_MODE", "success")
    settings = build_settings(tmp_path)
    application = create_app(settings)
    async with application.router.lifespan_context(application):
        yield application


@pytest_asyncio.fixture
async def client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        response = await http.post("/api/auth/login", json={"username": "admin", "password": "secret"})
        assert response.status_code == 200, response.text
        http.headers["Authorization"] = f"Bearer {response.json()['access_token']}"
        yield http


@pytest_asyncio.fixture
async def anon_client(app):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as http:
        yield http


@pytest.fixture
def account_factory(client):
    async def _create(username: str) -> dict:
        response = await client.post("/api/accounts", json={"username": username})
        assert response.status_code == 201, response.text
        return response.json()

    return _create


@pytest.fixture
def wait_status(client):
    async def _wait(recording_id: int, statuses: set[str], timeout: float = 15.0) -> dict:
        deadline = time.monotonic() + timeout
        last: dict = {}
        while time.monotonic() < deadline:
            response = await client.get(f"/api/recordings/{recording_id}")
            assert response.status_code == 200, response.text
            last = response.json()
            if last["status"] in statuses:
                return last
            await asyncio.sleep(0.1)
        raise AssertionError(f"recording {recording_id} did not reach {statuses}; last={last}")

    return _wait


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch):
    # Ensure no ambient recorder mode leaks between tests.
    monkeypatch.delenv("MOCK_RECORDER_MODE", raising=False)
    yield
    os.environ.pop("MOCK_RECORDER_MODE", None)
