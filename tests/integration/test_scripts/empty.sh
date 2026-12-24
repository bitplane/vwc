#!/bin/sh

# Nothing to count
: > empty
printf "no newline" > no_newline

wc empty
wc -c empty
wc empty no_newline
wc < empty
printf "" | wc -l
wc -L empty
echo "exit: $?"
