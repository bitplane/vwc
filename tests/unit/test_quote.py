"""GNU-style file name quoting in messages."""

import pytest

from vwc.wc.base import quote_shell


@pytest.mark.parametrize(
    "name, expected",
    [
        ("plain.txt", "plain.txt"),
        ("dir/file-1_2,3+4=5@6%7", "dir/file-1_2,3+4=5@6%7"),
        ("with space", "'with space'"),
        ("", "''"),
        ("~home", "'~home'"),
        ("it's", "'it'\\''s'"),
        ("a\nb", "'a'$'\\n''b'"),
        ("caf\u00e9", "caf\u00e9"),
    ],
)
def test_quotef(name, expected):
    assert quote_shell(name) == expected


def test_quoteaf_always_quotes():
    assert quote_shell("nope", always=True) == "'nope'"


def test_c_locale_escapes_high_bytes():
    assert quote_shell("caf\udcc3\udca9", multibyte=False) == "'caf'$'\\303\\251'"
