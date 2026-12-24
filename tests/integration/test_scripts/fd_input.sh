#!/bin/sh

# Inputs that are file descriptors rather than files: pipes, named and not.
yes hello | head -n10000 | wc /dev/stdin
echo "exit: $?"

printf "one\ntwo three\n" > input
wc /dev/stdin < input
echo "exit: $?"

yes hello | head -n10000 | wc - input
echo "exit: $?"
