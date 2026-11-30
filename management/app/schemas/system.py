"""System, resource and settings schemas."""

from __future__ import annotations

from pydantic import BaseModel


class ComponentStatus(BaseModel):
    name: str
    available: bool
    detail: str | None = None
    version: str | None = None


class HealthResponse(BaseModel):
    status: str
    version: str
    database: ComponentStatus
    components: list[ComponentStatus]


class ResourceMetrics(BaseModel):
    cpu_percent: float
    memory_percent: float
    memory_used_mb: float
    memory_available_mb: float
    disk_percent: float
    disk_free_mb: float
    disk_total_gb: float
    active_recordings: int
    queued_recordings: int
    concurrency_limit: int
    admission_open: bool
    admission_reason: str | None = None


class OverviewStats(BaseModel):
    total_accounts: int
    enabled_accounts: int
    active_recordings: int
    queued_recordings: int
    completed_recordings: int
    failed_recordings: int
    total_recordings: int


class SettingsRead(BaseModel):
    max_concurrent_recordings: int
    cpu_threshold_percent: float
    mem_threshold_percent: float
    min_free_ram_mb: int
    min_free_disk_mb: int
    stop_timeout_seconds: float
    recorder_quality: str
    recorder_max_duration_seconds: int
    delete_source_after_conversion: bool
    auth_enabled: bool
    host: str
    port: int


class SettingsUpdate(BaseModel):
    max_concurrent_recordings: int | None = None
    cpu_threshold_percent: float | None = None
    mem_threshold_percent: float | None = None
    min_free_ram_mb: int | None = None
    min_free_disk_mb: int | None = None
    stop_timeout_seconds: float | None = None
    recorder_quality: str | None = None
    recorder_max_duration_seconds: int | None = None
    delete_source_after_conversion: bool | None = None
