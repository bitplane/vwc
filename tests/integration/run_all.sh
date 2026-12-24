#!/bin/sh
# run_all.sh - Run test scripts with both the real wc and vwc, in each locale
#
# Usage: run_all.sh OUTPUT_DIR LOCALES SCRIPT...
#
# LOCALES is comma separated. Results go in OUTPUT_DIR/<script>/<locale>/<wc|vwc>
# (see run_test.sh for what's in there).
#
# This runs once per target, inside the container or on the host, so a whole
# target costs one container start rather than one per test.

HARNESS_DIR="$(cd "$(dirname "$0")" && pwd)"
OUTPUT_DIR="$1"
LOCALES="$2"
shift 2

for script in "$@"; do
    name=$(basename "$script" .sh)
    for locale in $(echo "$LOCALES" | tr ',' ' '); do
        for command in wc vwc; do
            dir="$OUTPUT_DIR/$name/$locale/$command"
            mkdir -p "$dir"
            # (not env -u, which OpenBSD doesn't have)
            (
                unset LANG LANGUAGE LC_CTYPE LC_MESSAGES
                LC_ALL="$locale"
                export LC_ALL
                "$HARNESS_DIR/run_test.sh" "$script" "$dir" "$command"
            )
        done
    done
done
