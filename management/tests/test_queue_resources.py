"""Queue, concurrency and resource-admission tests."""

from __future__ import annotations

import asyncio
import os


async def test_concurrency_limit_enforced(client, account_factory, app):
    await client.patch("/api/settings", json={"max_concurrent_recordings": 2})
    os.environ["MOCK_RECORDER_MODE"] = "slow"

    ids = []
    for name in ("conc_a", "conc_b", "conc_c"):
        account = await account_factory(name)
        created = await client.post("/api/recordings", json={"account_id": account["id"]})
        ids.append(created.json()["id"])

    await asyncio.sleep(1.2)
    ctx = app.state.context
    assert ctx.process_manager.active_count == 2

    statuses = [(await client.get(f"/api/recordings/{rid}")).json()["status"] for rid in ids]
    assert statuses.count("QUEUED") == 1

    status = await client.get("/api/queue/status")
    assert status.json()["concurrency_limit"] == 2
    assert status.json()["active"] == 2

    # Clean up.
    for rid, state in zip(ids, statuses, strict=True):
        if state == "QUEUED":
            await client.post(f"/api/recordings/{rid}/cancel")
        else:
            await client.post(f"/api/recordings/{rid}/stop")
    os.environ.pop("MOCK_RECORDER_MODE", None)


async def test_resource_pressure_blocks_new_jobs(client, account_factory, app, monkeypatch):
    ctx = app.state.context
    monkeypatch.setattr(ctx.resource_monitor, "evaluate", lambda snapshot: (False, "cpu 99%"))

    account = await account_factory("pressure_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    assert created.json()["status"] == "QUEUED"

    await asyncio.sleep(0.8)
    still = await client.get(f"/api/recordings/{created.json()['id']}")
    assert still.json()["status"] == "QUEUED"

    status = await client.get("/api/queue/status")
    assert status.json()["admission_open"] is False
    assert "cpu" in (status.json()["admission_reason"] or "").lower()

    await client.post(f"/api/recordings/{created.json()['id']}/cancel")


async def test_resource_pressure_does_not_kill_active(client, account_factory, wait_status, app, monkeypatch):
    monkeypatch.setenv("MOCK_RECORDER_MODE", "slow")
    account = await account_factory("healthy_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    recording_id = created.json()["id"]
    await wait_status(recording_id, {"STARTING", "RECORDING"})

    ctx = app.state.context
    monkeypatch.setattr(ctx.resource_monitor, "evaluate", lambda snapshot: (False, "memory 99%"))
    await asyncio.sleep(1.0)

    detail = (await client.get(f"/api/recordings/{recording_id}")).json()
    assert detail["status"] in {"STARTING", "RECORDING"}
    assert ctx.process_manager.active_count == 1

    await client.post(f"/api/recordings/{recording_id}/stop")


async def test_queue_ordering_by_priority(client, account_factory, app):
    await client.patch("/api/settings", json={"max_concurrent_recordings": 1})
    os.environ["MOCK_RECORDER_MODE"] = "slow"

    holder = await account_factory("priority_holder")
    first = await client.post("/api/recordings", json={"account_id": holder["id"]})
    await asyncio.sleep(0.6)

    low = await account_factory("low_pref")
    high = await account_factory("high_pref")
    queued_low = await client.post("/api/recordings", json={"account_id": low["id"], "priority": 0})
    queued_high = await client.post("/api/recordings", json={"account_id": high["id"], "priority": 50})

    queue = await client.get("/api/queue")
    ids_in_order = [item["id"] for item in queue.json()]
    assert ids_in_order[0] == queued_high.json()["id"]

    # Raise the priority of the low job so it jumps ahead.
    await client.patch(f"/api/recordings/{queued_low.json()['id']}", json={"priority": 99})
    queue = await client.get("/api/queue")
    assert queue.json()[0]["id"] == queued_low.json()["id"]

    for item in queue.json():
        await client.post(f"/api/recordings/{item['id']}/cancel")
    await client.post(f"/api/recordings/{first.json()['id']}/stop")
    os.environ.pop("MOCK_RECORDER_MODE", None)
