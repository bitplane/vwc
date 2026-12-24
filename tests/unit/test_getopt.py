"""getopt_long emulation."""

from vwc.getopt import LongOption, Opt, OptError, getopt_long, glibc_message, musl_message

LONG = [LongOption("bytes"), LongOption("lines"), LongOption("total", True), LongOption("files0-from", True)]


def parse(args, permute=True):
    operands = []
    events = list(getopt_long(args, "clw", LONG, operands, permute=permute))
    return events, operands


def test_permutes_options_after_operands():
    events, operands = parse(["file", "-l", "other"])
    assert events == [Opt("l")]
    assert operands == ["file", "other"]


def test_posix_mode_stops_at_first_operand():
    events, operands = parse(["file", "-l"], permute=False)
    assert events == []
    assert operands == ["file", "-l"]


def test_double_dash_ends_options():
    events, operands = parse(["-c", "--", "-l", "-"])
    assert events == [Opt("c")]
    assert operands == ["-l", "-"]


def test_grouped_short_options():
    assert parse(["-lwc"])[0] == [Opt("l"), Opt("w"), Opt("c")]


def test_long_abbreviations_and_values():
    events, _ = parse(["--by", "--tot=only", "--files0-from", "list"])
    assert events == [Opt("bytes"), Opt("total", "only"), Opt("files0-from", "list")]


def test_errors_in_order():
    events, _ = parse(["-x", "--bogus=1", "--lines=3", "--total"])
    assert [e.kind for e in events] == ["invalid", "unrecognized", "no_argument", "needs_argument"]


def test_glibc_messages():
    assert glibc_message(OptError("invalid", "x")) == "invalid option -- 'x'"
    assert glibc_message(OptError("unrecognized", "total=auto")) == "unrecognized option '--total=auto'"
    assert glibc_message(OptError("no_argument", "lines", value="3")) == "option '--lines' doesn't allow an argument"
    assert glibc_message(OptError("needs_argument", "total")) == "option '--total' requires an argument"
    assert (
        glibc_message(OptError("ambiguous", "b", ["bytes", "bogus"]))
        == "option '--b' is ambiguous; possibilities: '--bytes' '--bogus'"
    )


def test_ambiguous_prefix():
    (error,) = list(getopt_long(["--b"], "", [LongOption("bytes"), LongOption("bogus")], []))
    assert error.kind == "ambiguous"
    assert error.candidates == ["bytes", "bogus"]


def test_musl_messages():
    assert musl_message(OptError("invalid", "x")) == "unrecognized option: x"
    assert musl_message(OptError("unrecognized", "lines=3")) == "unrecognized option: lines=3"
