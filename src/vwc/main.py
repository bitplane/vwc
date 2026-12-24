"""
Main entry point for vwc.
"""

import signal
import sys

from vwc.wc import get_wc


def main() -> int:
    """Run as whichever wc this platform has."""
    # Die quietly on a broken pipe, like the real thing
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)

    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda s, _f: sys.exit(128 + s))

    try:
        return get_wc().run(sys.argv[1:])
    except KeyboardInterrupt:
        sys.stderr.write("\n")
        return 130


if __name__ == "__main__":
    sys.exit(main())
