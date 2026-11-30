#!/usr/bin/env python
"""Mock recorder used by the automated test suite.

It mimics the *verified* CLI contract of the external recorder
(``node dist/cli.js <username> --out <file> --quality q --container c``) so the
management pipeline can be exercised without any TikTok account or network.

Behaviour is selected with the ``MOCK_RECORDER_MODE`` environment variable:
``success`` (default), ``offline``, ``fail``, ``ffmpeg_missing``, ``nofile``,
``slow``.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path


def main() -> int:
    argv = sys.argv[1:]
    mode = os.environ.get("MOCK_RECORDER_MODE", "success")
    out: Path | None = None
    for index, arg in enumerate(argv):
        if arg == "--out" and index + 1 < len(argv):
            out = Path(argv[index + 1])
    username = argv[0] if argv else "unknown"

    print(f"[recorder] resolving @{username} ...", flush=True)

    if mode == "offline":
        print(f"[recorder] @{username} is not currently live.", file=sys.stderr, flush=True)
        return 2
    if mode == "ffmpeg_missing":
        print("[recorder] ffmpeg is missing.", file=sys.stderr, flush=True)
        return 3
    if mode == "fail":
        print("[recorder] failed: simulated failure", file=sys.stderr, flush=True)
        return 1
    if mode == "nofile":
        print("[recorder] done. duration 0s", flush=True)
        return 0

    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"MOCKMEDIA" + b"\x00" * (64 * 1024))
        print(f"[recorder] recording -> {out}", flush=True)

    if mode == "slow":
        # Long-running recording; used to test stop/cancel/concurrency.
        time.sleep(300)
        return 0

    print(f"[recorder] done. duration 3s, file {out}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
