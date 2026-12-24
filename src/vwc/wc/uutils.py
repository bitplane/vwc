"""
uutils coreutils wc (the Rust rewrite, Ubuntu's default since 25.10).

Ported from src/uu/wc/src/wc.rs. It ignores the locale, always decodes
UTF-8 and parses its arguments with clap.
"""

import os
import stat

from vwc.counters import Counts, UutilsCounter, Wanted
from vwc.getopt import LongOption, OptError, getopt_long

from .base import WC, quote_shell, strerror
from .gnu import FILES0_SLURP_LIMIT, read_all, split_tokens0

TOTAL_MODES = ("auto", "always", "only", "never")
MINIMUM_WIDTH = 7

LONGOPTS = [
    LongOption("bytes"),
    LongOption("chars"),
    LongOption("files0-from", True),
    LongOption("lines"),
    LongOption("max-line-length"),
    LongOption("total", True),
    LongOption("words"),
    LongOption("debug"),
    LongOption("help"),
    LongOption("version"),
]


class Uutils(WC):
    def main(self, args):
        lines = words = chars = bytes_ = max_line = False
        files_from = None
        self.total_mode = "auto"
        operands = []

        for opt in getopt_long(args, "cmlwLhV", LONGOPTS, operands):
            if isinstance(opt, OptError):
                return self.clap_error(opt)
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
                matches = [m for m in TOTAL_MODES if m.startswith(opt.value)] if opt.value else []
                if opt.value in TOTAL_MODES:
                    matches = [opt.value]
                if len(matches) != 1:
                    self.stderr(
                        f"error: invalid value '{opt.value}' for '--total <WHEN>'\n\n"
                        f"  [possible values: {', '.join(TOTAL_MODES)}]\n\n"
                        f"For more information, try '--help'.\n"
                    )
                    return 1
                self.total_mode = matches[0]
            elif key in ("h", "help", "V", "version"):
                flag = "--help" if key in ("h", "help") else "--version"
                self.exec_real([flag])
                self.write(f"{self.prog} (uutils coreutils)\n")
                return 0

        if not (lines or words or chars or bytes_ or max_line):
            lines = words = bytes_ = True
        self.wanted = Wanted(lines, words, chars, bytes_, max_line)
        self.posixly_correct = "POSIXLY_CORRECT" in os.environ
        self.status = 0

        if files_from is not None:
            if operands:
                self.warn(f"extra operand {quote_shell(operands[0], always=True)}")
                self.stderr("file operands cannot be combined with --files0-from\n")
                self.stderr(f"Try '{self.prog} --help' for more information.\n")
                return 1
            names = self.files0_names(files_from)
            if names is None:
                return 1
            stdin_only = False
        else:
            stdin_only = not operands
            names = operands or [None]

        self.width = 1 if self.total_mode == "only" else self.number_width(names, stdin_only, files_from)

        totals = Counts()
        num_inputs = 0
        for name in names:
            num_inputs += 1
            if name == "":
                if files_from is not None:
                    self.warn(f"{quote_shell(files_from)}:{num_inputs}: invalid zero-length file name")
                else:
                    self.warn("invalid zero-length file name")
                self.status = 1
                continue
            if files_from == "-" and name == "-":
                self.warn("when reading file names from standard input, no file name of '-' allowed")
                self.status = 1
                continue

            if name is None or name == "-":
                fd = 0
            else:
                try:
                    fd = os.open(name, os.O_RDONLY)
                except OSError as e:
                    self.warn(f"{quote_shell(name)}: {strerror(e)}")
                    self.status = 1
                    continue

            counter = UutilsCounter(self.wanted, self.posixly_correct)
            error = self.count(fd, counter, name, self.format_line)
            if fd:
                os.close(fd)

            totals.add(counter.counts)
            if self.total_mode != "only":
                self.write(self.format_line(counter.counts, name))
            if error:
                self.warn(f"{quote_shell(name or '-')}: {strerror(error)}")
                self.status = 1

        show_total = {"auto": num_inputs > 1, "always": True, "only": True, "never": False}[self.total_mode]
        if show_total:
            self.write(self.format_line(totals, "total" if self.total_mode != "only" else None))

        return self.status

    def clap_error(self, error: OptError) -> int:
        usage = f"Usage: {self.prog} [OPTION]... [FILE]...\n\nFor more information, try '--help'.\n"
        if error.kind == "no_argument":
            self.stderr(
                f"error: unexpected value '{error.value}' for '--{error.text}' found; no more were expected\n\n{usage}"
            )
        elif error.kind == "needs_argument":
            self.stderr(f"error: a value is required for '--{error.text}' but none was supplied\n\n{usage}")
        else:
            arg = f"-{error.text}" if error.kind == "invalid" else f"--{error.text}"
            self.stderr(
                f"error: unexpected argument '{arg}' found\n\n  tip: to pass '{arg}' as a value, use '-- {arg}'\n\n{usage}"
            )
        return 1

    def files0_names(self, files_from: str):
        if files_from == "-":
            fd = 0
        else:
            try:
                fd = os.open(files_from, os.O_RDONLY)
            except OSError as e:
                self.warn(f"cannot open {quote_shell(files_from, always=True)} for reading: {strerror(e)}")
                return None
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_size > FILES0_SLURP_LIMIT:
                self.files0_streamed = True
        except OSError:
            pass
        names = split_tokens0(read_all(fd))
        if fd:
            os.close(fd)
        return names

    def number_width(self, names, stdin_only: bool, files_from) -> int:
        columns = sum(vars(self.wanted).values())
        if getattr(self, "files0_streamed", False):
            return 1
        if stdin_only:
            return 1 if columns == 1 else MINIMUM_WIDTH
        if columns == 1 and len(names) == 1:
            return 1
        minimum, total = 1, 0
        for name in names:
            if name is None or name == "-":
                minimum = MINIMUM_WIDTH
                continue
            try:
                st = os.stat(name)
            except OSError:
                continue
            if stat.S_ISREG(st.st_mode):
                total += st.st_size
            else:
                minimum = MINIMUM_WIDTH
        return max(len(str(total)), minimum) if total else minimum

    def format_line(self, counts: Counts, name: str | None) -> bytes:
        wanted = self.wanted
        values = [
            (wanted.lines, counts.lines),
            (wanted.words, counts.words),
            (wanted.chars, counts.chars),
            (wanted.bytes, counts.bytes),
            (wanted.max_line, counts.max_line),
        ]
        out = " ".join(f"{value:{self.width}d}" for shown, value in values if shown).encode()
        if name is not None:
            out += b" " + os.fsencode(name)
        return out + b"\n"
