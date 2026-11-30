"""Host resource monitoring and admission control.

Admission is *conservative*: a breach must persist for
``resource_breach_samples`` consecutive samples before new jobs are blocked.
Resource pressure never terminates healthy recordings; it only prevents new
launches. The caller (queue manager) resumes work automatically once metrics
recover.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import psutil

from app.config import Settings

logger = logging.getLogger(__name__)


@dataclass
class ResourceSnapshot:
    cpu_percent: float
    memory_percent: float
    memory_used_mb: float
    memory_available_mb: float
    disk_percent: float
    disk_free_mb: float
    disk_total_gb: float


class ResourceMonitor:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._breach_streak = 0
        # Prime the CPU sampler so the first real reading is meaningful.
        try:
            psutil.cpu_percent(interval=None)
        except Exception:  # pragma: no cover - defensive
            pass

    def snapshot(self) -> ResourceSnapshot:
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory()
        try:
            disk = psutil.disk_usage(str(self.settings.recordings_dir))
        except Exception:
            disk = psutil.disk_usage(str(self.settings.root_dir))
        return ResourceSnapshot(
            cpu_percent=round(cpu, 1),
            memory_percent=round(mem.percent, 1),
            memory_used_mb=round(mem.used / (1024 * 1024), 1),
            memory_available_mb=round(mem.available / (1024 * 1024), 1),
            disk_percent=round(disk.percent, 1),
            disk_free_mb=round(disk.free / (1024 * 1024), 1),
            disk_total_gb=round(disk.total / (1024**3), 2),
        )

    def evaluate(self, snapshot: ResourceSnapshot) -> tuple[bool, str | None]:
        """Return (ok, reason). Updates the breach streak."""
        reasons: list[str] = []
        if snapshot.cpu_percent >= self.settings.cpu_threshold_percent:
            reasons.append(f"CPU {snapshot.cpu_percent:.0f}% >= {self.settings.cpu_threshold_percent:.0f}%")
        if snapshot.memory_percent >= self.settings.mem_threshold_percent:
            reasons.append(
                f"RAM {snapshot.memory_percent:.0f}% >= {self.settings.mem_threshold_percent:.0f}%"
            )
        if snapshot.memory_available_mb <= self.settings.min_free_ram_mb:
            reasons.append(
                f"free RAM {snapshot.memory_available_mb:.0f}MB <= {self.settings.min_free_ram_mb}MB"
            )
        if snapshot.disk_free_mb <= self.settings.min_free_disk_mb:
            reasons.append(f"free disk {snapshot.disk_free_mb:.0f}MB <= {self.settings.min_free_disk_mb}MB")

        if reasons:
            self._breach_streak += 1
            if self._breach_streak >= max(1, self.settings.resource_breach_samples):
                return False, "; ".join(reasons)
            # Not enough consecutive breaches yet: allow but keep the streak.
            return True, None
        self._breach_streak = 0
        return True, None

    @property
    def breach_streak(self) -> int:
        return self._breach_streak

    def reset(self) -> None:
        self._breach_streak = 0
