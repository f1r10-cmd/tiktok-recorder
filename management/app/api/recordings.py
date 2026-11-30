"""Recording management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse

from app.api.deps import get_context, require_user, require_user_query
from app.context import AppContext
from app.schemas.recording import (
    PriorityUpdate,
    RecordingCreate,
    RecordingDetail,
    RecordingEventRead,
    RecordingFileRead,
    RecordingListResponse,
    RecordingRead,
)
from app.services.errors import NotFoundError

router = APIRouter(prefix="/api/recordings", tags=["recordings"], dependencies=[Depends(require_user)])


def _to_read(recording, username: str | None) -> RecordingRead:
    return RecordingRead.model_validate(recording).model_copy(
        update={"account_username": username, "has_output": bool(recording.output_path)}
    )


@router.get("", response_model=RecordingListResponse)
async def list_recordings(
    ctx: AppContext = Depends(get_context),
    status_filter: str | None = Query(default=None, alias="status"),
    account_id: int | None = Query(default=None),
    search: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> RecordingListResponse:
    total, rows = await ctx.recording_service.list_recordings(
        status=status_filter, account_id=account_id, search=search, limit=limit, offset=offset
    )
    return RecordingListResponse(total=total, items=[_to_read(r, u) for r, u in rows])


@router.post("", response_model=RecordingDetail, status_code=status.HTTP_201_CREATED)
async def create_recording(
    payload: RecordingCreate, ctx: AppContext = Depends(get_context)
) -> RecordingDetail:
    recording = await ctx.recording_service.create_job(payload.account_id, priority=payload.priority)
    await ctx.queue_manager.try_start(recording.id)
    ctx.queue_manager.wake()
    return await get_recording(recording.id, ctx)


@router.get("/{recording_id}", response_model=RecordingDetail)
async def get_recording(recording_id: int, ctx: AppContext = Depends(get_context)) -> RecordingDetail:
    recording, username, events, files = await ctx.recording_service.get_detail(recording_id)
    base = RecordingRead.model_validate(recording).model_copy(
        update={"account_username": username, "has_output": bool(recording.output_path)}
    )
    return RecordingDetail(
        **base.model_dump(),
        events=[RecordingEventRead.model_validate(e) for e in events],
        files=[RecordingFileRead.model_validate(f) for f in files],
    )


@router.post("/{recording_id}/start", response_model=RecordingDetail)
async def start_recording(recording_id: int, ctx: AppContext = Depends(get_context)) -> RecordingDetail:
    await ctx.recording_service.get(recording_id)
    await ctx.queue_manager.try_start(recording_id)
    ctx.queue_manager.wake()
    return await get_recording(recording_id, ctx)


@router.post("/{recording_id}/stop", response_model=RecordingDetail)
async def stop_recording(recording_id: int, ctx: AppContext = Depends(get_context)) -> RecordingDetail:
    await ctx.recording_service.stop_job(recording_id)
    return await get_recording(recording_id, ctx)


@router.post("/{recording_id}/cancel", response_model=RecordingDetail)
async def cancel_recording(recording_id: int, ctx: AppContext = Depends(get_context)) -> RecordingDetail:
    await ctx.recording_service.cancel_job(recording_id)
    return await get_recording(recording_id, ctx)


@router.post("/{recording_id}/retry", response_model=RecordingDetail, status_code=status.HTTP_201_CREATED)
async def retry_recording(recording_id: int, ctx: AppContext = Depends(get_context)) -> RecordingDetail:
    new_recording = await ctx.recording_service.retry_job(recording_id)
    await ctx.queue_manager.try_start(new_recording.id)
    ctx.queue_manager.wake()
    return await get_recording(new_recording.id, ctx)


@router.patch("/{recording_id}", response_model=RecordingDetail)
async def update_recording(
    recording_id: int, payload: PriorityUpdate, ctx: AppContext = Depends(get_context)
) -> RecordingDetail:
    await ctx.recording_service.set_priority(recording_id, payload.priority)
    return await get_recording(recording_id, ctx)


@router.get("/{recording_id}/events", response_model=list[RecordingEventRead])
async def recording_events(
    recording_id: int, ctx: AppContext = Depends(get_context)
) -> list[RecordingEventRead]:
    _, _, events, _ = await ctx.recording_service.get_detail(recording_id)
    return [RecordingEventRead.model_validate(e) for e in events]


@router.get("/{recording_id}/download")
async def download_recording(
    recording_id: int,
    ctx: AppContext = Depends(get_context),
    _user: str = Depends(require_user_query),
) -> FileResponse:
    recording = await ctx.recording_service.get(recording_id)
    if not recording.output_path:
        raise NotFoundError("recording has no downloadable output")
    path = ctx.file_service.resolve_download(recording.output_path)
    return FileResponse(
        path,
        media_type="audio/mpeg",
        filename=path.name,
    )


@router.delete("/{recording_id}/file", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recording_file(recording_id: int, ctx: AppContext = Depends(get_context)) -> None:
    from sqlalchemy import delete as sql_delete

    from app.database.engine import session_scope
    from app.database.models import Recording, RecordingFile

    recording = await ctx.recording_service.get(recording_id)
    if not recording.output_path:
        raise NotFoundError("recording has no stored file")
    ctx.file_service.delete_output(recording.output_path)
    async with session_scope() as session:
        await session.execute(sql_delete(RecordingFile).where(RecordingFile.recording_id == recording_id))
        db_recording = await session.get(Recording, recording_id)
        if db_recording is not None:
            db_recording.output_path = None
            db_recording.file_size = None
