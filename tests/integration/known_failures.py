"""
Known differences between vwc and a target's wc.

Each entry marks matching tests as expected to fail (strictly: once it's
fixed, the test fails until the entry is removed). Script, target and
locale are glob patterns.
"""

from fnmatch import fnmatch

KNOWN_FAILURES = [
    # (script, target, locale, reason)
]


def known_failure(script: str, target: str, locale: str) -> str | None:
    """The reason a test is expected to fail, or None."""
    for script_glob, target_glob, locale_glob, reason in KNOWN_FAILURES:
        if fnmatch(script, script_glob) and fnmatch(target, target_glob) and fnmatch(locale, locale_glob):
            return reason
    return None
