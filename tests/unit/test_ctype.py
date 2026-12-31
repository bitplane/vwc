"""Distinguish Python's UTF-8 mode from the locale used by wc."""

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
    assert ctype._was_c_locale() is coerced
