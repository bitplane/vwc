"""
Work out which wc we're impersonating, and which version of it.

We find the first real `wc` on the PATH (skipping ourselves) and read its
binary for an identifying string, rather than running it, so that nothing
gets executed just to count some lines.

Set VWC_PLATFORM to override, e.g. "gnu-9.4", "busybox-1.37", "uutils-0.10",
"freebsd", "macos", "openbsd" or "netbsd" ("bsd" is the current OS's flavour).
"""

import mmap
import os
import platform as _platform
import re
import sys
from dataclasses import dataclass, field

FAMILIES = ("gnu", "busybox", "uutils", "bsd")

# VWC_PLATFORM names for BSD flavours, and the OS they're from
BSD_SYSTEMS = {"freebsd": "FreeBSD", "macos": "Darwin", "darwin": "Darwin", "openbsd": "OpenBSD", "netbsd": "NetBSD"}


@dataclass(frozen=True)
class Platform:
    family: str
    version: tuple[int, ...] = ()
    # The real wc, if we found one
    path: str | None = None
    # BusyBox's banner, e.g. "BusyBox v1.37.0 (2026-01-10 15:38:28 UTC)"
    banner: str = ""
    # The OS, for BSD flavours
    system: str = field(default_factory=_platform.system)

    def at_least(self, *version: int) -> bool:
        """
        Is this at least the given version? Unknown versions are assumed to be
        the newest, because that's what someone without a version string is
        most likely to have.
        """
        return not self.version or self.version >= version


def parse_version(text: str | bytes) -> tuple[int, ...]:
    if isinstance(text, bytes):
        text = text.decode("ascii", "replace")
    return tuple(int(part) for part in text.split(".") if part.isdigit())


def is_self(path: str) -> bool:
    """Is this `wc` actually us?"""
    try:
        if sys.argv and sys.argv[0] and os.path.realpath(path) == os.path.realpath(sys.argv[0]):
            return True
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return True
    # A Python entry point script for vwc
    return head.startswith(b"#!") and b"vwc" in head


def find_real_wc() -> str | None:
    """The first wc on the PATH that isn't vwc."""
    for directory in os.environ.get("PATH", os.defpath).split(os.pathsep):
        candidate = os.path.join(directory or ".", "wc")
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK) and not is_self(candidate):
            return candidate
    return None


# "BusyBox v1.37.0 (2026-01-10 15:38:28 UTC)"
BUSYBOX = re.compile(rb"BusyBox v(\d+(?:\.\d+)+)(?: \([^)\x00\n]*\))?")
# uutils puts "(uutils coreutils) 0.10.0" in every utility's version text
UUTILS = re.compile(rb"uutils coreutils\) (\d+(?:\.\d+)+)")
# GNU's version is a bare string like "9.4\0". Skip symbol versions like
# GLIBC_2.34 and compiler banners like "GCC: (Alpine 15.2.0) 15.2.0".
GNU_VERSION = re.compile(rb"[^0-9._A-Za-z) ](\d{1,2}\.\d{1,2}(?:\.\d{1,3})?)\x00")


def identify(path: str) -> Platform | None:
    """Identify a wc binary from the strings inside it."""
    try:
        with open(os.path.realpath(path), "rb") as f:
            data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    except (OSError, ValueError):
        return None

    with data:
        if data.find(b"uutils coreutils") != -1:
            match = UUTILS.search(data)
            return Platform("uutils", parse_version(match.group(1)) if match else (), path)

        if data.find(b"BusyBox v") != -1:
            # Prefer the banner with the build date in it
            matches = sorted(BUSYBOX.finditer(data), key=lambda m: len(m.group(0)), reverse=True)
            if matches:
                version = parse_version(matches[0].group(1))
                return Platform("busybox", version, path, banner=matches[0].group(0).decode("ascii", "replace"))

        if data.find(b"GNU coreutils") != -1:
            match = GNU_VERSION.search(data)
            return Platform("gnu", parse_version(match.group(1)) if match else (), path)

    return None


def from_environment() -> Platform | None:
    """VWC_PLATFORM=family[-version]"""
    value = os.environ.get("VWC_PLATFORM", "").strip().lower()
    if not value:
        return None
    family, _, version = value.partition("-")
    if family in BSD_SYSTEMS:
        return Platform("bsd", parse_version(version), find_real_wc(), system=BSD_SYSTEMS[family])
    if family not in FAMILIES:
        return None
    banner = f"BusyBox v{version}" if family == "busybox" and version else ""
    return Platform(family, parse_version(version), find_real_wc(), banner=banner)


def detect() -> Platform:
    """Which wc should we be?"""
    override = from_environment()
    if override:
        return override

    path = find_real_wc()
    if path:
        found = identify(path)
        if found:
            return found

    system = _platform.system()
    if system in ("Darwin", "FreeBSD", "OpenBSD", "NetBSD", "DragonFly"):
        return Platform("bsd", path=path)

    return Platform("gnu", path=path)
