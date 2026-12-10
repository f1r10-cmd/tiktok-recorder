"""Application context: wires the service layer together and manages lifecycle."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from app.config import Settings
from app.database.engine import dispose_engine, init_db, init_engine
from app.events import bus, envelope
from app.services.file_service import FileService
from app.services.live_monitor import LiveMonitor
from app.services.process_manager import ProcessManager
from app.services.queue_manager import QueueManager
from app.services.recorder_adapter import RecorderAdapter
from app.services.recording_service import RecordingService
from app.services.resource_monitor import ResourceMonitor
from app.services.settings_service import SettingsService

logger = logging.getLogger(__name__)


@dataclass
class AppContext:
    settings: Settings
    process_manager: ProcessManager
    adapter: RecorderAdapter
    file_service: FileService
    recording_service: RecordingService
    resource_monitor: ResourceMonitor
    queue_manager: QueueManager
    settings_service: SettingsService
    live_monitor: LiveMonitor
    _metrics_task: asyncio.Task[None] | None = field(default=None, repr=False)
    _metrics_interval: float = 2.0

    @classmethod
    async def create(cls, settings: Settings) -> AppContext:
        settings.ensure_directories()
        engine = init_engine(settings)
        await init_db(engine)

        pm = ProcessManager()
        adapter = RecorderAdapter(settings)
        files = FileService(settings, pm)
        recordings = RecordingService(settings, adapter, pm, files)
        resources = ResourceMonitor(settings)
        settings_service = SettingsService(settings)
        await settings_service.load_overrides()
        queue = QueueManager(settings, recordings, pm, resources, adapter)

        return cls(
            settings=settings,
            process_manager=pm,
            adapter=adapter,
            file_service=files,
            recording_service=recordings,
            resource_monitor=resources,
            queue_manager=queue,
            settings_service=settings_service,
            live_monitor=LiveMonitor(settings, recordings, queue),
        )

    async def startup(self) -> None:
        settings = self.settings
        logger.info("starting management backend (root=%s)", settings.root_dir)
        if settings.auth_enabled and settings.admin_password == "admin":
            logger.warning(
                "authentication is enabled with the default password 'admin'; "
                "set TR_ADMIN_PASSWORD before exposing the dashboard"
            )
        await self.recording_service.recover()
        await self.queue_manager.start()
        await self.live_monitor.start()
        self._metrics_task = asyncio.create_task(self._metrics_loop())

    async def shutdown(self) -> None:
        logger.info("shutting down management backend")
        if self._metrics_task is not None:
            self._metrics_task.cancel()
            await asyncio.gather(self._metrics_task, return_exceptions=True)
            self._metrics_task = None
        await self.live_monitor.stop()
        await self.queue_manager.stop()
        await self.recording_service.shutdown()
        await self.process_manager.shutdown()
        await dispose_engine()
        logger.info("shutdown complete")

    async def metrics(self) -> dict[str, Any]:
        snapshot = self.resource_monitor.snapshot()
        counts = await self.recording_service.counts()
        status = self.queue_manager.status
        return {
            "cpu_percent": snapshot.cpu_percent,
            "memory_percent": snapshot.memory_percent,
            "memory_used_mb": snapshot.memory_used_mb,
            "memory_available_mb": snapshot.memory_available_mb,
            "disk_percent": snapshot.disk_percent,
            "disk_free_mb": snapshot.disk_free_mb,
            "disk_total_gb": snapshot.disk_total_gb,
            "active_recordings": self.process_manager.active_count,
            "queued_recordings": counts.get("queued", 0),
            "concurrency_limit": self.settings.max_concurrent_recordings,
            "admission_open": status.open,
            "admission_reason": status.reason,
        }

    async def _metrics_loop(self) -> None:
        while True:
            try:
                payload = await self.metrics()
                await bus.publish(envelope("resources.updated", payload))
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover - defensive
                logger.exception("metrics loop error")
            await asyncio.sleep(self._metrics_interval)
