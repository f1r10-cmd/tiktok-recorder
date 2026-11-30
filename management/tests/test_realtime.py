"""Real-time event delivery tests (WebSocket ``/ws/events``).

These tests drive the real application lifespan through ``TestClient`` so the
event bus, the metrics loop and the recording pipeline all run exactly as they
do in production. No TikTok account or network access is used.
"""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.main import create_app


def _login(client: TestClient) -> str:
    response = client.post("/api/auth/login", json={"username": "admin", "password": "secret"})
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return token


def test_websocket_rejects_unauthenticated(settings_factory, mock_media):
    app = create_app(settings_factory())
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as excinfo:
            with client.websocket_connect("/ws/events") as ws:
                ws.receive_json()
    assert excinfo.value.code == 4401


def test_websocket_rejects_bad_token(settings_factory, mock_media):
    app = create_app(settings_factory())
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/ws/events?token=not-a-real-token") as ws:
                ws.receive_json()


def test_websocket_delivers_recording_events(settings_factory, mock_media):
    app = create_app(settings_factory())
    with TestClient(app) as client:
        token = _login(client)

        with client.websocket_connect(f"/ws/events?token={token}") as ws:
            ready = ws.receive_json()
            assert ready["type"] == "connection.ready"

            account = client.post("/api/accounts", json={"username": "ws_realtime_user"})
            assert account.status_code == 201, account.text
            created = client.post("/api/recordings", json={"account_id": account.json()["id"]})
            assert created.status_code == 201, created.text

            seen: list[str] = []
            for _ in range(40):
                message = ws.receive_json()
                assert "type" in message
                seen.append(message["type"])
                if message["type"] in {"recording.completed", "recording.failed"}:
                    break

            assert "recording.created" in seen
            assert "recording.completed" in seen


def test_websocket_receives_resource_metrics(settings_factory, mock_media):
    """The metrics loop pushes periodic resource snapshots to subscribers."""

    app = create_app(settings_factory())
    with TestClient(app) as client:
        token = _login(client)
        with client.websocket_connect(f"/ws/events?token={token}") as ws:
            assert ws.receive_json()["type"] == "connection.ready"
            for _ in range(40):
                message = ws.receive_json()
                if message["type"] == "resources.updated":
                    payload = message["data"]
                    assert "cpu_percent" in payload
                    assert "active_recordings" in payload
                    assert "concurrency_limit" in payload
                    return
        raise AssertionError("no resources.updated event was delivered")
