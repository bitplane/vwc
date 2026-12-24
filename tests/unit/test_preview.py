"""
The live preview: with stderr on a terminal, vwc shows running counts there,
without changing what goes to stdout, and clears up after itself.
"""

import os
import pty
import select
import subprocess
import sys
import time

import pytest

LINE = b"some words on a line\n"


def run_vwc(stderr_tty: bool, slow: bool) -> tuple[bytes, bytes, int]:
    """Feed vwc slowly enough for progress to show. Returns (stdout, stderr, rc)."""
    env = dict(os.environ, VWC_PLATFORM="gnu-9.7", LC_ALL="C.UTF-8")
    if stderr_tty:
        master, slave = pty.openpty()
        stderr = slave
    else:
        stderr = subprocess.PIPE

    proc = subprocess.Popen(
        [sys.executable, "-m", "vwc.main"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=stderr,
        env=env,
    )
    for _ in range(6):
        proc.stdin.write(LINE * 100)
        proc.stdin.flush()
        if slow:
            time.sleep(0.15)
    proc.stdin.close()
    stdout = proc.stdout.read()
    rc = proc.wait(timeout=30)

    if not stderr_tty:
        return stdout, proc.stderr.read(), rc

    os.close(slave)
    output = b""
    while select.select([master], [], [], 0.5)[0]:
        try:
            data = os.read(master, 4096)
        except OSError:
            break
        if not data:
            break
        output += data
    os.close(master)
    return stdout, output, rc


@pytest.mark.skipif(not hasattr(pty, "openpty"), reason="needs a pty")
def test_preview_on_terminal():
    stdout, stderr, rc = run_vwc(stderr_tty=True, slow=True)
    assert rc == 0
    assert stdout == b"    600    3000   12600\n"
    # progress lines were drawn and the last thing done was clearing them
    assert b"\r\x1b[K" in stderr
    assert stderr.endswith(b"\r\x1b[K")
    assert stderr.count(b"\r\x1b[K") >= 3


def test_no_preview_when_redirected():
    stdout, stderr, rc = run_vwc(stderr_tty=False, slow=True)
    assert rc == 0
    assert stdout == b"    600    3000   12600\n"
    assert stderr == b""
