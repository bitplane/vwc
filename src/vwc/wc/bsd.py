"""
The BSDs' wc, ported from their usr.bin/wc/wc.c:

  FreeBSD  also macOS (text_cmds) and DragonFly, which are derived from it
  NetBSD   no fstat shortcut for -c with -l, skips undecodable bytes
  OpenBSD  no -L, has -h for human readable sizes, -m doesn't override -c
"""

import errno
import os
import stat

from vwc.counters import BSDCounter, Counts, NetBSDCounter, OpenBSDCounter, Wanted
from vwc.ctype import CType
from vwc.getopt import OptError, getopt_long

from .base import WC, strerror


class BSD(WC):
    """FreeBSD, macOS and DragonFly."""

    # stdio buffering when stdout isn't a terminal
    stdout_capacity = 4096
    shortopts = "clmwL"
    bad_option = "illegal option -- {}"
    open_error = "{name}: open: {error}"

    def flush_before_error(self):
        """warn(3) doesn't flush stdout."""

    @property
    def usage(self) -> str:
        if self.platform.system == "Darwin":
            return "usage: wc [-Lclmw] [file ...]"
        return "usage: wc [-c | -m] [-Llw] [file ...]"

    def main(self, args):
        self.ctype = CType()
        operands: list[str] = []
        options = []
        # BSD getopt stops at the first operand
        for opt in getopt_long(args, self.shortopts, [], operands, permute=False):
            if isinstance(opt, OptError):
                self.warn(self.bad_option.format(opt.text if opt.kind == "invalid" else "-"))
                self.stderr(self.usage + "\n")
                return 1
            options.append(opt.key)
        self.setup(options)

        totals = Counts()
        status = 0
        for name in operands or [None]:
            counts, failed = self.cnt(name)
            if failed:
                status = 1
            if counts is not None:
                totals.add(counts)

        if len(operands) > 1:
            self.write(self.format_line(totals, "total"))
        return status

    def setup(self, options: list[str]):
        """Work out what to count from the options."""
        lines = words = chars = multi = longest = False
        for key in options:
            if key == "l":
                lines = True
            elif key == "w":
                words = True
            elif key == "c":
                chars, multi = True, False
            elif key == "m":
                chars, multi = False, True
            elif key == "L":
                longest = True
        if not (lines or words or chars or multi or longest):
            lines = words = chars = True
        # multi: the character column is characters, not bytes
        self.multi = multi
        self.wanted = Wanted(lines, words, chars or multi, False, longest)

    def open(self, name: str | None) -> int | None:
        if name is None:
            return 0
        try:
            return os.open(name, os.O_RDONLY)
        except OSError as e:
            self.warn(self.open_error.format(name=name, error=strerror(e)))
            return None

    def file_size(self, fd: int, label: str) -> int | None:
        """A file's size, if -c can use it instead of reading the file."""
        try:
            st = os.fstat(fd)
        except OSError as e:
            self.warn(f"{label}: fstat: {strerror(e)}")
            raise
        # FreeBSD: pseudo-filesystems advertise a zero size
        if stat.S_ISREG(st.st_mode) and (st.st_size > 0 or self.platform.system == "Darwin"):
            return st.st_size
        return None

    def cnt(self, name: str | None) -> tuple[Counts | None, bool]:
        """Count a file, returning its counts (if printed) and whether it failed."""
        label = name if name is not None else "stdin"
        fd = self.open(name)
        if fd is None:
            return None, True
        try:
            wanted = self.wanted
            decode = self.multi and self.ctype.multibyte
            if not (wanted.words or decode or wanted.lines or wanted.max_line):
                try:
                    size = self.file_size(fd, label)
                except OSError:
                    return None, True
                if size is not None:
                    counts = Counts(chars=size, bytes=size)
                    self.write(self.format_line(counts, name))
                    return counts, False

            def warn_invalid():
                self.warn(f"{label}: {os.strerror(errno.EILSEQ)}")

            counter = BSDCounter(wanted, self.ctype, decode, warn_invalid)
            error = self.count(fd, counter, name, self.format_line)
            if error:
                self.warn(f"{label}: read: {strerror(error)}")
                return None, True
            self.write(self.format_line(counter.counts, name))
            return counter.counts, False
        finally:
            if fd:
                os.close(fd)

    def columns(self, counts: Counts) -> list[int]:
        wanted = self.wanted
        columns = []
        if wanted.lines:
            columns.append(counts.lines)
        if wanted.words:
            columns.append(counts.words)
        if wanted.chars:
            columns.append(counts.chars if self.multi else counts.bytes)
        if wanted.max_line:
            columns.append(counts.max_line)
        return columns

    def format_line(self, counts: Counts, name: str | None) -> bytes:
        data = "".join(f" {n:7d}" for n in self.columns(counts)).encode()
        if name is not None:
            data += b" " + os.fsencode(name)
        return data + b"\n"


