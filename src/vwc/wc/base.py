"""
What all the wc implementations share: reading input while showing
progress, buffered output, error messages and handing off to the real wc.
"""

import os
import shutil
import sys
import time

from vwc.counters import Counter, Counts
from vwc.platform import Platform

BUFSIZE = 128 * 1024
PROGRESS_INTERVAL = 0.2


class Output:
    """
    stdout, buffered the way the real tool's C library would buffer it, so
    stdout and stderr interleave the same way when they go to one place.

    capacity=None means line buffered (GNU sets this explicitly); a number
    means fully buffered with that buffer size. A terminal is always line
    buffered.
    """

    def __init__(self, fd: int = 1, capacity: int | None = None):
        self.fd = fd
        self.buffer = bytearray()
        self.capacity = None if os.isatty(fd) else capacity

    def write(self, data: bytes):
        if self.capacity is None:
            self.buffer += data
            if b"\n" in data:
                self.flush()
        elif len(self.buffer) + len(data) > self.capacity:
            self.buffer += data
            self.flush()
        else:
            self.buffer += data

    def flush(self):
        data = bytes(self.buffer)
        self.buffer.clear()
        while data:
            data = data[os.write(self.fd, data) :]


class Progress:
    """The live preview: the current counts on stderr, if it's a terminal."""

    def __init__(self):
        self.enabled = os.isatty(2)
        self.last = time.monotonic()
        self.shown = False

    def update(self, line: bytes):
        now = time.monotonic()
        if now - self.last < PROGRESS_INTERVAL:
            return
        self.last = now
        columns = shutil.get_terminal_size().columns
        os.write(2, b"\r\033[K" + line[: max(columns - 1, 1)])
        self.shown = True

    def clear(self):
        if self.shown:
            os.write(2, b"\r\033[K")
            self.shown = False


class WC:
    """Base class for wc implementations."""

    # Output buffer size when stdout isn't a terminal; None = line buffered
    stdout_capacity: int | None = None

    def __init__(self, platform: Platform):
        self.platform = platform
        self.prog = os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else "wc"
        self.stdout = Output(1, self.stdout_capacity)
        self.progress = Progress()

    def main(self, args: list[str]) -> int:
        raise NotImplementedError

    def run(self, args: list[str]) -> int:
        try:
            return self.main(args)
        finally:
            self.progress.clear()
            self.stdout.flush()

    # Messages

    def write(self, text: str | bytes):
        self.stdout.write(encode(text))

    def warn(self, message: str | bytes):
        """Print 'prog: message' to stderr."""
        self.stderr(encode(self.prog) + b": " + encode(message) + b"\n")

    def stderr(self, text: str | bytes):
        self.flush_before_error()
        self.progress.clear()
        os.write(2, encode(text))

    def flush_before_error(self):
        """GNU's error() flushes stdout before writing to stderr."""
        self.stdout.flush()

    def exec_real(self, args: list[str]) -> None:
        """
        Become the real wc. Used for --help and --version, whose text depends
        on how the platform's wc was built, so can't be reproduced reliably.
        Returns if there isn't one to run.
        """
        if not self.platform.path:
            return
        self.stdout.flush()
        os.execv(self.platform.path, [self.prog, *args])

    # Reading

    def count(self, fd: int, counter: Counter, label: bytes | None, format_line) -> OSError | None:
        """
        Read everything from fd into the counter, showing progress. Returns
        the error that stopped the read, if any.
        """
        error = None
        progress = self.progress if self.progress.enabled else None
        while True:
            try:
                data = os.read(fd, BUFSIZE)
            except OSError as e:
                error = e
                break
            if not data:
                break
            counter.feed(data)
            if progress:
                snapshot = Counts(**vars(counter.counts))
                snapshot.max_line = max(snapshot.max_line, counter.line_pos)
                progress.update(format_line(snapshot, label).rstrip(b"\n"))
        counter.finish()
        self.progress.clear()
        return error


def encode(text: str | bytes) -> bytes:
    """Text to bytes, giving file names back their original bytes."""
    if isinstance(text, bytes):
        return text
    return os.fsencode(text)


def strerror(error: OSError) -> str:
    return os.strerror(error.errno) if error.errno else str(error)


# Characters that need quoting for the shell, after gnulib's quotearg
SHELL_SPECIAL = set("\t\n !\"$&'()*;<>?[\\]^`{|}")


def quote_shell(name: str, always: bool = False, multibyte: bool = True) -> str:
    """
    Quote a file name for a message the way GNU's quotef (shell-escape) and
    quoteaf (shell-escape-always) do.
    """

    def printable(c: str) -> bool:
        if 0xDC80 <= ord(c) <= 0xDCFF:
            return False
        if ord(c) >= 0x80:
            return multibyte and c.isprintable()
        return c.isprintable()

    needs_quoting = always or not name or name[0] in "#~" or any(c in SHELL_SPECIAL or not printable(c) for c in name)
    if not needs_quoting:
        return name

    # Runs of printable characters go in '...', others in $'...'
    out = []
    run, run_printable = "", True
    for c in name + "\0":
        is_printable = printable(c) if c != "\0" else not run_printable
        if run and (is_printable != run_printable or c == "\0"):
            if run_printable:
                out.append("'" + run.replace("'", "'\\''") + "'")
            else:
                out.append("$'" + "".join(escape_char(x) for x in run) + "'")
            run = ""
        run += c
        run_printable = is_printable
    return "".join(out) or "''"


def escape_char(c: str) -> str:
    """A character as a $'...' escape."""
    named = {"\a": "\\a", "\b": "\\b", "\t": "\\t", "\n": "\\n", "\v": "\\v", "\f": "\\f", "\r": "\\r"}
    if c in named:
        return named[c]
    return "".join(f"\\{b:03o}" for b in os.fsencode(c))
