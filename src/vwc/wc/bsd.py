"""
BSD wc, ported from FreeBSD's usr.bin/wc/wc.c (macOS's is derived from it).

Not verified against OpenBSD or NetBSD, which differ: no -L, and different
error messages.
"""

import errno
import os
import stat

from vwc.counters import BSDCounter, Counts, Wanted
from vwc.ctype import CType
from vwc.getopt import OptError, getopt_long

from .base import WC, strerror


class BSD(WC):
    # stdio buffering when stdout isn't a terminal
    stdout_capacity = 4096

    def flush_before_error(self):
        """err(3) doesn't flush stdout."""

    def main(self, args):
        lines = words = chars = multi = longest = False
        operands = []
        # BSD getopt stops at the first operand
        for opt in getopt_long(args, "clmwL", [], operands, permute=False):
            if isinstance(opt, OptError):
                if opt.kind == "invalid":
                    self.warn(f"illegal option -- {opt.text}")
                else:
                    self.warn("illegal option -- -")
                self.stderr("usage: wc [-Lclmw] [file ...]\n")
                return 1
            if opt.key == "l":
                lines = True
            elif opt.key == "w":
                words = True
            elif opt.key == "c":
                chars, multi = True, False
            elif opt.key == "m":
                chars, multi = False, True
            elif opt.key == "L":
                longest = True

        if not (lines or words or chars or multi or longest):
            lines = words = chars = True

        self.ctype = CType()
        self.multi = multi
        self.wanted = Wanted(lines, words, chars or multi, False, longest)

        totals = Counts()
        errors = 0
        names = operands or [None]
        for name in names:
            counts = self.cnt(name)
            if counts is None:
                errors += 1
            else:
                totals.add(counts)

        if len(operands) > 1:
            self.write(self.format_line(totals, "total"))
        return 1 if errors else 0

    def cnt(self, name: str | None) -> Counts | None:
        label = name if name is not None else "stdin"
        if name is None:
            fd = 0
        else:
            try:
                fd = os.open(name, os.O_RDONLY)
            except OSError as e:
                self.warn(f"{name}: open: {strerror(e)}")
                return None

        try:
            wanted = self.wanted
            decode = self.multi and self.ctype.multibyte
            if not (wanted.words or decode) and not (wanted.lines or wanted.max_line):
                # Only counting characters: a regular file's size will do
                try:
                    st = os.fstat(fd)
                except OSError as e:
                    self.warn(f"{label}: fstat: {strerror(e)}")
                    return None
                if stat.S_ISREG(st.st_mode) and st.st_size > 0:
                    counts = Counts(chars=st.st_size)
                    self.write(self.format_line(counts, name))
                    return counts

            def warn_invalid():
                self.warn(f"{label}: {os.strerror(errno.EILSEQ)}")

            counter = BSDCounter(wanted, self.ctype, decode, warn_invalid)
            error = self.count(fd, counter, name, self.format_line)
            if error:
                self.warn(f"{label}: read: {strerror(error)}")
                return None
            self.write(self.format_line(counter.counts, name))
            return counter.counts
        finally:
            if fd:
                os.close(fd)

    def format_line(self, counts: Counts, name: str | None) -> bytes:
        wanted = self.wanted
        out = ""
        if wanted.lines:
            out += f" {counts.lines:7d}"
        if wanted.words:
            out += f" {counts.words:7d}"
        if wanted.chars:
            out += f" {counts.chars:7d}"
        if wanted.max_line:
            out += f" {counts.max_line:7d}"
        data = out.encode()
        if name is not None:
            data += b" " + os.fsencode(name)
        return data + b"\n"
