"""Ctrl+D on a terminal should end input exactly when the real wc thinks it does."""

import os
import select
import shutil
import subprocess
import sys
import termios
from pathlib import Path

import pytest

import vwc

SCENARIOS = {
    "empty": [b"\x04"],
    "newline": [b"one two\n\x04"],
    # EOF after text delivers the pending text, rather than ending stdin
    "partial": [b"one two\x04", b"\x04"],
    "continue": [b"one two\x04", b"more\n\x04"],
}


def run_on_terminal(command, env, writes):
    master, slave = os.openpty()
    settings = termios.tcgetattr(slave)
    settings[3] = (settings[3] | termios.ICANON) & ~termios.ECHO
    settings[6][termios.VEOF] = b"\x04"
    termios.tcsetattr(slave, termios.TCSANOW, settings)
    process = subprocess.Popen(command, stdin=slave, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    os.close(slave)
    try:
        for text in writes[:-1]:
            os.write(master, text)
            assert not select.select([process.stdout], [], [], 0.3)[0], "exited after a partial-line Ctrl+D"
        os.write(master, writes[-1])
        stdout, stderr = process.communicate(timeout=10)
        return process.returncode, stdout, stderr
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate()
        os.close(master)


@pytest.mark.parametrize("reference", ["host", "busybox"])
@pytest.mark.parametrize("scenario", SCENARIOS)
@pytest.mark.parametrize("options", [[], ["-c"], ["-m"], ["-L"]], ids=lambda options: "".join(options) or "default")
def test_ctrl_d_matches_real_wc(tmp_path, reference, scenario, options):
    real = shutil.which("busybox") if reference == "busybox" else shutil.which("gnuwc") or shutil.which("wc")
    if real is None:
        pytest.skip(f"no {reference} wc")
    if options == ["-L"] and sys.platform.startswith("openbsd"):
        pytest.skip("OpenBSD wc has no -L")

    # vwc impersonates the first wc on the PATH
    (tmp_path / "wc").symlink_to(real)
    source = str(Path(vwc.__file__).parents[1])
    env = {
        **os.environ,
        "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
        "PYTHONPATH": os.pathsep.join([source, *filter(None, sys.path)]),
    }
    env.pop("VWC_PLATFORM", None)

    expected = run_on_terminal([str(tmp_path / "wc"), *options], env, SCENARIOS[scenario])
    observed = run_on_terminal([sys.executable, "-m", "vwc.main", *options], env, SCENARIOS[scenario])
    assert observed == expected
