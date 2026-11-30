"""Health, resources and authentication tests."""

from __future__ import annotations

import pytest


async def test_health_ok(client):
    response = await client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] in {"ok", "degraded"}
    assert body["database"]["available"] is True
    names = {c["name"] for c in body["components"]}
    assert "recorder" in names


async def test_resources_metrics(client):
    response = await client.get("/api/host/resources")
    assert response.status_code == 200
    body = response.json()
    for key in (
        "cpu_percent",
        "memory_percent",
        "disk_percent",
        "disk_free_mb",
        "active_recordings",
        "concurrency_limit",
    ):
        assert key in body
    assert isinstance(body["admission_open"], bool)


async def test_overview_stats(client):
    response = await client.get("/api/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["total_accounts"] == 0
    assert body["active_recordings"] == 0


async def test_requires_authentication(anon_client):
    response = await anon_client.get("/api/accounts")
    assert response.status_code == 401


async def test_login_rejects_bad_password(anon_client):
    response = await anon_client.post("/api/auth/login", json={"username": "admin", "password": "wrong"})
    assert response.status_code == 401


async def test_login_and_me(anon_client):
    response = await anon_client.post("/api/auth/login", json={"username": "admin", "password": "secret"})
    assert response.status_code == 200
    token = response.json()["access_token"]

    me = await anon_client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["username"] == "admin"


async def test_invalid_token_rejected(anon_client):
    response = await anon_client.get("/api/accounts", headers={"Authorization": "Bearer not-a-real-token"})
    assert response.status_code == 401


@pytest.mark.parametrize("path", ["/api/settings", "/api/recordings", "/api/queue"])
async def test_protected_endpoints_401(anon_client, path):
    response = await anon_client.get(path)
    assert response.status_code == 401
