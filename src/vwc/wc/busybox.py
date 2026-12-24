"""
BusyBox wc, ported from coreutils/wc.c, as built against musl (Alpine).

Option errors are worded by musl's getopt; on a glibc build they would be
glibc's instead.
"""

import os

from vwc.counters import BusyBoxCounter, Counts, Wanted
from vwc.ctype import CType
from vwc.getopt import OptError, getopt_long, musl_message

from .base import WC, strerror

USAGE = """\
Usage: wc [-cmlwL] [FILE]...

Count lines, words, and bytes for FILEs (or stdin)

\t-c\tCount bytes
\t-m\tCount characters
\t-l\tCount newlines
\t-w\tCount words
\t-L\tPrint longest line length
"""


class BusyBox(WC):
    # stdio buffering, as musl's BUFSIZ. Its error messages flush stdout
    # first, like GNU's.
    stdout_capacity = 1024

    def main(self, args):
        if args[:1] == ["--help"]:
            self.exec_real(["--help"])
            self.stderr(self.banner() + USAGE)
            return 0

        options = set()
        operands = []
        for opt in getopt_long(args, "lwmcL", [], operands):
            if isinstance(opt, OptError):
                self.warn(musl_message(opt))
                self.stderr(self.banner() + USAGE)
                return 1
            options.add(opt.key)

        if not options:
            options = {"l", "w", "c"}
        self.wanted = Wanted("l" in options, "w" in options, "m" in options, "c" in options, "L" in options)
        unicode = CType().multibyte

        names: list[str | None] = operands or [None]
        # One file and one count: no padding
        self.first_format = "{:d}" if len(names) <= 1 and len(options) == 1 else "{:9d}"

        status = 0
        totals = Counts()
        for name in names:
            if name is None or name == "-":
                fd = 0
            else:
                try:
                    fd = os.open(name, os.O_RDONLY)
                except OSError as e:
                    self.warn(f"{name}: {strerror(e)}")
                    status = 1
                    continue

            counter = BusyBoxCounter(self.wanted, unicode)
            error = self.count(fd, counter, name, self.format_line)
            if fd:
                os.close(fd)
            if error:
                self.warn(f"{name if name is not None else 'standard input'}: {strerror(error)}")
                status = 1

            self.write(self.format_line(counter.counts, name))
            totals.add(counter.counts)

        if len(names) > 1:
            self.write(self.format_line(totals, "total"))

        return status

    def banner(self) -> str:
        banner = self.platform.banner or "BusyBox"
        return f"{banner} multi-call binary.\n\n"

    def format_line(self, counts: Counts, name: str | None) -> bytes:
        wanted = self.wanted
        values = [
            (wanted.lines, counts.lines),
            (wanted.words, counts.words),
            (wanted.chars, counts.chars),
            (wanted.bytes, counts.bytes),
            (wanted.max_line, counts.max_line),
        ]
        fields = [value for shown, value in values if shown]
        text = self.first_format.format(fields[0]) + "".join(f" {value:9d}" for value in fields[1:])
        out = text.encode()
        if name is not None:
            out += b" " + os.fsencode(name)
        return out + b"\n"
