"""Queue management endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_context, require_user
from app.context import AppContext
from app.schemas.recording import RecordingDetail, RecordingRead

router = APIRouter(prefix="/api/queue", tags=["queue"], dependencies=[Depends(require_user)])


@router.get("", response_model=list[RecordingRead])
async def get_queue(ctx: AppContext = Depends(get_context)) -> list[RecordingRead]:
    items = await ctx.recording_service.queue_items()
    return [
        RecordingRead.model_validate(r).model_copy(
            update={"account_username": username, "has_output": bool(r.output_path)}
        )
        for r, username in items
    ]


@router.get("/status")
async def queue_status(ctx: AppContext = Depends(get_context)) -> dict[str, object]:
    status = ctx.queue_manager.status
    counts = await ctx.recording_service.counts()
    return {
        "admission_open": status.open,
        "admission_reason": status.reason,
        "active": ctx.process_manager.active_count,
        "queued": counts.get("queued", 0),
        "concurrency_limit": ctx.settings.max_concurrent_recordings,
    }


@router.get("/active", response_model=list[RecordingDetail])
async def active_recordings(ctx: AppContext = Depends(get_context)) -> list[RecordingDetail]:
    items = await ctx.recording_service.active_recordings()
    result: list[RecordingDetail] = []
    for recording, username in items:
        base = RecordingRead.model_validate(recording).model_copy(
            update={"account_username": username, "has_output": bool(recording.output_path)}
        )
        result.append(RecordingDetail(**base.model_dump()))
    return result
