"""File-access restriction tests: path traversal, safe names, safe deletion."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.services.file_service import FileService, sanitize_name
from app.services.process_manager import ProcessManager


@pytest.fixture
def file_service(settings_factory) -> FileService:
    settings = settings_factory()
    settings.ensure_directories()
    return FileService(settings, ProcessManager())


def test_sanitize_name_neutralises_traversal():
    assert sanitize_name("../../etc/passwd") == "etc_passwd"
    assert "/" not in sanitize_name("a/b/c")
    assert "\\" not in sanitize_name("a\\b")
    assert ".." not in sanitize_name("..\\..")


def test_completed_path_stays_within_completed_tree(file_service):
    target = file_service.completed_path("../../evil", 42)
    assert target.is_relative_to(file_service.settings.completed_dir)
    assert target.name.endswith("_42.mp3")


def test_resolve_download_accepts_valid_completed_file(file_service):
    stored = file_service.completed_path("valid_user", 7)
    stored.parent.mkdir(parents=True, exist_ok=True)
    stored.write_bytes(b"\xff\xfb" + b"\x00" * 4096)

    resolved = file_service.resolve_download(str(stored))
    assert resolved == stored.resolve()


def test_resolve_download_rejects_file_outside_completed(file_service):
    settings = file_service.settings
    outside = settings.root_dir / "outside.mp3"
    outside.write_bytes(b"\xff\xfb" + b"\x00" * 2048)

    with pytest.raises(PermissionError):
        file_service.resolve_download(str(outside))


def test_resolve_download_rejects_traversal_escape(file_service):
    settings = file_service.settings
    escape = settings.completed_dir / ".." / ".." / "escape.mp3"
    with pytest.raises(PermissionError):
        file_service.resolve_download(str(escape))


def test_resolve_download_rejects_empty_path(file_service):
    with pytest.raises(FileNotFoundError):
        file_service.resolve_download("")


def test_resolve_download_missing_file_raises(file_service):
    missing = file_service.settings.completed_dir / "user" / "2026-01-01" / "nope.mp3"
    with pytest.raises(FileNotFoundError):
        file_service.resolve_download(str(missing))


def test_delete_output_refuses_path_outside_completed(file_service):
    settings = file_service.settings
    outside = settings.root_dir / "keep-me.mp3"
    outside.write_bytes(b"\xff\xfb" + b"\x00" * 2048)

    with pytest.raises(PermissionError):
        file_service.delete_output(str(outside))
    assert outside.is_file()


def test_delete_output_removes_valid_file(file_service):
    stored = file_service.completed_path("delete_me", 11)
    stored.parent.mkdir(parents=True, exist_ok=True)
    stored.write_bytes(b"\xff\xfb" + b"\x00" * 2048)

    file_service.delete_output(str(stored))
    assert not stored.exists()


def test_staging_and_log_paths_are_sanitised(file_service):
    staging = file_service.staging_file(3, "../evil", "mp4")
    assert staging.parent == file_service.settings.staging_dir
    assert ".." not in staging.name

    log = file_service.log_file(3)
    assert log.parent == file_service.settings.logs_dir / "recordings"


def test_completed_path_never_overwrites(file_service):
    first = file_service.completed_path("dup_user", 5)
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_bytes(b"x")

    second = file_service.completed_path("dup_user", 5)
    assert second != first
    assert not second.exists()


def test_short_path_is_not_treated_as_completed(file_service):
    """A relative path must not resolve inside the completed tree."""
    with pytest.raises(PermissionError):
        file_service.resolve_download("relative.mp3")


def test_is_relative_to_guard_blocks_sibling_directory(file_service, tmp_path):
    settings = file_service.settings
    sibling = Path(str(settings.completed_dir) + "_evil")
    sibling.mkdir(parents=True, exist_ok=True)
    victim = sibling / "victim.mp3"
    victim.write_bytes(b"\xff\xfb" + b"\x00" * 2048)

    with pytest.raises(PermissionError):
        file_service.resolve_download(str(victim))
