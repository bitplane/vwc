"""Distinguish Python's UTF-8 mode from the locale used by wc."""

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from vwc import ctype


@pytest.mark.parametrize(
    "env, coerced",
    [
        ({"LC_ALL": "en_US.UTF-8"}, False),
        ({"LC_ALL": "C.UTF-8", "LANG": "C"}, False),
        ({"LANG": "C.UTF-8"}, False),
        ({"LC_CTYPE": "en_US.UTF-8", "LANG": "C"}, False),
        ({"LANG": "C", "LC_CTYPE": "C.UTF-8"}, True),
        ({"LANG": "POSIX", "LC_CTYPE": "C.utf8"}, True),
        ({"LANG": "C", "LC_CTYPE": "C.UTF-8", "PYTHONCOERCECLOCALE": "0"}, False),
    ],
)
def test_utf8_mode_by_default(monkeypatch, env, coerced):
    # Exercise the Python 3.15 startup state on older CI interpreters too.
    monkeypatch.setattr(ctype, "sys", SimpleNamespace(version_info=(3, 15), flags=SimpleNamespace(utf8_mode=1)))
    monkeypatch.setattr(ctype, "os", SimpleNamespace(environ=env))
    monkeypatch.setattr(ctype, "_startup_environ", lambda: None)
    assert ctype._was_c_locale() is coerced


def is_multibyte(env):
    """Start a real Python, as the locale is changed before any of our code runs."""
    code = "from vwc.ctype import CType; print(CType().multibyte)"
    env = {**env, "PYTHONPATH": os.pathsep.join([str(Path(ctype.__file__).parents[1]), *filter(None, sys.path)])}
    result = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, check=True)
    return result.stdout.strip() == "True"


@pytest.mark.skipif(not os.path.exists("/proc/self/environ"), reason="needs /proc")
@pytest.mark.parametrize(
    "env, multibyte",
    [
        ({}, False),
        ({"LANG": "C"}, False),
        ({"LC_ALL": "C"}, False),
        ({"LC_CTYPE": "C", "LANG": "C.UTF-8"}, False),
        ({"LC_CTYPE": "POSIX", "LANG": "C.UTF-8"}, False),
        ({"LANG": "xx_XX.UTF-8"}, False),
        ({"LC_CTYPE": "xx_XX.UTF-8", "LANG": "C.UTF-8"}, False),
        ({"LANG": "C", "PYTHONUTF8": "0"}, False),
        ({"LANG": "C", "PYTHONUTF8": "1"}, False),
        ({"LANG": "C", "PYTHONCOERCECLOCALE": "0"}, False),
        ({"LANG": "C.UTF-8"}, True),
        ({"LC_ALL": "C.UTF-8"}, True),
        ({"LC_CTYPE": "C.UTF-8"}, True),
        ({"LC_CTYPE": "C.UTF-8", "LANG": "C"}, True),
    ],
)
def test_startup_locale(env, multibyte):
    assert is_multibyte(env) is multibyte
