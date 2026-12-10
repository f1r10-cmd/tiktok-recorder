"""Account management endpoints."""

from __future__ import annotations

import csv
import io

from fastapi import APIRouter, Depends, File, Query, UploadFile, status

from app.api.deps import get_context, require_user
from app.context import AppContext
from app.database.models import Account
from app.schemas.account import (
    AccountCreate,
    AccountRead,
    AccountUpdate,
    BulkImportRequest,
    BulkImportResult,
)
from app.schemas.recording import RecordingListResponse, RecordingRead
from app.services.account_service import AccountState

router = APIRouter(prefix="/api/accounts", tags=["accounts"], dependencies=[Depends(require_user)])


def _to_read(account: Account, state: AccountState | None, ctx: AppContext) -> AccountRead:
    data = AccountRead.model_validate(account)
    if state is not None:
        data.state = state.state
        data.active_recording_id = state.active_recording_id
    return data.model_copy(update=ctx.live_monitor.view(account))


@router.get("", response_model=list[AccountRead])
async def list_accounts(
    search: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    offset: int = Query(default=0, ge=0),
    ctx: AppContext = Depends(get_context),
) -> list[AccountRead]:
    from app.services.account_service import account_service

    _, accounts, states = await account_service.list_accounts(
        search=search, enabled=enabled, limit=limit, offset=offset
    )
    return [_to_read(a, states.get(a.id), ctx) for a in accounts]


@router.post("", response_model=AccountRead, status_code=status.HTTP_201_CREATED)
async def create_account(payload: AccountCreate, ctx: AppContext = Depends(get_context)) -> AccountRead:
    from app.services.account_service import account_service

    account = await account_service.create_account(payload)
    return _to_read(account, AccountState("idle"), ctx)


@router.get("/{account_id}", response_model=AccountRead)
async def get_account(account_id: int, ctx: AppContext = Depends(get_context)) -> AccountRead:
    from app.services.account_service import account_service

    account = await account_service.get_account(account_id)
    state = await account_service.get_state(account_id)
    return _to_read(account, state, ctx)


@router.patch("/{account_id}", response_model=AccountRead)
async def update_account(account_id: int, payload: AccountUpdate, ctx: AppContext = Depends(get_context)) -> AccountRead:
    from app.services.account_service import account_service

    account = await account_service.update_account(account_id, payload)
    state = await account_service.get_state(account_id)
    return _to_read(account, state, ctx)


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(account_id: int) -> None:
    from app.services.account_service import account_service

    await account_service.delete_account(account_id)


@router.get("/{account_id}/recordings", response_model=RecordingListResponse)
async def account_recordings(
    account_id: int,
    ctx: AppContext = Depends(get_context),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> RecordingListResponse:
    from app.services.account_service import account_service

    await account_service.get_account(account_id)
    total, rows = await ctx.recording_service.list_recordings(
        account_id=account_id, limit=limit, offset=offset
    )
    items = [
        RecordingRead.model_validate(r).model_copy(
            update={"account_username": username, "has_output": bool(r.output_path)}
        )
        for r, username in rows
    ]
    return RecordingListResponse(total=total, items=items)


@router.post("/import", response_model=BulkImportResult)
async def bulk_import(payload: BulkImportRequest) -> BulkImportResult:
    from app.services.account_service import account_service

    imported, skipped, invalid = await account_service.bulk_import(payload.usernames)
    return BulkImportResult(imported=imported, skipped_duplicates=skipped, invalid=invalid)


@router.post("/import/file", response_model=BulkImportResult)
async def bulk_import_file(file: UploadFile = File(...)) -> BulkImportResult:
    from app.services.account_service import account_service

    raw = (await file.read()).decode("utf-8", "replace")
    usernames: list[str] = []
    name = (file.filename or "").lower()
    if name.endswith(".csv"):
        reader = csv.reader(io.StringIO(raw))
        for row in reader:
            if not row:
                continue
            value = row[0].strip()
            if not value or value.lower() in {"username", "user", "name"}:
                continue
            usernames.append(value)
    else:
        for line in raw.splitlines():
            value = line.strip()
            if value:
                usernames.append(value)

    imported, skipped, invalid = await account_service.bulk_import(usernames)
    return BulkImportResult(imported=imported, skipped_duplicates=skipped, invalid=invalid)
