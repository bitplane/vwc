---
features: ["asciinema"]
---
# 🚻👀 `vwc`

Like `wc`, but with a live preview output to stderr if it's a tty.

![cast](https://bitplane.net/dev/python/vwc/vwc.cast.png)

## ▶️ installing

```bash
$ pipx install vwc    # or uvx
$ echo "hey" | vwc -l
1
```

## 🎭 What it pretends to be

`vwc` finds the real `wc` on your `PATH`, reads its binary to see what it is,
and copies its output, errors and exit codes byte for byte:

* GNU coreutils 8.30 to 9.11, including version differences (`--total`,
  what counts as a word, non-breaking spaces, when errors are reported)
* uutils coreutils (Ubuntu's default `wc` since 25.10)
* BusyBox 1.35 to 1.37 (as built on Alpine)
* FreeBSD, macOS, OpenBSD and NetBSD

Character classes and display widths come from your C library, in your
locale, so they agree with the real thing. `--help` and `--version` hand over
to the real `wc`, because their text depends on how your distro built it.

Set `VWC_PLATFORM` (e.g. `gnu-9.4`, `busybox-1.37`, `uutils`, `openbsd`,
`macos`) to pretend to be something else.

Python replaces a `C` locale with a UTF-8 one when it starts. On Linux we can
tell, but without `/proc` (macOS and the BSDs) we have to guess, and on Python
3.15 and later the guess can be wrong if `LC_CTYPE` is set or the locale isn't
installed. Set `LC_ALL` to make it unambiguous.

## 🧪 Testing

```bash
$ make test                                  # unit tests + every container target
$ VWC_TARGETS='gnu-*' make test              # some targets (globs work)
$ VWC_TARGETS=local make test                # against this machine's wc
$ VWC_TARGETS=gnu-9.7 make coverage          # coverage includes the containers
```

Each script in `tests/integration/test_scripts` runs with the real `wc` and
with `vwc`, in the `C` and `C.UTF-8` locales, on each target in
`tests/integration/targets.py`, and everything has to match. Linux targets
run in podman; CI runs FreeBSD, OpenBSD, NetBSD and macOS natively.

## ✅ To Do

- [x] Detect platform and mirror it
- [x] Integration tests
  - [x] Create runner
  - [x] Containers
    - [x] GNU (8.30 → 9.11, glibc and musl)
    - [x] uutils
    - [x] BusyBox
    - [x] BSD (FreeBSD/macOS/OpenBSD/NetBSD in CI)
  - [x] Coverage
    - [x] Prove it: merge `.coverage` from containers
    - [x] Write more tests
- [x] OpenBSD and NetBSD
- [ ] Translated messages in non-English locales
- [ ] Performance tune
  - [ ] Evaluate options
    - [x] `numba`
      - fast on large files
      - slower on small ones, even with cache
      - bulky af
      - difficult to install
    - [ ] `Cython`
      - requires pre-built wheels
      - can we execute without compiler?
    - [ ] `pypy`
      - is this still as good as it used to be?
      - is it more available?
  - [ ] Implement one or more of them
  - [ ] Add to test suite
- [ ] Record `asciinema` video(s)

## 💣 Known bugs

- BusyBox closes stdin on first ctrl+d, gnu does not
- GNU's `--debug` is accepted but says nothing
- BusyBox built against glibc would word its option errors differently
- Performance is still pure Python, though it now counts a chunk at a time

## ⚖️ License

WTFP with one additional clause:

- ⛔ Don't blame me

## Links

- [🏠 home](https://bitplane.net/dev/python/vwc)
- [🐱 github](https://github.com/bitplane/vwc)
- [🐍 pypi](https://pypi.org/project/vwc)
- [📖 pydoc](https://bitplane.net/dev/python/vwc/pydoc)
