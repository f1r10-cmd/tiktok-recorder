"""Queue manager: admission control and job scheduling.

The database is the source of truth for job status; the in-memory loop only
*claims* jobs to run. A single scheduler task performs the claims, so two jobs
can never race for the same slot. Resource pressure prevents new launches but
never terminates a healthy recording.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from app.config import Settings
from app.events import bus, envelope
from app.services.process_manager import ProcessManager
from app.services.recorder_adapter import RecorderAdapter
from app.services.recording_service import RecordingService
from app.services.resource_monitor import ResourceMonitor

logger = logging.getLogger(__name__)


@dataclass
class AdmissionStatus:
    open: bool
    reason: str | None = None
    active: int = 0
    limit: int = 3


class QueueManager:
    def __init__(
        self,
        settings: Settings,
        recording_service: RecordingService,
        process_manager: ProcessManager,
        resource_monitor: ResourceMonitor,
        adapter: RecorderAdapter,
    ) -> None:
        self.settings = settings
        self.recordings = recording_service
        self.pm = process_manager
        self.resources = resource_monitor
        self.adapter = adapter

        self._task: asyncio.Task[None] | None = None
        self._wake = asyncio.Event()
        self._running = False
        self._last_status = AdmissionStatus(open=True, limit=settings.max_concurrent_recordings)

    # -- lifecycle --------------------------------------------------------
    async def start(self) -> None:
        if self._task is not None:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("queue manager started (limit=%d)", self.settings.max_concurrent_recordings)

    async def stop(self) -> None:
        self._running = False
        self._wake.set()
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        logger.info("queue manager stopped")

    def wake(self) -> None:
        """Ask the scheduler to re-evaluate immediately (non-blocking)."""
        self._wake.set()

    async def try_start(self, recording_id: int) -> bool:
        """Attempt to start a specific queued job now, honouring admission."""
        limit = self.settings.max_concurrent_recordings
        if not self.adapter.is_available():
            self._last_status = AdmissionStatus(
                False, "recorder engine unavailable", self.pm.active_count, limit
            )
            return False
        if self.pm.active_count >= limit:
            self._last_status = AdmissionStatus(
                False, "concurrency limit reached", self.pm.active_count, limit
            )
            return False
        ok, reason = self.resources.evaluate(self.resources.snapshot())
        if not ok:
            self._last_status = AdmissionStatus(False, reason, self.pm.active_count, limit)
            return False
        started = await self.recordings.start_job(recording_id)
        if started:
            self._last_status = AdmissionStatus(True, None, self.pm.active_count, limit)
        return started

    @property
    def status(self) -> AdmissionStatus:
        return self._last_status

    # -- main loop --------------------------------------------------------
    async def _loop(self) -> None:
        while self._running:
            try:
                await self._tick()
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover - defensive
                logger.exception("queue scheduler tick failed")
            self._wake.clear()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self.settings.scheduler_interval_seconds)
            except TimeoutError:
                pass

    async def _tick(self) -> None:
        limit = self.settings.max_concurrent_recordings
        active = self.pm.active_count

        if not self.adapter.is_available():
            self._last_status = AdmissionStatus(
                open=False, reason="recorder engine unavailable", active=active, limit=limit
            )
            return

        if active >= limit:
            self._last_status = AdmissionStatus(
                open=False, reason="concurrency limit reached", active=active, limit=limit
            )
            return

        snapshot = self.resources.snapshot()
        ok, reason = self.resources.evaluate(snapshot)
        if not ok:
            self._last_status = AdmissionStatus(open=False, reason=reason, active=active, limit=limit)
            return

        self._last_status = AdmissionStatus(open=True, active=active, limit=limit)

        # Start jobs while capacity and resources allow.
        while self.pm.active_count < limit:
            queued = await self.recordings.queue_items()
            if not queued:
                break
            started = await self.recordings.start_job(queued[0][0].id)
            if not started:
                # The job was claimed elsewhere or is no longer queued.
                break
            fresh = self.resources.evaluate(self.resources.snapshot())
            if not fresh[0]:
                self._last_status = AdmissionStatus(
                    open=False, reason=fresh[1], active=self.pm.active_count, limit=limit
                )
                break

        await bus.publish(envelope("queue.updated", {}, active=self.pm.active_count))
