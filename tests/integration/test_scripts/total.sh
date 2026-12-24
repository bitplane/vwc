#!/bin/sh

echo "one" > one
printf "two\nlines\n" > two

for when in auto always only never bogus; do
    echo "--total=$when, one file:"
    wc --total=$when one
    echo "exit: $?"
    echo "--total=$when, two files:"
    wc -l --total=$when one two
    echo "exit: $?"
done

wc --total one two
echo "exit: $?"
