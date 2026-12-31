"""
The C library's idea of characters, in the user's locale.

wc's results depend on the locale: what's a character, what's printable,
what's white space and how wide things are. The only way to agree with the
real wc is to ask the same C library it does, so we call it with ctypes.
If that's not possible we fall back to Python's Unicode tables.
"""

import codecs
import ctypes
import locale
import os
import sys
import unicodedata

import wcwidth as _wcwidth

WEOF = 0xFFFFFFFF

# What Python sets LC_CTYPE to when it replaces a C locale (PEP 538)
COERCED_LOCALES = ("C.UTF-8", "C.utf8", "UTF-8")


def _startup_environ() -> dict[bytes, bytes] | None:
    """The environment we were started with, before Python changed it."""
    try:
        with open("/proc/self/environ", "rb") as file:
            data = file.read()
    except OSError:
        return None
    # An empty environment is possible, but so is a /proc that hides it
    if not data:
        return None
    return dict(item.split(b"=", 1) for item in data.split(b"\0") if b"=" in item)


def _was_c_locale() -> bool:
    """
    Detect a C/POSIX locale that Python coerced to UTF-8 at startup (PEP 538).

    Python does that by setting LC_CTYPE, so if it isn't what we were started
    with, the locale was C. Without /proc we have to guess: before 3.15,
    implicit UTF-8 mode was a hint that we started in C.
    """
    lc_ctype = os.environ.get("LC_CTYPE")
    startup = _startup_environ()
    if startup is not None:
        original = startup.get(b"LC_CTYPE")
        return lc_ctype in COERCED_LOCALES and os.fsencode(lc_ctype) != original

    if not sys.flags.utf8_mode or "PYTHONUTF8" in os.environ:
        return False
    if sys.version_info < (3, 15):
        return True

    # UTF-8 mode is now the default (PEP 686). Only infer coercion when
    # LC_CTYPE looks like Python's replacement for a legacy or unset LANG.
    return (
        not os.environ.get("LC_ALL")
        and os.environ.get("PYTHONCOERCECLOCALE") != "0"
        and os.environ.get("LANG", "") in ("", "C", "POSIX")
        and lc_ctype in COERCED_LOCALES
    )


def _load_libc():
    try:
        libc = ctypes.CDLL(None)
        for name in ("iswspace", "iswprint"):
            getattr(libc, name).argtypes = [ctypes.c_uint]
            getattr(libc, name).restype = ctypes.c_int
        libc.wcwidth.argtypes = [ctypes.c_int]
        libc.wcwidth.restype = ctypes.c_int
        libc.btowc.argtypes = [ctypes.c_int]
        libc.btowc.restype = ctypes.c_uint
        return libc
    except (OSError, AttributeError):
        return None


def _mb_cur_max(libc) -> int | None:
    """MB_CUR_MAX is a macro calling one of these, depending on the libc."""
    if libc is None:
        return None
    names = ["__ctype_get_mb_cur_max", "___mb_cur_max", "__mb_cur_max_func"]
    if sys.platform.startswith("openbsd"):
        names.append("__mb_cur_max")
    for name in names:
        func = getattr(libc, name, None)
        if func is not None:
            func.restype = ctypes.c_size_t
            return func()
    if sys.platform.startswith("netbsd"):
        # NetBSD's is a variable (FreeBSD has one too, but calls ___mb_cur_max)
        try:
            return ctypes.c_size_t.in_dll(libc, "__mb_cur_max").value
        except ValueError:
            pass
    return None


class CType:
    """Character classification in the current LC_CTYPE locale."""

    def __init__(self):
        if _was_c_locale():
            locale.setlocale(locale.LC_CTYPE, "C")

        self.libc = _load_libc()

        try:
            codeset = locale.nl_langinfo(locale.CODESET)
        except (AttributeError, ValueError):
            codeset = ""

        mb_cur_max = _mb_cur_max(self.libc)
        if mb_cur_max is None:
            mb_cur_max = 4 if "UTF-8" in codeset.upper().replace("UTF8", "UTF-8") else 1

        # Is the locale multibyte at all? (if not, characters are bytes)
        self.multibyte = mb_cur_max > 1

        # The codec for decoding multibyte text
        self.encoding = "utf-8"
        if self.multibyte and codeset:
            try:
                self.encoding = codecs.lookup(codeset).name
            except LookupError:
                pass

        self._iswspace = {}
        self._iswprint = {}
        self._wcwidth = {}

    # Single bytes

    def isprint(self, byte: int) -> bool:
        func = getattr(self.libc, "isprint", None)
        if func is not None:
            return bool(func(byte))
        return 0x20 <= byte < 0x7F

    def isspace(self, byte: int) -> bool:
        func = getattr(self.libc, "isspace", None)
        if func is not None:
            return bool(func(byte))
        return byte in b" \t\n\v\f\r"

    def btowc(self, byte: int) -> int:
        """The wide character for a single byte, or WEOF."""
        if self.libc:
            return self.libc.btowc(byte)
        return byte if byte < 0x80 else WEOF

    # Wide characters

    def iswspace(self, char: int) -> bool:
        try:
            return self._iswspace[char]
        except KeyError:
            if self.libc:
                result = bool(self.libc.iswspace(char))
            else:
                result = chr(char).isspace() and char not in (0x1C, 0x1D, 0x1E, 0x1F, 0x85, 0xA0, 0x2007, 0x202F)
            self._iswspace[char] = result
            return result

    def iswprint(self, char: int) -> bool:
        try:
            return self._iswprint[char]
        except KeyError:
            if self.libc:
                result = bool(self.libc.iswprint(char))
            else:
                result = unicodedata.category(chr(char)) not in ("Cc", "Cs", "Cn", "Zl", "Zp")
            self._iswprint[char] = result
            return result

    def wcwidth(self, char: int) -> int:
        try:
            return self._wcwidth[char]
        except KeyError:
            if self.libc:
                result = self.libc.wcwidth(char)
            else:
                result = _wcwidth.wcwidth(chr(char))
            self._wcwidth[char] = result
            return result
