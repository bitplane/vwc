"""Working out which wc we are, from fake binaries."""

import os
import stat

import pytest

from vwc import platform as vplatform
from vwc.platform import Platform, find_real_wc, identify


def write_binary(path, content: bytes):
    path.write_bytes(b"\x7fELF" + b"\x00" * 64 + content + b"\x00" * 64)
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


@pytest.mark.parametrize(
    "content, family, version",
    [
        # GLIBC symbol versions and the GCC banner aren't the version
        (b"GLIBC_2.34\x00GCC: (Alpine 15.2.0) 15.2.0\x00GNU coreutils\x00\xe0?9.4\x00", "gnu", (9, 4)),
        (b"GNU coreutils\x00\x00Paul Rubin\x009.11\x00clLmw", "gnu", (9, 11)),
        (b"GNU coreutils\x00no version here", "gnu", ()),
        (b"BusyBox v1.37.0\x00BusyBox v1.37.0 (2026-01-10 15:38:28 UTC)\x00", "busybox", (1, 37, 0)),
        # uutils mentions GNU coreutils too
        (b"GNU coreutils\x00(uutils coreutils) 0.10.0wc-help", "uutils", (0, 10, 0)),
    ],
)
def test_identify(tmp_path, content, family, version):
    found = identify(str(write_binary(tmp_path / "wc", content)))
    assert found.family == family
    assert found.version == version


def test_busybox_banner(tmp_path):
    found = identify(str(write_binary(tmp_path / "wc", b"BusyBox v1.36.1 (2024-06-12 11:52:11 UTC)\x00")))
    assert found.banner == "BusyBox v1.36.1 (2024-06-12 11:52:11 UTC)"


def test_identify_unknown(tmp_path):
    assert identify(str(write_binary(tmp_path / "wc", b"nothing to see"))) is None
    assert identify(str(tmp_path / "missing")) is None


def test_find_real_wc_skips_vwc(tmp_path, monkeypatch):
    ours = tmp_path / "ours"
    ours.mkdir()
    (ours / "wc").write_text("#!/usr/bin/python3\nfrom vwc.main import main\n")
    (ours / "wc").chmod(0o755)

    real = tmp_path / "real"
    real.mkdir()
    write_binary(real / "wc", b"GNU coreutils\x00")

    monkeypatch.setenv("PATH", f"{ours}{os.pathsep}{real}")
    assert find_real_wc() == str(real / "wc")


def test_find_real_wc_skips_argv0(tmp_path, monkeypatch):
    """When we're run through a symlink called wc, that wc is us."""
    first = tmp_path / "first"
    first.mkdir()
    write_binary(first / "wc", b"BusyBox v1.37.0\x00")
    monkeypatch.setattr("sys.argv", [str(first / "wc")])
    monkeypatch.setenv("PATH", str(first))
    assert find_real_wc() is None


def test_environment_override(monkeypatch):
    monkeypatch.setenv("VWC_PLATFORM", "busybox-1.36")
    found = vplatform.detect()
    assert found.family == "busybox"
    assert found.version == (1, 36)


def test_at_least():
    assert Platform("gnu", (9, 4)).at_least(9, 2)
    assert not Platform("gnu", (9, 4)).at_least(9, 5)
    # unknown is assumed to be the newest
    assert Platform("gnu").at_least(99)
