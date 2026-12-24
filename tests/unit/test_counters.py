"""
Counter tests. The integration tests check the numbers against real wc; these
check that counters carry state across chunk boundaries correctly, which the
integration tests can't easily provoke.
"""

import locale

import pytest

from vwc.counters import (
    BSDCounter,
    BusyBoxCounter,
    Counter,
    Counts,
    GNUOptions,
    GNUTextCounter,
    UutilsCounter,
    Wanted,
    gnu_byte_counter,
)
from vwc.ctype import CType

EVERYTHING = Wanted(lines=True, words=True, chars=True, bytes=True, max_line=True)

SAMPLES = [
    b"",
    b"one two\nthree\n",
    b"no newline at the end",
    b"\ttabbed\tline\n  \t x\n",
    b"cr\r\ronly\rcrlf\r\nff\fend\n",
    "caf\u00e9 \u65e5\u672c\u8a9e \U0001f600\n".encode(),
    b"bad \xff\xfe utf8 \xc3 \xe3\x81",
    "nbsp\u00a0here em\u2003there\n".encode(),
    b"ctrl\x01chars \x02 \x7f\x00 nul\n",
    # enough different characters to need rewriting that translate() is used
    ("".join(chr(0x4E00 + i) for i in range(40)) + " \u3000x\n").encode(),
    bytes(range(32)) + b" words\n" + bytes(range(0x80, 0x100)),
]


@pytest.fixture(scope="module")
def ctype():
    previous = locale.setlocale(locale.LC_CTYPE)
    try:
        locale.setlocale(locale.LC_CTYPE, "C.UTF-8")
    except locale.Error:
        pytest.skip("no C.UTF-8 locale")
    yield CType()
    locale.setlocale(locale.LC_CTYPE, previous)


def counters(ctype):
    """A factory for every kind of counter."""
    old, new = GNUOptions(lambda *v: v <= (9, 4), False), GNUOptions(lambda *v: True, False)
    return {
        "plain": lambda: Counter(EVERYTHING),
        "gnu-text-old": lambda: GNUTextCounter(EVERYTHING, ctype, old),
        "gnu-text-new": lambda: GNUTextCounter(EVERYTHING, ctype, new),
        "gnu-bytes-old": lambda: gnu_byte_counter(EVERYTHING, ctype, old),
        "gnu-bytes-new": lambda: gnu_byte_counter(EVERYTHING, ctype, new),
        "busybox": lambda: BusyBoxCounter(EVERYTHING, unicode=True),
        "uutils": lambda: UutilsCounter(EVERYTHING, posixly_correct=False),
        "uutils-fast": lambda: UutilsCounter(Wanted(lines=True, chars=True), posixly_correct=False),
        "bsd-bytes": lambda: BSDCounter(EVERYTHING, ctype, False, lambda: None),
        "bsd-multi": lambda: BSDCounter(EVERYTHING, ctype, True, lambda: None),
    }


def run(make, data: bytes, chunk: int) -> Counts:
    counter = make()
    for i in range(0, len(data), chunk):
        counter.feed(data[i : i + chunk])
    counter.finish()
    return counter.counts


@pytest.mark.parametrize("sample", SAMPLES, ids=range(len(SAMPLES)))
def test_chunking_doesnt_matter(ctype, sample):
    for name, make in counters(ctype).items():
        whole = run(make, sample, len(sample) or 1)
        for chunk in (1, 2, 3, 7):
            assert run(make, sample, chunk) == whole, f"{name} with {chunk} byte chunks"


def test_gnu_words_changed_in_9_5(ctype):
    """Unprintable characters started counting as words in 9.5."""
    data = b"a\x01b \x02 \x03\x04\n"
    old = GNUOptions(lambda *v: v <= (9, 4), False)
    new = GNUOptions(lambda *v: True, False)
    assert run(lambda: GNUTextCounter(EVERYTHING, ctype, old), data, 100).words == 1
    assert run(lambda: GNUTextCounter(EVERYTHING, ctype, new), data, 100).words == 3


def test_gnu_line_length_uses_display_width(ctype):
    gnu = GNUOptions(lambda *v: True, False)
    data = "\u4f60\u597d\tx\n".encode()  # two wide characters, then a tab
    assert run(lambda: GNUTextCounter(EVERYTHING, ctype, gnu), data, 100).max_line == 9


def test_gnu_invalid_bytes_are_not_characters(ctype):
    gnu = GNUOptions(lambda *v: True, False)
    counts = run(lambda: GNUTextCounter(EVERYTHING, ctype, gnu), b"ok \x80 caf\xc3\xa9\n", 100)
    assert counts.bytes == 11
    assert counts.chars == 9


def test_busybox_counts_lead_bytes_as_characters():
    counts = run(lambda: BusyBoxCounter(EVERYTHING, unicode=True), b"ok \x80 caf\xc3\xa9\n", 100)
    # 11 bytes, two of them (\x80 and \xa9) continuation bytes
    assert counts.chars == 9
    assert run(lambda: BusyBoxCounter(EVERYTHING, unicode=False), b"caf\xc3\xa9", 100).chars == 5


def test_uutils_fast_path_counts_differently():
    """Without -w or -L, uutils counts non-continuation bytes as characters."""
    data = b"\xff\xfe ok"
    fast = run(lambda: UutilsCounter(Wanted(chars=True), False), data, 100)
    slow = run(lambda: UutilsCounter(Wanted(chars=True, words=True), False), data, 100)
    assert fast.chars == 5
    assert slow.chars == 3


def test_counts_add_takes_longest_line():
    total = Counts(1, 2, 3, 4, 10)
    total.add(Counts(1, 1, 1, 1, 5))
    assert total == Counts(2, 3, 4, 5, 10)
