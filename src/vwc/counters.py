"""
Counting engines.

Each counter reproduces one wc's rules for lines, words, characters, bytes
and maximum line length. They're fed chunks of input as they're read, so
progress can be shown, and they keep any state that spans chunks (a word or
line that hasn't ended, a character split between reads).

To be bearable in Python, they classify each distinct character once, then
use str/bytes.translate to turn a chunk into something split() and len()
can count, so the per-character work happens in C.

Word counting: every character is one of
  SEP      ends a word (white space)
  WORD     starts or continues a word
  NEUTRAL  doesn't change anything (e.g. unprintable characters in older GNU)
"""

import codecs
import re
from dataclasses import dataclass

from vwc.ctype import WEOF, CType

SEP, WORD, NEUTRAL = 0, 1, 2

# Characters that reset the line length
LINE_BREAKS_BYTES = re.compile(rb"[\n\r\f]")
LINE_BREAKS_STR = re.compile(r"[\n\r\f]")

# Bytes that bytes.split() treats as white space
BYTES_SPACE = b" \t\n\v\f\r"

# Where surrogateescape puts undecodable bytes
ERROR_LOW, ERROR_HIGH = 0xDC80, 0xDCFF

# GNU's non-breaking spaces (not white space when POSIXLY_CORRECT is set)
NBSP = (0x00A0, 0x2007, 0x202F, 0x2060)

# Rust's char::is_whitespace, for uutils
RUST_WHITESPACE = frozenset(
    [*range(0x09, 0x0E), 0x20, 0x85, 0xA0, 0x1680, *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000]
)
POSIX_WHITESPACE = frozenset([*range(0x09, 0x0E), 0x20])

# UTF-8 continuation bytes
CONTINUATION = bytes(range(0x80, 0xC0))


@dataclass
class Counts:
    lines: int = 0
    words: int = 0
    chars: int = 0
    bytes: int = 0
    max_line: int = 0

    def add(self, other: "Counts"):
        """Add another file's counts to these totals."""
        self.lines += other.lines
        self.words += other.words
        self.chars += other.chars
        self.bytes += other.bytes
        self.max_line = max(self.max_line, other.max_line)


@dataclass(frozen=True)
class Wanted:
    """Which counts are going to be printed."""

    lines: bool = False
    words: bool = False
    chars: bool = False
    bytes: bool = False
    max_line: bool = False


class Counter:
    """
    Counts lines and bytes. Subclasses count the rest.
    """

    def __init__(self, wanted: Wanted):
        self.wanted = wanted
        self.counts = Counts()
        self.in_word = False
        self.line_pos = 0

    def feed(self, data: bytes):
        self.counts.bytes += len(data)
        self.counts.lines += data.count(b"\n")

    def finish(self):
        """End of input."""
        self.end_line()

    # Helpers for subclasses

    def count_words(self, text):
        """
        Count words in text where white space is a single space and NEUTRAL
        characters have been removed.
        """
        if not text:
            return
        words = len(text.split())
        if self.in_word and not text[:1].isspace():
            # carrying on from the last chunk
            words -= 1
        self.counts.words += words
        self.in_word = not text[-1:].isspace()

    def measure_lines(self, text, breaks, tab, width):
        """Track the longest line, given a function to measure a run of text."""
        pos = self.line_pos
        for i, line in enumerate(breaks.split(text)):
            if i:
                self.end_line(pos)
                pos = 0
            if not line:
                continue
            *tabbed, last = line.split(tab)
            for piece in tabbed:
                pos += width(piece)
                pos += 8 - pos % 8
            pos += width(last)
        self.line_pos = pos

    def end_line(self, pos=None):
        pos = self.line_pos if pos is None else pos
        if pos > self.counts.max_line:
            self.counts.max_line = pos


class ByteCounter(Counter):
    """
    A counter that works on bytes, using a 256 entry class table.
    classes[b] is SEP, WORD or NEUTRAL and widths[b] is 0 or 1. Tabs and line
    breaks are handled separately.
    """

    def __init__(self, wanted: Wanted, classes: list[int], widths: list[int]):
        super().__init__(wanted)
        table = bytearray(range(256))
        delete = bytearray()
        for b, cls in enumerate(classes):
            if cls == SEP:
                table[b] = 0x20
            elif cls == NEUTRAL:
                delete.append(b)
            elif b in BYTES_SPACE:
                table[b] = ord("x")
        self.word_table = bytes(table)
        self.word_delete = bytes(delete)
        self.zero_width = bytes(b for b in range(256) if not widths[b])

    def feed(self, data: bytes):
        super().feed(data)
        if self.wanted.words:
            self.count_words(data.translate(self.word_table, self.word_delete))
        if self.wanted.max_line:
            zero = self.zero_width
            self.measure_lines(data, LINE_BREAKS_BYTES, b"\t", lambda s: len(s.translate(None, zero)))


