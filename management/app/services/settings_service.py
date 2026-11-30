"""Runtime-editable application settings backed by the ``settings`` table.

Only non-secret, operational values are persisted. Passwords and API keys are
never written here and are never returned by the API.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import select

from app.config import Settings
from app.database.engine import session_scope
from app.database.models import Setting
from app.services.errors import ValidationError

logger = logging.getLogger(__name__)

#: Fields that may be edited through the dashboard.
EDITABLE_FIELDS: dict[str, str] = {
    "max_concurrent_recordings": "int",
    "cpu_threshold_percent": "float",
    "mem_threshold_percent": "float",
    "min_free_ram_mb": "int",
    "min_free_disk_mb": "int",
    "stop_timeout_seconds": "float",
    "recorder_quality": "str",
    "recorder_max_duration_seconds": "int",
    "delete_source_after_conversion": "bool",
}

_BOUNDS: dict[str, tuple[float, float]] = {
    "max_concurrent_recordings": (1, 32),
    "cpu_threshold_percent": (10, 100),
    "mem_threshold_percent": (10, 100),
    "min_free_ram_mb": (64, 1024 * 1024),
    "min_free_disk_mb": (128, 1024 * 1024),
    "stop_timeout_seconds": (1, 600),
    "recorder_max_duration_seconds": (0, 24 * 3600),
}


class SettingsService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def load_overrides(self) -> None:
        async with session_scope() as session:
            rows = (await session.execute(select(Setting))).scalars().all()
        applied = 0
        for row in rows:
            if row.key in EDITABLE_FIELDS:
                try:
                    setattr(self.settings, row.key, _coerce(EDITABLE_FIELDS[row.key], json.loads(row.value)))
                    applied += 1
                except Exception as exc:  # pragma: no cover - defensive
                    logger.warning("ignoring invalid stored setting %s: %s", row.key, exc)
        if applied:
            logger.info("applied %d stored setting override(s)", applied)

    async def update(self, values: dict[str, Any]) -> None:
        cleaned: dict[str, Any] = {}
        for key, value in values.items():
            if key not in EDITABLE_FIELDS or value is None:
                continue
            coerced = _coerce(EDITABLE_FIELDS[key], value)
            if key in _BOUNDS:
                low, high = _BOUNDS[key]
                if not (low <= coerced <= high):
                    raise ValidationError(f"{key} must be between {low} and {high}")
            cleaned[key] = coerced

        async with session_scope() as session:
            for key, value in cleaned.items():
                row = await session.get(Setting, key)
                if row is None:
                    session.add(Setting(key=key, value=json.dumps(value)))
                else:
                    row.value = json.dumps(value)
        for key, value in cleaned.items():
            setattr(self.settings, key, value)
        if cleaned:
            logger.info("updated settings: %s", ", ".join(cleaned))
            # A concurrency increase should take effect immediately.
            from app.events import bus, envelope

            await bus.publish(envelope("settings.updated", cleaned))

    def as_dict(self) -> dict[str, Any]:
        return {key: getattr(self.settings, key) for key in EDITABLE_FIELDS}


def _coerce(kind: str, value: Any) -> Any:
    if kind == "int":
        return int(value)
    if kind == "float":
        return float(value)
    if kind == "bool":
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)
    return str(value)
