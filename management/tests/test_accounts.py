"""Account CRUD, validation and bulk import tests."""

from __future__ import annotations

import io


async def test_create_and_list_account(client):
    created = await client.post("/api/accounts", json={"username": "@streamer_one"})
    assert created.status_code == 201
    body = created.json()
    assert body["username"] == "streamer_one"  # leading @ stripped
    assert body["enabled"] is True
    assert body["state"] == "idle"

    listing = await client.get("/api/accounts")
    assert listing.status_code == 200
    usernames = [a["username"] for a in listing.json()]
    assert "streamer_one" in usernames


async def test_duplicate_username_conflict(client):
    assert (await client.post("/api/accounts", json={"username": "dupe"})).status_code == 201
    second = await client.post("/api/accounts", json={"username": "DUPE"})
    assert second.status_code == 409


async def test_invalid_username_rejected(client):
    response = await client.post("/api/accounts", json={"username": "bad name!"})
    assert response.status_code == 422
    response = await client.post("/api/accounts", json={"username": "a"})
    assert response.status_code == 422


async def test_update_and_toggle_account(client, account_factory):
    account = await account_factory("toggle_me")
    updated = await client.patch(f"/api/accounts/{account['id']}", json={"enabled": False, "note": "paused"})
    assert updated.status_code == 200
    assert updated.json()["enabled"] is False
    assert updated.json()["note"] == "paused"


async def test_update_to_existing_username_conflict(client, account_factory):
    await account_factory("first_user")
    second = await account_factory("second_user")
    response = await client.patch(f"/api/accounts/{second['id']}", json={"username": "first_user"})
    assert response.status_code == 409


async def test_missing_account_returns_404(client):
    assert (await client.get("/api/accounts/9999")).status_code == 404
    assert (await client.patch("/api/accounts/9999", json={"enabled": True})).status_code == 404
    assert (await client.delete("/api/accounts/9999")).status_code == 404


async def test_delete_account(client, account_factory):
    account = await account_factory("delete_me")
    response = await client.delete(f"/api/accounts/{account['id']}")
    assert response.status_code == 204
    assert (await client.get(f"/api/accounts/{account['id']}")).status_code == 404


async def test_search_and_filter(client, account_factory):
    await account_factory("alpha_one")
    await account_factory("beta_two")
    disabled = await account_factory("gamma_three")
    await client.patch(f"/api/accounts/{disabled['id']}", json={"enabled": False})

    search = await client.get("/api/accounts", params={"search": "alpha"})
    assert [a["username"] for a in search.json()] == ["alpha_one"]

    enabled_only = await client.get("/api/accounts", params={"enabled": "false"})
    assert [a["username"] for a in enabled_only.json()] == ["gamma_three"]


async def test_bulk_import_json(client):
    response = await client.post(
        "/api/accounts/import",
        json={"usernames": ["new_one", "@new_two", "new_one", "bad name", ""]},
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body["imported"]) == {"new_one", "new_two"}
    assert body["skipped_duplicates"] == ["new_one"]
    assert "bad name" in body["invalid"]


async def test_bulk_import_file(client):
    content = b"fileuser1\nfileuser2\n# comment-ish\n"
    response = await client.post(
        "/api/accounts/import/file",
        files={"file": ("users.txt", io.BytesIO(content), "text/plain")},
    )
    assert response.status_code == 200
    assert set(response.json()["imported"]) == {"fileuser1", "fileuser2"}

    csv_content = b"username\ncsvuser1\ncsvuser2\n"
    response = await client.post(
        "/api/accounts/import/file",
        files={"file": ("users.csv", io.BytesIO(csv_content), "text/csv")},
    )
    assert response.status_code == 200
    assert set(response.json()["imported"]) == {"csvuser1", "csvuser2"}


async def test_account_recordings_history(client, account_factory, wait_status):
    account = await account_factory("history_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    recording_id = created.json()["id"]
    await wait_status(recording_id, {"COMPLETED", "FAILED"})

    history = await client.get(f"/api/accounts/{account['id']}/recordings")
    assert history.status_code == 200
    assert history.json()["total"] == 1


async def test_delete_account_blocked_when_recordings_exist(client, account_factory, wait_status):
    account = await account_factory("busy_user")
    created = await client.post("/api/recordings", json={"account_id": account["id"]})
    await wait_status(created.json()["id"], {"COMPLETED", "FAILED"})

    response = await client.delete(f"/api/accounts/{account['id']}")
    assert response.status_code == 409
