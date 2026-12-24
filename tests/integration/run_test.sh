#!/bin/sh
# run_test.sh - Run one test script with either the real wc or vwc as `wc`
#
# Arguments:
# $1 - Test script path
# $2 - Output directory
# $3 - Command to run as wc (either "wc" or "vwc")
#
# Writes to the output directory:
#   syntax      exit code of `sh -n` on the script (must be 0 for the real wc)
#   stdout      stdout of the first run
#   stderr      stderr of the first run
#   exitcode    exit code of the first run
#   combined    stdout and stderr of the second run, interleaved
#   work1/      the first run's working directory (files it created)
#   work2/      the second run's working directory
#
# Each run gets a fresh working directory and /dev/null as stdin.

# don't have realpath in POSIX
TEST_SCRIPT="$(cd "$(dirname "$1")" && pwd)/$(basename "$1")"
OUTPUT_DIR="$2"
WC_COMMAND="$3"

# Kill hung scripts if we can. macOS has no `timeout`.
if command -v timeout >/dev/null 2>&1; then
    LIMIT="timeout 120"
else
    LIMIT=""
fi

# Create temp directory for PATH manipulation
TEMP_DIR=$(mktemp -d)

# Create symlink from wc to the specified command
ln -sf "$(command -v "$WC_COMMAND")" "$TEMP_DIR/wc"

# Run the test with our modified PATH, capturing all outputs
export PATH="$TEMP_DIR:$PATH"

mkdir -p "$OUTPUT_DIR/work1" "$OUTPUT_DIR/work2"

sh -n "$TEST_SCRIPT" > /dev/null 2>&1
echo $? > "$OUTPUT_DIR/syntax"

cd "$OUTPUT_DIR/work1" || exit 1
$LIMIT "$TEST_SCRIPT" > "$OUTPUT_DIR/stdout" 2> "$OUTPUT_DIR/stderr" < /dev/null
echo $? > "$OUTPUT_DIR/exitcode"

cd "$OUTPUT_DIR/work2" || exit 1
$LIMIT "$TEST_SCRIPT" > "$OUTPUT_DIR/combined" 2>&1 < /dev/null

# Clean up
rm -rf "$TEMP_DIR"
