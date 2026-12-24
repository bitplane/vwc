"""
GNU coreutils wc, from 8.30 onwards.

Ported from coreutils' src/wc.c. Version differences:
  8.32  non-breaking spaces separate words (unless POSIXLY_CORRECT)
  9.0   --debug
  9.2   --total=WHEN
  9.5   any non white space is part of a word, including unprintable
        characters and encoding errors; read errors reported after counts
"""

import os
import stat
from dataclasses import dataclass

from vwc.counters import Counter, Counts, GNUOptions, GNUTextCounter, Wanted, gnu_byte_counter
from vwc.ctype import CType
from vwc.getopt import LongOption, OptError, getopt_long, glibc_message

from .base import WC, quote_shell, strerror

TOTAL_MODES = ("auto", "always", "only", "never")

# --files0-from lists bigger than this are read a name at a time
FILES0_SLURP_LIMIT = 10 * 1024 * 1024


@dataclass
class FStatus:
    """Like GNU's struct fstatus: failed > 0 means 'not looked at yet'."""

    failed: int = 1
    st: os.stat_result | None = None


class GNU(WC):
    def main(self, args):
        version = self.platform.at_least
        self.ctype = CType()
        self.posixly_correct = "POSIXLY_CORRECT" in os.environ

        longopts = [
            LongOption("bytes"),
            LongOption("chars"),
            LongOption("lines"),
            LongOption("words"),
            *([LongOption("debug")] if version(9, 0) else []),
            LongOption("files0-from", True),
            LongOption("max-line-length"),
            *([LongOption("total", True)] if version(9, 2) else []),
            LongOption("help"),
            LongOption("version"),
        ]

        lines = words = chars = bytes_ = max_line = False
        files_from = None
        self.total_mode = "auto"
        operands = []

        for opt in getopt_long(args, "clLmw", longopts, operands, permute=not self.posixly_correct):
            if isinstance(opt, OptError):
                self.warn(glibc_message(opt))
                return self.usage_error()
            key = opt.key
            if key in ("c", "bytes"):
                bytes_ = True
            elif key in ("m", "chars"):
                chars = True
            elif key in ("l", "lines"):
                lines = True
            elif key in ("w", "words"):
                words = True
            elif key in ("L", "max-line-length"):
                max_line = True
            elif key == "files0-from":
                files_from = opt.value
            elif key == "total":
                mode = self.argmatch("--total", opt.value, TOTAL_MODES)
                if mode is None:
                    return self.usage_error()
                self.total_mode = mode
            elif key in ("help", "version"):
                self.exec_real([f"--{key}"])
                self.write(
                    f"{self.prog} (GNU coreutils)\n"
                    if key == "version"
                    else f"Usage: {self.prog} [OPTION]... [FILE]...\n"
                )
                return 0

        if not (lines or words or chars or bytes_ or max_line):
            lines = words = bytes_ = True
        self.wanted = Wanted(lines, words, chars, bytes_, max_line)
        self.gnu = GNUOptions(version, self.posixly_correct)
        self.totals = Counts()
        self.any_read_stdin = False

        # Where the file names come from
        if files_from is not None:
            if operands:
                self.warn(f"extra operand {quote_shell(operands[0], always=True)}")
                self.stderr("file operands cannot be combined with --files0-from\n")
                return self.usage_error()
            names, nfiles = self.files0_names(files_from)
            if names is None:
                return 1
        else:
            names = operands or [None]
            nfiles = len(names)

        fstatus = self.input_fstatus(nfiles, names)
        self.width = 1 if self.total_mode == "only" else self.number_width(nfiles, fstatus)

        ok = True
        n_args = 0
        for i, name in enumerate(names):
            n_args += 1
            skip = False
            if files_from == "-" and name == "-":
                stdin = "standard input" if self.platform.at_least(9, 8) else "stdin"
                self.warn(
                    f"when reading file names from {stdin}, no file name of {quote_shell('-', always=True)} allowed"
                )
                skip = True
            if name == "":
                if files_from is None:
                    self.warn("invalid zero-length file name")
                else:
                    self.warn(f"{self.quotef(files_from)}:{n_args}: invalid zero-length file name")
                skip = True

            if skip:
                ok = False
            else:
                ok &= self.wc_file(name, fstatus[i] if nfiles else fstatus[0])

            if not nfiles:
                fstatus[0] = FStatus()

        if self.total_mode != "never" and (self.total_mode != "auto" or n_args > 1):
            self.write_counts(self.totals, "total" if self.total_mode != "only" else None)

        return 0 if ok else 1

    # Arguments

    def usage_error(self) -> int:
        self.stderr(f"Try '{self.prog} --help' for more information.\n")
        return 1

    def quote(self, text: str) -> str:
        """gnulib's quote(): curly quotes in UTF-8 locales."""
        if self.ctype.multibyte and self.ctype.encoding == "utf-8":
            return f"\u2018{text}\u2019"
        return f"'{text}'"

    def quotef(self, name: str) -> str:
        return quote_shell(name, multibyte=self.ctype.multibyte)

    def argmatch(self, option: str, value: str, choices) -> str | None:
        """XARGMATCH: exact or unambiguous prefix, or complain."""
        if value in choices:
            return value
        matches = [c for c in choices if c.startswith(value)]
        if len(matches) == 1:
            return matches[0]
        problem = "ambiguous" if matches else "invalid"
        self.warn(f"{problem} argument {self.quote(value)} for {self.quote(option)}")
        self.stderr("Valid arguments are:\n" + "".join(f"  - {self.quote(c)}\n" for c in choices))
        return None

    def files0_names(self, files_from: str):
        """The names in a --files0-from list, and how many if known up front."""
        if files_from == "-":
            fd = 0
        else:
            try:
                fd = os.open(files_from, os.O_RDONLY)
            except OSError as e:
                self.warn(f"cannot open {quote_shell(files_from, always=True)} for reading: {strerror(e)}")
                return None, 0

        try:
            st = os.fstat(fd)
            slurp = stat.S_ISREG(st.st_mode) and st.st_size <= FILES0_SLURP_LIMIT
        except OSError:
            slurp = False

        if slurp:
            data = read_all(fd)
            if fd:
                os.close(fd)
            names = split_tokens0(data)
            return names, len(names)

        return self.stream_tokens0(fd), 0

    def stream_tokens0(self, fd: int):
        """Read NUL separated names a chunk at a time."""
        pending = b""
        while True:
            data = os.read(fd, 65536)
            if not data:
                break
            pending += data
            *complete, pending = pending.split(b"\0")
            for name in complete:
                yield os.fsdecode(name)
        if pending:
            yield os.fsdecode(pending)
        if fd:
            os.close(fd)

    # Column width

    def input_fstatus(self, nfiles: int, names) -> list[FStatus]:
        columns = sum(vars(self.wanted).values())
        if nfiles == 0 or (nfiles == 1 and columns == 1):
            return [FStatus()]
        result = []
        for name in names:
            try:
                st = os.fstat(0) if name in (None, "-") else os.stat(name)
                result.append(FStatus(0, st))
            except OSError:
                result.append(FStatus(-1))
        return result

    def number_width(self, nfiles: int, fstatus: list[FStatus]) -> int:
        width = 1
        if nfiles and fstatus[0].failed <= 0:
            minimum = 1
            regular_total = 0
            for status in fstatus:
                if status.failed:
                    continue
                if not stat.S_ISREG(status.st.st_mode):
                    minimum = 7
                else:
                    regular_total += status.st.st_size
            width = max(len(str(regular_total)), minimum)
        return width

    # Counting

    def wc_file(self, name: str | None, fstatus: FStatus) -> bool:
        if name is None or name == "-":
            self.any_read_stdin = True
            return self.wc(0, name, fstatus, -1)
        try:
            fd = os.open(name, os.O_RDONLY)
        except OSError as e:
            self.warn(f"{self.quotef(name)}: {strerror(e)}")
            return False
        try:
            return self.wc(fd, name, fstatus, 0)
        finally:
            os.close(fd)

    def make_counter(self) -> tuple[Counter, bool]:
        """The counter GNU would use, and whether chars are really bytes."""
        wanted, ctype = self.wanted, self.ctype
        count_chars = wanted.chars and ctype.multibyte
        if not count_chars and not wanted.words and not wanted.max_line:
            return Counter(wanted), wanted.chars
        if ctype.multibyte:
            return GNUTextCounter(wanted, ctype, self.gnu), False
        return gnu_byte_counter(wanted, ctype, self.gnu), wanted.chars

    def wc(self, fd: int, name: str | None, fstatus: FStatus, current_pos: int) -> bool:
        display = name if name is not None else "standard input"
        counter, chars_are_bytes = self.make_counter()
        wanted = self.wanted

        error = None
        only_bytes = (wanted.bytes or chars_are_bytes) and not (
            wanted.lines or wanted.words or wanted.max_line or (wanted.chars and not chars_are_bytes)
        )
        size = self.size_without_reading(fd, fstatus, current_pos) if only_bytes else None

        def line(counts, label):
            return self.format_counts(self.finish_counts(counts, chars_are_bytes), label)

        if size is not None:
            counter.counts.bytes = size
        else:
            error = self.count(fd, counter, name, line)
            if error and not self.platform.at_least(9, 5):
                self.warn(f"{self.quotef(display)}: {strerror(error)}")

        counts = self.finish_counts(counter.counts, chars_are_bytes)
        if self.total_mode != "only":
            self.write_counts(counts, name)
        self.totals.add(counts)

        if error and self.platform.at_least(9, 5):
            self.warn(f"{self.quotef(display)}: {strerror(error)}")
        return error is None

    def size_without_reading(self, fd: int, fstatus: FStatus, current_pos: int) -> int | None:
        """
        A regular file's size from fstat, less what's already been read,
        without reading it. None if we have to read it.
        """
        try:
            st = fstatus.st if fstatus.failed <= 0 and fstatus.st else os.fstat(fd)
        except OSError:
            return None
        if not stat.S_ISREG(st.st_mode) or st.st_size % os.sysconf("SC_PAGE_SIZE") == 0:
            return None
        try:
            if current_pos < 0:
                current_pos = os.lseek(fd, 0, os.SEEK_CUR)
            size = max(st.st_size - current_pos, 0)
            if size:
                os.lseek(fd, size, os.SEEK_CUR)
            return size or None
        except OSError:
            return None

    @staticmethod
    def finish_counts(counts: Counts, chars_are_bytes: bool) -> Counts:
        if chars_are_bytes:
            counts.chars = counts.bytes
        return counts

    # Output

    def format_counts(self, counts: Counts, name: str | None) -> bytes:
        wanted = self.wanted
        values = [
            (wanted.lines, counts.lines),
            (wanted.words, counts.words),
            (wanted.chars, counts.chars),
            (wanted.bytes, counts.bytes),
            (wanted.max_line, counts.max_line),
        ]
        text = " ".join(f"{value:{self.width}d}" for shown, value in values if shown)
        out = text.encode()
        if name is not None:
            shown_name = self.quotef(name) if "\n" in name else name
            out += b" " + os.fsencode(shown_name)
        return out + b"\n"

    def write_counts(self, counts: Counts, name: str | None):
        self.write(self.format_counts(counts, name))


def read_all(fd: int) -> bytes:
    chunks = []
    while True:
        data = os.read(fd, 65536)
        if not data:
            return b"".join(chunks)
        chunks.append(data)


def split_tokens0(data: bytes) -> list[str]:
    """Like gnulib's readtokens0: NUL terminated, the last one maybe not."""
    if not data:
        return []
    tokens = data.split(b"\0")
    if data.endswith(b"\0"):
        tokens.pop()
    return [os.fsdecode(t) for t in tokens]
