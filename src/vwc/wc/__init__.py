"""
wc implementations, one per family of real wc.
"""

from vwc.platform import Platform, detect

from .base import WC


def get_wc(platform: Platform | None = None) -> WC:
    """The wc implementation that matches this platform."""
    platform = platform or detect()

    if platform.family == "busybox":
        from .busybox import BusyBox

        return BusyBox(platform)

    if platform.family == "uutils":
        from .uutils import Uutils

        return Uutils(platform)

    if platform.family == "bsd":
        from .bsd import BSD

        return BSD(platform)

    from .gnu import GNU

    return GNU(platform)


__all__ = ["get_wc", "WC"]