class NetBSD(BSD):
    """
    NetBSD decodes whenever it counts characters, words or line lengths,
    complaining about (and skipping) every undecodable byte, with exit
    status 1. Read errors are reported, but the file's counts still printed.
    """

    bad_option = "unknown option -- {}"
    open_error = "{name}: {error}"
    usage = "usage: wc [-c | -m] [-Llw] [file ...]"

    def cnt(self, name):
        label = name if name is not None else "<stdin>"
        fd = self.open(name)
        if fd is None:
            return None, True
        failed = False

        def warn_invalid():
            nonlocal failed
            self.warn(f"{label}: invalid byte sequence")
            failed = True

        def warn_incomplete():
            nonlocal failed
            self.warn(f"{label}: incomplete multibyte character")
            failed = True

        try:
            wanted = self.wanted
            if not (wanted.words or wanted.max_line or wanted.lines or self.multi):
                # Only bytes: a regular file, link or directory's size will do
                try:
                    st = os.fstat(fd)
                except OSError as e:
                    self.warn(f"{label}: {strerror(e)}")
                    st = None
                    failed = True
                if (
                    st is not None
                    and st.st_size
                    and stat.S_IFMT(st.st_mode) in (stat.S_IFREG, stat.S_IFLNK, stat.S_IFDIR)
                ):
                    counts = Counts(chars=st.st_size, bytes=st.st_size)
                    self.write(self.format_line(counts, name))
                    return counts, failed
                if st is None:
                    counts = Counts()
                    self.write(self.format_line(counts, name))
                    return counts, failed

            decode = self.ctype.multibyte and (self.multi or wanted.words or wanted.max_line)
            counter = NetBSDCounter(wanted, self.ctype, decode, warn_invalid, warn_incomplete if self.multi else None)
            error = self.count(fd, counter, name, self.format_line)
            if error:
                self.warn(f"{label}: {strerror(error)}")
                failed = True
            self.write(self.format_line(counter.counts, name))
            return counter.counts, failed
        finally:
            if fd:
                os.close(fd)


class OpenBSD(BSD):
    """
    OpenBSD has -h for human readable sizes but no -L. -m only decodes in a
    multibyte locale, and -c doesn't undo it.
    """

    shortopts = "lwchm"
    bad_option = "unknown option -- {}"
    open_error = "{name}: {error}"
    usage = "usage: wc [-c | -m] [-hlw] [file ...]"

    def setup(self, options):
        lines = words = chars = False
        self.decode = self.human = False
        for key in options:
            if key == "l":
                lines = True
            elif key == "w":
                words = True
            elif key in "cm":
                chars = True
                if key == "m" and self.ctype.multibyte:
                    self.decode = True
            elif key == "h":
                self.human = True
        if not (lines or words or chars):
            lines = words = chars = True
        self.multi = self.decode
        self.wanted = Wanted(lines, words, chars, False, False)

    def cnt(self, name):
        label = name if name is not None else "(stdin)"
        fd = self.open(name)
        if fd is None:
            return None, True
        failed = False
        try:
            wanted = self.wanted
            if not (self.decode or wanted.words or wanted.lines):
                # Only bytes: a regular file or directory's size will do
                try:
                    st = os.fstat(fd)
                except OSError as e:
                    self.warn(f"{label}: {strerror(e)}")
                    counts = Counts()
                    self.write(self.format_line(counts, name))
                    return counts, True
                if stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode):
                    counts = Counts(chars=st.st_size, bytes=st.st_size)
                    self.write(self.format_line(counts, name))
                    return counts, False

            counter = OpenBSDCounter(wanted, self.ctype, self.decode)
            error = self.count(fd, counter, name, self.format_line)
            if error:
                self.warn(f"{label}: {strerror(error)}")
                failed = True
            self.write(self.format_line(counter.counts, name))
            return counter.counts, failed
        finally:
            if fd:
                os.close(fd)

    def format_line(self, counts, name):
        if self.human:
            data = "".join(f"{format_scaled(n):>7}" for n in self.columns(counts)).encode()
        else:
            data = "".join(f" {n:7d}" for n in self.columns(counts)).encode()
        if name is not None:
            data += b" " + os.fsencode(name)
        return data + b"\n"


def format_scaled(count: int) -> str:
    """
    OpenBSD's fmt_scaled(3): one decimal place below 100 units, then a
    whole number. wc's counts are never negative.
    """
    suffixes = "BKMGTPE"
    unit = 0
    while count >= 1024 ** (unit + 1) and unit < len(suffixes) - 1:
        unit += 1
    scale = 1024**unit
    whole = count // scale
    fraction = 0 if unit == 0 else ((count % scale) // (scale // 1024) * 10 + 512) // 1024
    if fraction >= 10:
        whole += 1
        fraction = 0
    if whole == 0:
        return "0B"
    if unit == 0 or whole >= 100:
        if fraction >= 5:
            whole += 1
        return f"{whole}{suffixes[unit]}"
    return f"{whole}.{fraction}{suffixes[unit]}"


def get_bsd(platform) -> BSD:
    """The right flavour of BSD wc."""
    if platform.system == "NetBSD":
        return NetBSD(platform)
    if platform.system == "OpenBSD":
        return OpenBSD(platform)
    return BSD(platform)
