#!/bin/sh

echo hello > hello
mkdir dir

wc hello missing
echo "exit: $?"
wc missing hello
echo "exit: $?"
wc dir
echo "exit: $?"
wc -l hello hello
echo "exit: $?"
