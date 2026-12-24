#!/bin/sh
# Cases that tell the BSDs apart (and from everything else): invalid and
# partial characters, unterminated last lines, -c/-m order, and directories.

printf 'a\302\240b\n' > nbsp
printf 'a\377 b\n' > invalid
printf 'a\303' > partial
printf 'a\377\376 b\n' > two_invalid
printf 'ab\nlong last line' > unterminated
mkdir dir

for f in nbsp invalid partial two_invalid unterminated; do
    for flags in -l -w -c -m -L -lwm -cm -mc; do
        wc $flags $f
        echo "status: $?"
    done
    wc -m < $f
    echo "status: $?"
done

wc -c dir
echo "status: $?"
wc -l dir
echo "status: $?"
wc -m dir
echo "status: $?"

# OpenBSD's -h, for file sizes in both the fstat and read paths
if [ "$(uname)" = OpenBSD ]; then
    for size in 0 1 1023 1024 1536 102400 1048576; do
        dd if=/dev/null of=sized bs=1 seek=$size 2>/dev/null
        wc -hc sized
        wc -hc < sized
        wc -hlwc sized
    done
fi
