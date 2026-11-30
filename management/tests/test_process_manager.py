"""Process manager tests using real child processes (no recorder involved)."""

from __future__ import annotations

import sys

import pytest

from app.services.process_manager import ProcessManager, ProcessStartError


async def test_spawn_captures_output_and_exit_code(tmp_path):
    script = tmp_path / "child.py"
    script.write_text(
        "import sys, time\n"
        "print('stdout-line')\n"
        "print('stderr-line', file=sys.stderr)\n"
        "time.sleep(0.05)\n"
        "sys.exit(7)\n",
        encoding="utf-8",
    )
    pm = ProcessManager()
    log = tmp_path / "child.log"
    running = await pm.spawn("child-1", [sys.executable, str(script)], tmp_path, pm.build_env(), log)
    assert running.pid > 0
    code = await pm.wait("child-1")
    assert code == 7
    content = log.read_text(encoding="utf-8", errors="replace")
    assert "stdout-line" in content
    assert "stderr-line" in content
    assert pm.active_count == 0


async def test_missing_executable_raises(tmp_path):
    pm = ProcessManager()
    with pytest.raises(ProcessStartError):
        await pm.spawn(
            "child-2",
            [str(tmp_path / "does-not-exist.exe")],
            tmp_path,
            pm.build_env(),
            tmp_path / "x.log",
        )


async def test_terminate_running_process(tmp_path):
    script = tmp_path / "sleeper.py"
    script.write_text("import time\ntime.sleep(120)\n", encoding="utf-8")
    pm = ProcessManager()
    await pm.spawn("child-3", [sys.executable, str(script)], tmp_path, pm.build_env(), tmp_path / "s.log")
    assert pm.is_alive("child-3")

    await pm.terminate("child-3", timeout=10.0, grace_period=1.0)
    assert not pm.is_alive("child-3")
    assert pm.active_count == 0


async def test_shutdown_terminates_all_children(tmp_path):
    script = tmp_path / "sleeper2.py"
    script.write_text("import time\ntime.sleep(120)\n", encoding="utf-8")
    pm = ProcessManager()
    for index in range(3):
        await pm.spawn(
            f"child-{index}",
            [sys.executable, str(script)],
            tmp_path,
            pm.build_env(),
            tmp_path / f"log-{index}.txt",
        )
    assert pm.active_count == 3
    await pm.shutdown()
    assert pm.active_count == 0


async def test_duplicate_key_rejected(tmp_path):
    script = tmp_path / "quick.py"
    script.write_text("import time\ntime.sleep(1)\n", encoding="utf-8")
    pm = ProcessManager()
    await pm.spawn("dup", [sys.executable, str(script)], tmp_path, pm.build_env(), tmp_path / "d.log")
    with pytest.raises(RuntimeError):
        await pm.spawn("dup", [sys.executable, str(script)], tmp_path, pm.build_env(), tmp_path / "d2.log")
    await pm.shutdown()
