"""Offline fixtures: no real provider requests or real recordings."""
import pytest

from app.services.errors import ConflictError
from app.services.live_monitor import parse_status, retry_delay


def test_status_is_scoped_and_unknown_is_not_offline():
    prefix = '<main id="main-content"><section class="hero-section"><div class="hero-meta">'
    suffix = '</div></section></main>'
    assert parse_status(prefix + '<span>LIVE NOW</span>' + suffix) == "LIVE"
    assert parse_status(prefix + 'OFFLINE' + suffix) == "OFFLINE"
    assert parse_status(prefix + 'LIVE NOW OFFLINE' + suffix) == "UNKNOWN"
    assert parse_status('<div>OFFLINE</div>') == "UNKNOWN"
    assert parse_status(prefix + '<script>LIVE NOW</script>' + suffix) == "UNKNOWN"
    assert retry_delay("120") == 120


async def test_live_latch_rearms_only_after_offline(app, account_factory):
    account = await account_factory("fixture_live")
    await app.state.context.queue_manager.stop()
    service = app.state.context.recording_service
    first = await service.create_job(account["id"], trigger="monitor", expected_username="fixture_live")
    with pytest.raises(ConflictError):
        await service.create_job(account["id"], trigger="monitor", expected_username="fixture_live")
    await service.observe_offline(account["id"], "fixture_live")
    second = await service.create_job(account["id"], trigger="monitor", expected_username="fixture_live")
    assert second.id != first.id
    with pytest.raises(ConflictError):
        await service.create_job(account["id"], trigger="monitor", expected_username="fixture_live")


async def test_monitor_waits_and_unknown_does_not_rearm(app, account_factory, monkeypatch):
    from app.services import live_monitor

    ctx = app.state.context
    await ctx.queue_manager.stop()
    account = await account_factory("fixture_wait")
    monitor = ctx.live_monitor
    key = (account["id"], "fixture_wait")

    async def observe(result):
        monkeypatch.setattr(live_monitor, "check_live", lambda _: result)
        monitor.next_allowed = 0
        monitor.due[key] = 0
        await monitor.tick()

    await observe(live_monitor.Result("OFFLINE"))
    assert await ctx.recording_service.queue_items() == []
    await observe(live_monitor.Result("LIVE"))
    rows = await ctx.recording_service.queue_items()
    assert len(rows) == 1
    first_id = rows[0][0].id
    await observe(live_monitor.Result("UNKNOWN", "RATE_LIMITED", 120))
    assert monitor.next_allowed > live_monitor.time.monotonic() + 100
    await observe(live_monitor.Result("LIVE"))
    rows = await ctx.recording_service.queue_items()
    assert len(rows) == 1 and rows[0][0].id == first_id
    await observe(live_monitor.Result("OFFLINE"))
    assert await ctx.recording_service.queue_items() == []
    await observe(live_monitor.Result("LIVE"))
    rows = await ctx.recording_service.queue_items()
    assert len(rows) == 1 and rows[0][0].id != first_id
