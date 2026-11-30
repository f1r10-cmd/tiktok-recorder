"""Adapter around the external recorder engine.

This is the only component that knows the recorder's CLI contract. It was
derived by inspecting the real source of ``tiktool/tiktok-live-recorder``
(v1.0.7, ``node/src/cli.ts``)::

    node dist/cli.js <username> [--out file] [--quality origin] \\
         [--container mp4|flv|ts|mkv] [--max seconds] [--verbose] [--api-key K]

Exit codes emitted by the CLI: ``0`` success, ``1`` generic failure,
``2`` stream not live, ``3`` ffmpeg missing.

The recorder always produces a *video* container (MP4 by default); MP3 is
produced afterwards by the file service using FFmpeg.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from app.config import Settings
from app.services.process_manager import run_command_sync

logger = logging.getLogger(__name__)

VALID_QUALITIES = {"origin", "FULL_HD1", "HD1", "SD1", "SD2"}
VALID_CONTAINERS = {"mp4", "flv", "ts", "mkv"}

#: Recorder exit codes (from cli.ts).
EXIT_SUCCESS = 0
EXIT_GENERIC_FAILURE = 1
EXIT_NOT_LIVE = 2
EXIT_FFMPEG_MISSING = 3


@dataclass
class ComponentProbe:
    name: str
    available: bool
    detail: str | None = None
    version: str | None = None


class RecorderAdapter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    # -- validation -------------------------------------------------------
    @property
    def entrypoint(self) -> Path:
        return Path(self.settings.recorder_entrypoint)

    @property
    def workdir(self) -> Path:
        return Path(self.settings.recorder_workdir)

    def is_available(self) -> bool:
        return self.entrypoint.is_file()

    def validate_quality(self, quality: str | None) -> str:
        value = (quality or self.settings.recorder_quality or "origin").strip()
        if value not in VALID_QUALITIES:
            raise ValueError(f"invalid quality '{value}' (allowed: {sorted(VALID_QUALITIES)})")
        return value

    def validate_container(self, container: str | None) -> str:
        value = (container or self.settings.recorder_container or "mp4").strip()
        if value not in VALID_CONTAINERS:
            raise ValueError(f"invalid container '{value}' (allowed: {sorted(VALID_CONTAINERS)})")
        return value

    # -- command building -------------------------------------------------
    def build_argv(
        self,
        username: str,
        out_file: Path,
        *,
        quality: str | None = None,
        container: str | None = None,
        max_duration_seconds: int | None = None,
    ) -> list[str]:
        """Build a safe argument list (never a shell string)."""
        argv: list[str] = [
            str(self.settings.node_path),
            str(self.entrypoint),
            username,
            "--out",
            str((self.settings.root_dir / Path(out_file)).resolve() if not Path(out_file).is_absolute() else Path(out_file).resolve()),
            "--quality",
            self.validate_quality(quality),
            "--container",
            self.validate_container(container),
        ]
        max_seconds = (
            max_duration_seconds
            if max_duration_seconds is not None
            else self.settings.recorder_max_duration_seconds
        )
        if max_seconds and max_seconds > 0:
            argv += ["--max", str(int(max_seconds))]
        return argv

    def build_env(self) -> dict[str, str]:
        extra: dict[str, str] = {}
        # The CLI consumes this env var and will not prompt interactively.
        if self.settings.recorder_api_key:
            extra["TIKTOOL_API_KEY"] = self.settings.recorder_api_key
        # Force the CLI down the non-interactive path when no TTY is attached.
        extra["NODE_NO_WARNINGS"] = "1"
        from app.services.process_manager import ProcessManager

        return ProcessManager.build_env(extra)

    # -- capability probes ------------------------------------------------
    def probe_node(self) -> ComponentProbe:
        try:
            result = run_command_sync([str(self.settings.node_path), "--version"])
            if result.returncode == 0:
                version = result.stdout.decode("utf-8", "replace").strip()
                return ComponentProbe("node", True, version=version)
            return ComponentProbe("node", False, detail=result.stderr.decode("utf-8", "replace").strip())
        except FileNotFoundError:
            return ComponentProbe("node", False, detail=f"'{self.settings.node_path}' not found")
        except Exception as exc:  # pragma: no cover - defensive
            return ComponentProbe("node", False, detail=str(exc))

    def probe_entrypoint(self) -> ComponentProbe:
        if self.entrypoint.is_file():
            return ComponentProbe("recorder", True, version="1.0.7", detail=str(self.entrypoint))
        detail = (
            f"recorder entrypoint not found: {self.entrypoint} (run npm run build in recorder-engine/node)"
        )
        return ComponentProbe("recorder", False, detail=detail)

    def probe_tool(self, name: str, path: str) -> ComponentProbe:
        try:
            result = run_command_sync([path, "-version"])
            combined = (result.stdout + result.stderr).decode("utf-8", "replace")
            version = combined.splitlines()[0].strip() if combined else None
            return ComponentProbe(name, result.returncode == 0, version=version)
        except FileNotFoundError:
            return ComponentProbe(name, False, detail=f"'{path}' not found on PATH")
        except Exception as exc:  # pragma: no cover - defensive
            return ComponentProbe(name, False, detail=str(exc))

    def probe_all(self) -> list[ComponentProbe]:
        return [
            self.probe_node(),
            self.probe_entrypoint(),
            self.probe_tool("ffmpeg", self.settings.ffmpeg_path),
            self.probe_tool("ffprobe", self.settings.ffprobe_path),
        ]
