"""Recording lifecycle tests (create, run, complete, stop, cancel, retry)."""

from __future__ import annotations

import asyncio


async def test_successful_recording_produces_mp3(client, account_factory, wait_status):
    account = await account_factory("live_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    assert created.status_code == 201
    recording_id = created.json()["id"]

    final = await wait_status(recording_id, {"COMPLETED", "FAILED"})
    assert final["status"] == "COMPLETED", final
    assert final["has_output"] is True
    assert final["file_size"] > 0
    assert final["duration_seconds"] is not None
    assert final["exit_code"] == 0

    detail = await client.get(f"/api/recordings/{recording_id}")
    assert detail.json()["files"][0]["media_format"] == "mp3"
    assert detail.json()["files"][0]["validated"] is True

    download = await client.get(f"/api/recordings/{recording_id}/download")
    assert download.status_code == 200
    assert download.headers["content-type"] == "audio/mpeg"


async def test_offline_recording_fails(client, account_factory, wait_status, monkeypatch):
    monkeypatch.setenv("MOCK_RECORDER_MODE", "offline")
    account = await account_factory("offline_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    final = await wait_status(created.json()["id"], {"FAILED"})
    assert final["exit_code"] == 2
    assert "not live" in (final["error_message"] or "")


async def test_missing_output_file_fails(client, account_factory, wait_status, monkeypatch):
    monkeypatch.setenv("MOCK_RECORDER_MODE", "nofile")
    account = await account_factory("empty_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    final = await wait_status(created.json()["id"], {"FAILED"})
    assert "no usable output" in (final["error_message"] or "")


async def test_generic_failure(client, account_factory, wait_status, monkeypatch):
    monkeypatch.setenv("MOCK_RECORDER_MODE", "fail")
    account = await account_factory("fail_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    final = await wait_status(created.json()["id"], {"FAILED"})
    assert final["exit_code"] == 1


async def test_duplicate_active_job_prevented(client, account_factory, monkeypatch):
    monkeypatch.setenv("MOCK_RECORDER_MODE", "slow")
    account = await account_factory("dup_user")
    first = await client.post("/api/recordings", json={"account_id": account["id"]})
    assert first.status_code == 201
    second = await client.post("/api/recordings", json={"account_id": account["id"]})
    assert second.status_code == 409


async def test_stop_active_recording(client, account_factory, wait_status, app, monkeypatch):
    monkeypatch.setenv("MOCK_RECORDER_MODE", "slow")
    account = await account_factory("stop_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    recording_id = created.json()["id"]
    await wait_status(recording_id, {"STARTING", "RECORDING"})

    stopped = await client.post(f"/api/recordings/{recording_id}/stop")
    assert stopped.status_code == 200

    final = await wait_status(recording_id, {"COMPLETED", "FAILED", "INTERRUPTED"}, timeout=20)
    # A stopped recording still has valid media in staging -> completed.
    assert final["status"] == "COMPLETED", final
    assert app.state.context.process_manager.active_count == 0


async def test_cancel_queued_job(client, account_factory, app):
    # Force the scheduler to hold jobs by setting concurrency high thresholds:
    # instead we fill the only slot with a slow recording.
    await client.patch("/api/settings", json={"max_concurrent_recordings": 1})
    account_a = await account_factory("slot_holder")
    account_b = await account_factory("queued_one")

    # Use slow mode for the holder so the second job stays queued.
    import os

    os.environ["MOCK_RECORDER_MODE"] = "slow"
    first = await client.post("/api/recordings", json={"account_id": account_a["id"]})
    assert first.json()["status"] in {"QUEUED", "STARTING"}
    await asyncio.sleep(0.6)

    second = await client.post("/api/recordings", json={"account_id": account_b["id"]})
    assert second.json()["status"] == "QUEUED"

    cancelled = await client.post(f"/api/recordings/{second.json()['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "CANCELLED"

    # Clean up the slow job.
    await client.post(f"/api/recordings/{first.json()['id']}/stop")
    os.environ.pop("MOCK_RECORDER_MODE", None)


async def test_retry_failed_job(client, account_factory, wait_status, monkeypatch):
    monkeypatch.setenv("MOCK_RECORDER_MODE", "offline")
    account = await account_factory("retry_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    failed = await wait_status(created.json()["id"], {"FAILED"})

    monkeypatch.setenv("MOCK_RECORDER_MODE", "success")
    retried = await client.post(f"/api/recordings/{failed['id']}/retry")
    assert retried.status_code == 201
    new_id = retried.json()["id"]
    assert new_id != failed["id"]
    assert retried.json()["trigger"] == "retry"

    final = await wait_status(new_id, {"COMPLETED", "FAILED"})
    assert final["status"] == "COMPLETED"


async def test_stop_queued_job_is_rejected(client, account_factory):
    await client.patch("/api/settings", json={"max_concurrent_recordings": 1})
    import os

    os.environ["MOCK_RECORDER_MODE"] = "slow"
    holder = await account_factory("holder")
    awaiter = await account_factory("awaiter")
    first = await client.post("/api/recordings", json={"account_id": holder["id"]})
    await asyncio.sleep(0.6)
    second = await client.post("/api/recordings", json={"account_id": awaiter["id"]})

    response = await client.post(f"/api/recordings/{second.json()['id']}/stop")
    assert response.status_code == 409

    await client.post(f"/api/recordings/{first.json()['id']}/stop")
    os.environ.pop("MOCK_RECORDER_MODE", None)


async def test_recording_events_recorded(client, account_factory, wait_status):
    account = await account_factory("event_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    recording_id = created.json()["id"]
    await wait_status(recording_id, {"COMPLETED", "FAILED"})

    events = await client.get(f"/api/recordings/{recording_id}/events")
    assert events.status_code == 200
    types = [e["event_type"] for e in events.json()]
    assert "queued" in types
    assert "completed" in types or "failed" in types


async def test_download_missing_output_404(client, account_factory, wait_status, monkeypatch):
    monkeypatch.setenv("MOCK_RECORDER_MODE", "offline")
    account = await account_factory("nodl_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    failed = await wait_status(created.json()["id"], {"FAILED"})
    response = await client.get(f"/api/recordings/{failed['id']}/download")
    assert response.status_code == 404


async def test_download_requires_auth(anon_client, client, account_factory, wait_status):
    account = await account_factory("authdl_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    recording_id = created.json()["id"]
    await wait_status(recording_id, {"COMPLETED"})

    response = await anon_client.get(f"/api/recordings/{recording_id}/download")
    assert response.status_code == 401

    token = (
        await anon_client.post("/api/auth/login", json={"username": "admin", "password": "secret"})
    ).json()["access_token"]
    allowed = await anon_client.get(f"/api/recordings/{recording_id}/download", params={"token": token})
    assert allowed.status_code == 200


async def test_delete_recording_file(client, account_factory, wait_status):
    account = await account_factory("delfile_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    recording_id = created.json()["id"]
    await wait_status(recording_id, {"COMPLETED"})

    assert (await client.delete(f"/api/recordings/{recording_id}/file")).status_code == 204
    detail = await client.get(f"/api/recordings/{recording_id}")
    assert detail.json()["has_output"] is False
    assert (await client.get(f"/api/recordings/{recording_id}/download")).status_code == 404
