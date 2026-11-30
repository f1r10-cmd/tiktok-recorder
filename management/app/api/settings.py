"""Application settings endpoints (non-secret operational settings only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_context, require_user
from app.context import AppContext
from app.schemas.system import SettingsRead, SettingsUpdate

router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(require_user)])


@router.get("", response_model=SettingsRead)
async def get_settings(ctx: AppContext = Depends(get_context)) -> SettingsRead:
    data = ctx.settings_service.as_dict()
    data["auth_enabled"] = ctx.settings.auth_enabled
    data["host"] = ctx.settings.host
    data["port"] = ctx.settings.port
    return SettingsRead(**data)


@router.patch("", response_model=SettingsRead)
async def update_settings(payload: SettingsUpdate, ctx: AppContext = Depends(get_context)) -> SettingsRead:
    values = payload.model_dump(exclude_unset=True)
    await ctx.settings_service.update(values)
    ctx.queue_manager.wake()
    return await get_settings(ctx)
