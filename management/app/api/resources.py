"""Host resource and overview endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_context, require_user
from app.context import AppContext
from app.schemas.system import OverviewStats, ResourceMetrics
from app.services.account_service import AccountService

router = APIRouter(prefix="/api", tags=["resources"], dependencies=[Depends(require_user)])

_account_service = AccountService()


@router.get("/host/resources", response_model=ResourceMetrics)
async def host_resources(ctx: AppContext = Depends(get_context)) -> ResourceMetrics:
    payload = await ctx.metrics()
    return ResourceMetrics(**payload)


@router.get("/overview", response_model=OverviewStats)
async def overview(ctx: AppContext = Depends(get_context)) -> OverviewStats:
    total_accounts, accounts, _ = await _account_service.list_accounts(limit=100000)
    enabled = sum(1 for a in accounts if a.enabled)
    counts = await ctx.recording_service.counts()
    return OverviewStats(
        total_accounts=total_accounts,
        enabled_accounts=enabled,
        active_recordings=counts.get("active", 0),
        queued_recordings=counts.get("queued", 0),
        completed_recordings=counts.get("COMPLETED", 0),
        failed_recordings=counts.get("FAILED", 0),
        total_recordings=sum(v for k, v in counts.items() if k not in {"active", "queued"}),
    )
