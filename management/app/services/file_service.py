"""Recording output handling: staging, MP3 conversion, validation, storage.

The external recorder writes a video container (MP4) into the staging folder.
This service extracts the audio track to MP3 with FFmpeg, validates the result
with FFprobe, then atomically moves it into the completed tree. Files are never
overwritten and unvalidated files are never exposed as completed recordings.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from app.config import Settings
from app.services.process_manager import ProcessManager, run_command_sync

logger = logging.getLogger(__name__)

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass
class ProbeResult:
    ok: bool
    duration: float | None = None
    has_audio: bool = False
    has_video: bool = False
    format_name: str | None = None
    reason: str | None = None


def sanitize_name(value: str, fallback: str = "recording") -> str:
    cleaned = _SAFE_NAME_RE.sub("_", (value or "").strip())
    cleaned = cleaned.strip("._-")
    return cleaned or fallback


class FileService:
    def __init__(self, settings: Settings, process_manager: ProcessManager) -> None:
        self.settings = settings
        self.process_manager = process_manager

    # -- staging ----------------------------------------------------------
    def staging_file(self, recording_id: int, username: str, extension: str) -> Path:
        self.settings.staging_dir.mkdir(parents=True, exist_ok=True)
        name = f"{sanitize_name(username)}_{recording_id}.{extension.lstrip('.')}"
        return self.settings.staging_dir / name

    def log_file(self, recording_id: int) -> Path:
        logs = self.settings.logs_dir / "recordings"
        logs.mkdir(parents=True, exist_ok=True)
        return logs / f"recording_{recording_id}.log"

    # -- probing ----------------------------------------------------------
    def probe(self, path: Path) -> ProbeResult:
        if not path.is_file():
            return ProbeResult(ok=False, reason="output file does not exist")
        if path.stat().st_size < 1024:
            return ProbeResult(ok=False, reason="output file is empty or too small")
        try:
            result = run_command_sync(
                [
                    str(self.settings.ffprobe_path),
                    "-v",
                    "error",
                    "-print_format",
                    "json",
                    "-show_format",
                    "-show_streams",
                    str(path),
                ],
                timeout=30.0,
            )
        except FileNotFoundError:
            return ProbeResult(ok=False, reason=f"ffprobe not found: {self.settings.ffprobe_path}")
        except Exception as exc:  # pragma: no cover - defensive
            return ProbeResult(ok=False, reason=f"ffprobe failed: {exc}")

        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace").strip().splitlines()
            reason = detail[-1] if detail else "ffprobe returned a non-zero exit code"
            return ProbeResult(ok=False, reason=reason)

        try:
            data = json.loads(result.stdout.decode("utf-8", "replace"))
        except json.JSONDecodeError as exc:
            return ProbeResult(ok=False, reason=f"invalid ffprobe output: {exc}")

        streams = data.get("streams", [])
        has_audio = any(s.get("codec_type") == "audio" for s in streams)
        has_video = any(s.get("codec_type") == "video" for s in streams)
        duration_raw = data.get("format", {}).get("duration")
        try:
            duration = float(duration_raw) if duration_raw is not None else None
        except (TypeError, ValueError):
            duration = None
        fmt = data.get("format", {}).get("format_name")

        if not has_audio:
            return ProbeResult(
                ok=False,
                duration=duration,
                has_video=has_video,
                format_name=fmt,
                reason="no audio stream found in output",
            )
        if duration is not None and duration <= 0:
            return ProbeResult(
                ok=False,
                duration=duration,
                has_audio=has_audio,
                has_video=has_video,
                format_name=fmt,
                reason="audio duration is zero",
            )
        return ProbeResult(
            ok=True, duration=duration, has_audio=has_audio, has_video=has_video, format_name=fmt
        )

    # -- conversion -------------------------------------------------------
    async def convert_to_mp3(self, source: Path, destination: Path, key: str) -> tuple[bool, str | None]:
        """Extract/transcode audio from ``source`` to MP3 at ``destination``."""
        if destination.exists():
            destination.unlink(missing_ok=True)
        destination.parent.mkdir(parents=True, exist_ok=True)
        log_path = self.settings.logs_dir / "ffmpeg" / f"{sanitize_name(key)}.log"

        argv = [
            str(self.settings.ffmpeg_path),
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(source),
            "-vn",
            "-c:a",
            "libmp3lame",
            "-q:a",
            "2",
            str(destination),
        ]
        try:
            await self.process_manager.spawn(
                key=key,
                argv=argv,
                cwd=self.settings.root_dir,
                env=ProcessManager.build_env(),
                log_path=log_path,
            )
        except Exception as exc:
            return False, f"could not start ffmpeg: {exc}"

        try:
            code = await asyncio.wait_for(self.process_manager.wait(key), timeout=1800)
        except TimeoutError:
            await self.process_manager.terminate(key, timeout=10.0)
            return False, "ffmpeg conversion timed out"

        if code != 0 or not destination.is_file():
            reason = "ffmpeg conversion failed"
            try:
                tail = log_path.read_text(encoding="utf-8", errors="replace").strip().splitlines()
                if tail:
                    reason = tail[-1][:300]
            except Exception:  # pragma: no cover - defensive
                pass
            destination.unlink(missing_ok=True)
            return False, reason
        return True, None

    # -- finalisation -----------------------------------------------------
    def completed_path(self, username: str, recording_id: int, when: datetime | None = None) -> Path:
        when = when or datetime.now(UTC)
        day = when.strftime("%Y-%m-%d")
        stamp = when.strftime("%Y%m%d_%H%M%S")
        target_dir = self.settings.completed_dir / sanitize_name(username) / day
        target_dir.mkdir(parents=True, exist_ok=True)
        base = f"{sanitize_name(username)}_{stamp}_{recording_id}.mp3"
        return self._unique_path(target_dir, base)

    @staticmethod
    def _unique_path(directory: Path, filename: str) -> Path:
        candidate = directory / filename
        if not candidate.exists():
            return candidate
        stem = Path(filename).stem
        suffix = Path(filename).suffix
        index = 1
        while True:
            candidate = directory / f"{stem}_{index}{suffix}"
            if not candidate.exists():
                return candidate
            index += 1

    def move_validated(self, staged: Path, target: Path) -> Path:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(staged), str(target))
        return target

    def archive_source(self, staged: Path, recording_id: int) -> Path | None:
        """Retain the original recorder output (video container) for reference."""
        if not staged or not staged.exists():
            return None
        target_dir = self.settings.recordings_dir / "source"
        target_dir.mkdir(parents=True, exist_ok=True)
        target = self._unique_path(target_dir, f"{staged.stem}_{recording_id}{staged.suffix}")
        try:
            shutil.move(str(staged), str(target))
            return target
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("could not archive source output %s: %s", staged, exc)
            return None

    def archive_failed(self, staged: Path, recording_id: int) -> Path | None:
        if not staged or not staged.exists():
            return None
        target_dir = self.settings.failed_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        target = self._unique_path(target_dir, f"{staged.stem}_{recording_id}{staged.suffix}")
        try:
            shutil.move(str(staged), str(target))
            return target
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("could not archive failed output %s: %s", staged, exc)
            return None

    # -- downloads / deletion --------------------------------------------
    def resolve_download(self, stored_path: str) -> Path:
        """Resolve a stored output path, rejecting anything outside completed/."""
        if not stored_path:
            raise FileNotFoundError("recording has no output file")
        candidate = Path(stored_path).resolve()
        root = self.settings.completed_dir.resolve()
        if not candidate.is_relative_to(root):
            raise PermissionError("requested file is outside the recordings directory")
        if not candidate.is_file():
            raise FileNotFoundError("recording file no longer exists on disk")
        return candidate

    def delete_output(self, stored_path: str) -> None:
        path = self.resolve_download(stored_path)
        path.unlink()

    @staticmethod
    def file_size(path: Path) -> int:
        try:
            return path.stat().st_size
        except OSError:
            return 0
