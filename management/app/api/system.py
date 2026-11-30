"""System health and component status endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import text

from app import __version__
from app.api.deps import get_context
from app.context import AppContext
from app.database.engine import get_session_factory
from app.schemas.system import ComponentStatus, HealthResponse

router = APIRouter(prefix="/api", tags=["system"])


async def _database_status() -> ComponentStatus:
    try:
        factory = get_session_factory()
        async with factory() as session:
            await session.execute(text("SELECT 1"))
        return ComponentStatus(name="database", available=True, version="sqlite")
    except Exception as exc:  # pragma: no cover - defensive
        return ComponentStatus(name="database", available=False, detail=str(exc))


@router.get("/health", response_model=HealthResponse)
async def health(ctx: AppContext = Depends(get_context)) -> HealthResponse:
    db = await _database_status()
    components = [
        ComponentStatus(name=c.name, available=c.available, detail=c.detail, version=c.version)
        for c in ctx.adapter.probe_all()
    ]
    overall = "ok" if db.available and all(c.available for c in components) else "degraded"
    return HealthResponse(status=overall, version=__version__, database=db, components=components)


@router.get("/system/status", response_model=HealthResponse)
async def system_status(ctx: AppContext = Depends(get_context)) -> HealthResponse:
    return await health(ctx)


@router.get("/system/summary")
async def system_summary(ctx: AppContext = Depends(get_context)):
    components = [
        ComponentStatus(name=c.name, available=c.available, detail=c.detail, version=c.version)
        for c in ctx.adapter.probe_all()
    ]
    return {
        "recorder_available": ctx.adapter.is_available(),
        "backend_status": "ok",
        "database": (await _database_status()).model_dump(),
        "components": [c.model_dump() for c in components],
    }