class Replacer:
    """
    Rewrites particular characters in text. str.replace is fast when only a
    few of them turn up in a chunk; str.translate is better when many do.
    """

    MAX_REPLACES = 24

    def __init__(self):
        self.replacements: dict[str, str] = {}
        self.ascii: dict[str, str] = {}
        self.table: dict[int, str | None] = {}

    def add(self, char: str, replacement: str):
        self.replacements[char] = replacement
        self.table[ord(char)] = replacement or None
        if char.isascii():
            self.ascii[char] = replacement

    def apply(self, text: str, present: set[str] | None) -> str:
        """Rewrite text, given the set of characters in it (None if all ASCII)."""
        if present is None:
            wanted = [c for c in self.ascii if c in text]
        else:
            wanted = [c for c in present if c in self.replacements]
        if len(wanted) > self.MAX_REPLACES:
            return text.translate(self.table)
        for c in wanted:
            text = text.replace(c, self.replacements[c])
        return text


ASCII = frozenset(map(chr, range(128)))
STRUCTURAL = frozenset("\n\r\f\t")


class TextCounter(Counter):
    """
    A counter that decodes text, classifying each character the first time
    it's seen. Undecodable bytes become lone surrogates (surrogateescape),
    which classify() has to deal with.

    To count words, characters are rewritten so that str.split() splits in
    the right places: separators become spaces, NEUTRAL characters vanish and
    word characters Python thinks are white space become "x". For line
    lengths, characters are rewritten to be as long as they are wide.
    """

    def __init__(self, wanted: Wanted, encoding: str = "utf-8"):
        super().__init__(wanted)
        self.decoder = codecs.getincrementaldecoder(encoding)(errors="surrogateescape")
        self.words = Replacer()
        self.widths = Replacer()
        self.seen: set[str] = set()

    def classify(self, char: int) -> tuple[int, int]:
        """The (class, width) of a character."""
        raise NotImplementedError

    def learn(self, chars: set[str]):
        """Classify characters we haven't seen before."""
        new = chars - self.seen
        if not new:
            return
        self.seen |= new
        for c in new:
            cls, width = self.classify(ord(c))
            if cls == SEP:
                if not c.isspace():
                    self.words.add(c, " ")
            elif cls == NEUTRAL:
                self.words.add(c, "")
            elif c.isspace():
                self.words.add(c, "x")
            if width != 1 and c not in STRUCTURAL:
                self.widths.add(c, "x" * max(width, 0))

    def feed(self, data: bytes):
        self.counts.bytes += len(data)
        self.process(self.decoder.decode(data))

    def finish(self):
        self.process(self.decoder.decode(b"", final=True))
        super().finish()

    def process(self, text: str):
        if not text:
            return
        if not self.seen:
            self.learn(ASCII)
        present = None if text.isascii() else set(text)
        if present:
            self.learn(present)

        self.counts.lines += text.count("\n")
        if self.wanted.chars:
            chars = len(text)
            if present:
                chars -= sum(text.count(c) for c in present if ERROR_LOW <= ord(c) <= ERROR_HIGH)
            self.counts.chars += chars
        if self.wanted.words:
            self.count_words(self.words.apply(text, present))
        if self.wanted.max_line:
            self.measure_lines(self.widths.apply(text, present), LINE_BREAKS_STR, "\t", len)


# GNU coreutils


class GNUOptions:
    """How a GNU version behaves."""

    def __init__(self, version_at_least, posixly_correct: bool):
        # 8.32 started treating non-breaking spaces as white space
        self.nbsp = version_at_least(8, 32) and not posixly_correct
        # 9.5 made every non white space character part of a word, including
        # unprintable ones and encoding errors
        self.any_word = version_at_least(9, 5)

    def is_nbsp(self, char: int) -> bool:
        return self.nbsp and char in NBSP


