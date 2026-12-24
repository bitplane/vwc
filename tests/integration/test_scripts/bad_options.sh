#!/bin/sh

echo hi > file

wc -x file
echo "exit: $?"
wc --bogus file
echo "exit: $?"
wc -lx file
echo "exit: $?"
wc --lines=3 file
echo "exit: $?"
