#!/bin/sh

# Column widths depend on file sizes, stdin and the number of columns
# sparse, so they don't take up space
dd if=/dev/zero of=big bs=1 count=0 seek=1234567 2>/dev/null
dd if=/dev/zero of=bigger bs=1 count=0 seek=12345678 2>/dev/null
echo small > small

wc small
wc -l small
wc small big
wc -c small big
wc small bigger
wc -l bigger small
# shellcheck disable=SC2094 # only reading
wc small - < small
wc -c < bigger