def gnu_byte_counter(wanted: Wanted, ctype: CType, gnu: GNUOptions) -> ByteCounter:
    """GNU wc in a single byte locale (e.g. C)."""
    classes, widths = [], []
    for b in range(256):
        printable = ctype.isprint(b)
        wide = ctype.btowc(b)
        if wide == WEOF and b >= 0x80 and gnu.any_word:
            # 9.5+ uses gnulib's btoc32(), which maps the C locale's high
            # bytes to the same code points where glibc's btowc() won't.
            wide = b
        space = ctype.isspace(b) or (wide != WEOF and gnu.is_nbsp(wide))

        if b in b"\n\r\f\t\v ":
            cls = SEP
        elif gnu.any_word:
            cls = SEP if space else WORD
        elif printable:
            cls = SEP if space else WORD
        else:
            cls = NEUTRAL

        classes.append(cls)
        widths.append(1 if printable and b not in b"\n\r\f\t\v" else 0)

    return ByteCounter(wanted, classes, widths)


class GNUTextCounter(TextCounter):
    """GNU wc in a multibyte locale (e.g. C.UTF-8)."""

    def __init__(self, wanted: Wanted, ctype: CType, gnu: GNUOptions):
        super().__init__(wanted, ctype.encoding)
        self.ctype = ctype
        self.gnu = gnu

    def classify(self, char):
        ctype, gnu = self.ctype, self.gnu

        if ERROR_LOW <= char <= ERROR_HIGH:
            # an encoding error: not a character, and has no width
            return (WORD if gnu.any_word else NEUTRAL), 0

        if char in (0x0A, 0x0D, 0x0C, 0x09, 0x0B):
            return SEP, 0
        if char == 0x20:
            return SEP, 1

        if gnu.any_word:
            if char < 0x80:
                space = ctype.isspace(char)
                return (SEP if space else WORD), int(ctype.isprint(char))
            space = ctype.iswspace(char) or gnu.is_nbsp(char)
            return (SEP if space else WORD), max(ctype.wcwidth(char), 0)

        if not ctype.iswprint(char):
            return NEUTRAL, 0
        space = ctype.iswspace(char) or gnu.is_nbsp(char)
        width = 1 if char < 0x80 else max(ctype.wcwidth(char), 0)
        return (SEP if space else WORD), width


# BusyBox


class BusyBoxCounter(ByteCounter):
    """
    BusyBox wc works a byte at a time: only printable ASCII is printable,
    and in a UTF-8 locale every byte that isn't a continuation byte is a
    character.
    """

    def __init__(self, wanted: Wanted, unicode: bool):
        classes, widths = [], []
        for b in range(256):
            if b in BYTES_SPACE:
                classes.append(SEP)
            elif 0x21 <= b <= 0x7E:
                classes.append(WORD)
            else:
                classes.append(NEUTRAL)
            widths.append(1 if 0x20 <= b <= 0x7E else 0)
        super().__init__(wanted, classes, widths)
        self.unicode = unicode

    def feed(self, data: bytes):
        super().feed(data)
        if self.wanted.chars:
            self.counts.chars += len(data.translate(None, CONTINUATION)) if self.unicode else len(data)


# uutils


class UutilsCounter(TextCounter):
    """
    uutils ignores the locale: input is always UTF-8 and characters are
    classified by Rust's Unicode tables.
    """

    def __init__(self, wanted: Wanted, posixly_correct: bool):
        super().__init__(wanted, "utf-8")
        self.whitespace = POSIX_WHITESPACE if posixly_correct else RUST_WHITESPACE
        # Without words or line lengths, uutils doesn't decode anything and
        # counts characters as bytes that aren't UTF-8 continuation bytes.
        self.fast = not (wanted.words or wanted.max_line)

    def classify(self, char):
        if ERROR_LOW <= char <= ERROR_HIGH:
            return WORD, 0
        cls = SEP if char in self.whitespace else WORD
        if char in (0x0A, 0x0D, 0x0C, 0x09):
            return cls, 0
        return cls, max(UutilsCounter.width(char), 0)

    @staticmethod
    def width(char: int) -> int:
        from wcwidth import wcwidth

        return wcwidth(chr(char))

    def feed(self, data: bytes):
        if self.fast:
            self.counts.bytes += len(data)
            self.counts.lines += data.count(b"\n")
            if self.wanted.chars:
                self.counts.chars += len(data.translate(None, CONTINUATION))
        else:
            super().feed(data)

    def finish(self):
        if not self.fast:
            super().finish()


# BSD


