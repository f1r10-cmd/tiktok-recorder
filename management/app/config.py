"""Application configuration.

All settings can be overridden with environment variables using the ``TR_``
prefix (e.g. ``TR_PORT=9000``) or through a ``.env`` file placed next to the
workspace root. Secrets are never logged.
"""

from __future__ import annotations

import functools
import os
import shutil
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Workspace root = <root>/management/app/config.py -> parents[2]
PROJECT_ROOT = Path(__file__).resolve().parents[2]
MANAGEMENT_DIR = PROJECT_ROOT / "management"


def _candidate_tool_dirs() -> list[Path]:
    """Well-known install directories for external tools (Windows-first)."""
    dirs: list[Path] = []
    for key, parts in (
        ("ProgramFiles", ("nodejs",)),
        ("ProgramFiles(x86)", ("nodejs",)),
        ("LOCALAPPDATA", ("Programs", "nodejs")),
        ("APPDATA", ("npm",)),
    ):
        base = os.environ.get(key)
        if base:
            dirs.append(Path(base).joinpath(*parts))
    return dirs


def _resolve_executable(value: str) -> str:
    """Resolve a bare command to an absolute path when possible.

    Windows services and freshly-spawned shells frequently do not inherit an
    updated ``PATH``, which would make an installed tool look missing. Look the
    command up via ``shutil.which`` first, then fall back to the standard
    installation directories. Values that are already explicit paths are
    returned unchanged, as is any command we cannot resolve.
    """
    if not value:
        return value
    candidate = Path(value)
    if candidate.is_absolute() or candidate.parent != Path("."):
        return value
    found = shutil.which(value)
    if found:
        return found
    names = [value]
    if not value.lower().endswith(".exe"):
        names.append(f"{value}.exe")
    for directory in _candidate_tool_dirs():
        for name in names:
            exe = directory / name
            if exe.is_file():
                return str(exe)
    return value


class Settings(BaseSettings):
    """Runtime configuration for the management backend."""

    model_config = SettingsConfigDict(
        env_prefix="TR_",
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- HTTP server -----------------------------------------------------
    host: str = "127.0.0.1"
    port: int = 8787
    # Comma separated list of allowed dashboard origins (LAN mode).
    cors_origins: str = ""

    # --- Storage ---------------------------------------------------------
    root_dir: Path = PROJECT_ROOT
    data_dir: Path = PROJECT_ROOT / "data"
    recordings_dir: Path = PROJECT_ROOT / "recordings"
    logs_dir: Path = PROJECT_ROOT / "logs"
    frontend_dist: Path = PROJECT_ROOT / "frontend" / "dist"

    # --- Recorder engine (external, read-only) ---------------------------
    # Node executable used to run the recorder CLI.
    node_path: str = "node"
    # Entry point of the existing recorder inside recorder-engine/.
    recorder_entrypoint: Path = PROJECT_ROOT / "recorder-engine" / "node" / "dist" / "cli.js"
    recorder_workdir: Path = PROJECT_ROOT / "recorder-engine" / "node"
    recorder_quality: str = "origin"
    # Container produced by the engine before MP3 conversion.
    recorder_container: str = "mp4"
    # Optional TikTools API key forwarded to the recorder via env var.
    recorder_api_key: str = ""
    # Per-recording ceiling (seconds); 0 = unlimited.
    recorder_max_duration_seconds: int = 0

    # --- Media tools -----------------------------------------------------
    ffmpeg_path: str = "ffmpeg"
    ffprobe_path: str = "ffprobe"
    # Delete the staged source video once the MP3 has been validated.
    # When False the source is retained under recordings/source/.
    delete_source_after_conversion: bool = True

    # --- Concurrency / admission ----------------------------------------
    max_concurrent_recordings: int = 3
    scheduler_interval_seconds: float = 2.0
    cpu_threshold_percent: float = 90.0
    mem_threshold_percent: float = 90.0
    min_free_ram_mb: int = 512
    min_free_disk_mb: int = 2048
    # Number of consecutive over-threshold samples before blocking new starts.
    resource_breach_samples: int = 2

    # --- Process lifecycle ----------------------------------------------
    stop_timeout_seconds: float = 15.0
    # Seconds to wait for the recorder to produce the first media bytes.
    start_grace_seconds: float = 20.0

    # --- Security --------------------------------------------------------
    auth_enabled: bool = True
    admin_username: str = "admin"
    admin_password: str = "admin"
    secret_key: str = "change-me-in-env"
    session_ttl_minutes: int = 720

    @field_validator("cors_origins")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("node_path", "ffmpeg_path", "ffprobe_path")
    @classmethod
    def _resolve_tool(cls, v: str) -> str:
        return _resolve_executable(v)

    # -- Derived helpers --------------------------------------------------
    @property
    def staging_dir(self) -> Path:
        return self.recordings_dir / "staging"

    @property
    def completed_dir(self) -> Path:
        return self.recordings_dir / "completed"

    @property
    def failed_dir(self) -> Path:
        return self.recordings_dir / "failed"

    @property
    def database_path(self) -> Path:
        return self.data_dir / "management.db"

    @property
    def database_url(self) -> str:
        return f"sqlite+aiosqlite:///{self.database_path.as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        if not self.cors_origins:
            return []
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_directories(self) -> None:
        for path in (
            self.data_dir,
            self.recordings_dir,
            self.staging_dir,
            self.completed_dir,
            self.failed_dir,
            self.logs_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)


@functools.lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
