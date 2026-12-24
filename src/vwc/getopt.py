"""
Command line parsing that behaves like the C library's getopt_long.

Options are yielded one at a time, in order, because the real tools act on
them as they go: `wc --help --bogus` prints help, `wc --bogus --help`
complains. Errors are yielded too, with the details needed to word them
the way each tool does.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LongOption:
    name: str
    has_arg: bool = False


@dataclass
class Opt:
    """A parsed option. `key` is the short letter or long name."""

    key: str
    value: str | None = None


@dataclass
class OptError:
    """
    A parse error. kind is one of:
      invalid        unknown short option (char)
      unrecognized   unknown long option (text is everything after --)
      ambiguous      long prefix matches several (text, candidates)
      no_argument    long option given a value it doesn't take (name, value)
      needs_argument option missing its value (name or char)
    """

    kind: str
    text: str
    candidates: list[str] = field(default_factory=list)
    value: str | None = None


def getopt_long(
    args: list[str],
    shortopts: str,
    longopts: list[LongOption],
    operands: list[str],
    permute: bool = True,
):
    """
    Yield Opt or OptError for each option in args, appending operands to
    the given list. shortopts uses getopt's syntax ("ab:" means -b takes a
    value). With permute, options may follow operands, like GNU getopt;
    without it, the first operand ends the options, like POSIX.
    """
    short_args = {c: shortopts[i + 1 : i + 2] == ":" for i, c in enumerate(shortopts) if c != ":"}
    i = 0
    while i < len(args):
        arg = args[i]
        i += 1

        if arg == "--":
            operands.extend(args[i:])
            return

        if arg.startswith("--"):
            name, eq, value = arg[2:].partition("=")
            found = match_long(name, longopts)
            if isinstance(found, OptError):
                found.text = arg[2:] if found.kind == "unrecognized" else name
                yield found
                continue
            if found.has_arg:
                if not eq:
                    if i >= len(args):
                        yield OptError("needs_argument", found.name)
                        continue
                    value = args[i]
                    i += 1
                yield Opt(found.name, value)
            elif eq:
                yield OptError("no_argument", found.name, value=value)
            else:
                yield Opt(found.name)
            continue

        if arg.startswith("-") and arg != "-":
            for j, char in enumerate(arg[1:], 1):
                if char not in short_args:
                    yield OptError("invalid", char)
                    continue
                if short_args[char]:
                    value = arg[j + 1 :]
                    if not value:
                        if i >= len(args):
                            yield OptError("needs_argument", char)
                            break
                        value = args[i]
                        i += 1
                    yield Opt(char, value)
                    break
                yield Opt(char)
            continue

        operands.append(arg)
        if not permute:
            operands.extend(args[i:])
            return


def match_long(name: str, longopts: list[LongOption]) -> LongOption | OptError:
    """Find a long option by name or unambiguous prefix."""
    for option in longopts:
        if option.name == name:
            return option
    matches = [option for option in longopts if option.name.startswith(name)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        return OptError("unrecognized", name)
    return OptError("ambiguous", name, [m.name for m in matches])


def glibc_message(error: OptError) -> str:
    """How glibc's getopt describes an error (without the program name)."""
    if error.kind == "invalid":
        return f"invalid option -- '{error.text}'"
    if error.kind == "unrecognized":
        return f"unrecognized option '--{error.text}'"
    if error.kind == "ambiguous":
        possibilities = " ".join(f"'--{c}'" for c in error.candidates)
        return f"option '--{error.text}' is ambiguous; possibilities: {possibilities}"
    if error.kind == "no_argument":
        return f"option '--{error.text}' doesn't allow an argument"
    if len(error.text) == 1:
        return f"option requires an argument -- '{error.text}'"
    return f"option '--{error.text}' requires an argument"


def musl_message(error: OptError) -> str:
    """How musl's getopt describes an error (without the program name)."""
    if error.kind == "needs_argument":
        return f"option requires an argument: {error.text}"
    if error.kind == "no_argument":
        return f"option does not take an argument: {error.text}"
    if error.kind == "ambiguous":
        return f"option is ambiguous: {error.text}"
    return f"unrecognized option: {error.text}"