class BSDCounter(Counter):
    """
    FreeBSD and macOS wc. Words are split by iswspace() alone, and the
    longest line is counted in characters (or bytes), not display width, and
    only when a newline ends it.

    With decode=False every byte is a character. Otherwise text is decoded,
    and what happens to invalid bytes depends on the flavour; FreeBSD counts
    each as a character, classifies its byte value, and warns once.
    """

    def __init__(self, wanted: Wanted, ctype: CType, decode: bool, warn_invalid=None):
        super().__init__(wanted)
        self.ctype = ctype
        self.warn_invalid = warn_invalid
        self.warned = False
        self.decoder = None
        if decode:
            self.decoder = codecs.getincrementaldecoder(ctype.encoding)(errors="surrogateescape")
            self.words = Replacer()
            self.seen: set[str] = set()
        else:
            table = bytearray(range(256))
            for b in range(256):
                if self.byte_is_space(b):
                    table[b] = 0x20
                elif b in BYTES_SPACE:
                    table[b] = ord("x")
            self.byte_table = bytes(table)

    def byte_is_space(self, byte: int) -> bool:
        """Is a byte white space, when not decoding?"""
        return self.ctype.iswspace(byte)

    def error_code(self, byte: int) -> int:
        """The character an undecodable byte is treated as."""
        return byte

    def invalid(self, text: str, errors: list[str]) -> str:
        """Deal with undecodable bytes (as surrogates) in text."""
        if not self.warned:
            self.warn_invalid()
            self.warned = True
        return text

    def feed(self, data: bytes):
        self.counts.bytes += len(data)
        if self.decoder:
            self.process(self.decoder.decode(data))
        else:
            self.counts.chars += len(data)
            self.counts.lines += data.count(b"\n")
            if self.wanted.words:
                self.count_words(data.translate(self.byte_table))
            if self.wanted.max_line:
                self.measure(data, b"\n")

    def finish(self):
        # A partial character at the end is neither counted nor measured,
        # and the last line only counts if it ends with a newline.
        if self.decoder and self.decoder.getstate()[0]:
            self.incomplete()

    def incomplete(self):
        """The input ended part way through a character."""
        if not self.warned:
            self.warn_invalid()
            self.warned = True

    def process(self, text: str):
        if not text:
            return
        present = None if text.isascii() else set(text)
        if present:
            errors = [c for c in present if ERROR_LOW <= ord(c) <= ERROR_HIGH]
            if errors:
                text = self.invalid(text, errors)
                present = set(text)
        new = (present or set(text)) - self.seen
        if new:
            self.seen |= new
            for c in new:
                code = ord(c)
                if ERROR_LOW <= code <= ERROR_HIGH:
                    code = self.error_code(code - 0xDC00)
                if self.ctype.iswspace(code):
                    if not c.isspace():
                        self.words.add(c, " ")
                elif c.isspace():
                    self.words.add(c, "x")
        self.counts.chars += len(text)
        self.counts.lines += text.count("\n")
        if self.wanted.words:
            self.count_words(self.words.apply(text, present))
        if self.wanted.max_line:
            self.measure(text, "\n")

    def measure(self, text, newline):
        *lines, last = text.split(newline)
        for line in lines:
            self.end_line(self.line_pos + len(line))
            self.line_pos = 0
        self.line_pos += len(last)


class NetBSDCounter(BSDCounter):
    """
    NetBSD wc skips undecodable bytes entirely, complaining about each one,
    and complains about a partial character at the end only when counting
    characters.
    """

    def __init__(self, wanted: Wanted, ctype: CType, decode: bool, warn_invalid=None, warn_incomplete=None):
        super().__init__(wanted, ctype, decode, warn_invalid)
        self.warn_incomplete = warn_incomplete

    def invalid(self, text, errors):
        for c in errors:
            for _ in range(text.count(c)):
                self.warn_invalid()
            text = text.replace(c, "")
        return text

    def incomplete(self):
        if self.warn_incomplete:
            self.warn_incomplete()


class OpenBSDCounter(BSDCounter):
    """
    OpenBSD wc uses isspace() on bytes unless decoding for -m, where each
    undecodable byte is a "?" character, including a partial one at the end.
    """

    def byte_is_space(self, byte):
        return self.ctype.isspace(byte)

    def error_code(self, byte):
        return ord("?")

    def invalid(self, text, errors):
        return text

    def finish(self):
        if self.decoder:
            self.process(self.decoder.decode(b"", final=True))
