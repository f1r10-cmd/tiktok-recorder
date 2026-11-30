"""Structured logging helpers.

Logs go to the console and to a rotating file inside ``logs/``. Basic
redaction is applied so that API keys and passwords never reach the log file.
"""

from __future__ import annotations

import logging
import logging.handlers
import re
from pathlib import Path

_REDACTIONS = [
    (re.compile(r"(api[-_]?key[\"'\s:=]+)([A-Za-z0-9_\-]{6,})", re.I), r"\1***"),
    (re.compile(r"(password[\"'\s:=]+)(\S+)", re.I), r"\1***"),
    (re.compile(r"(Bearer\s+)([A-Za-z0-9._\-]+)", re.I), r"\1***"),
]


class _RedactingFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:  # noqa: A003
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - defensive
            return True
        for pattern, repl in _REDACTIONS:
            message = pattern.sub(repl, message)
        record.msg = message
        record.args = ()
        return True


def setup_logging(logs_dir: Path, level: int = logging.INFO) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    if getattr(root, "_tr_configured", False):
        return
    root.setLevel(level)

    fmt = logging.Formatter(
        "%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    console.addFilter(_RedactingFilter())

    file_handler = logging.handlers.RotatingFileHandler(
        logs_dir / "management.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    file_handler.addFilter(_RedactingFilter())

    root.addHandler(console)
    root.addHandler(file_handler)
    root._tr_configured = True  # type: ignore[attr-defined]
