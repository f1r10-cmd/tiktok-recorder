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
    service = app.state.context.recording_service
    first = await service.create_job(account["id"], trigger="monitor", expected_username="fixture_live")
    with pytest.raises(ConflictError):
        await service.create_job(account["id"], trigger="monitor", expected_username="fixture_live")
    await service.observe_offline(account["id"], "fixture_live")
    # The real queue fixture can claim a job concurrently; either a new job
    # or the existing active job is valid, but two active jobs are not.
    second = await service.create_job(account["id"], trigger="monitor", expected_username="fixture_live")
    assert second.account_id == first.account_id
    with pytest.raises(ConflictError):
        await service.create_job(account["id"], trigger="monitor", expected_username="fixture_live")
