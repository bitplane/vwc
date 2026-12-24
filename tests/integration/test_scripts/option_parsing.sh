#!/bin/sh

printf "one two\nthree\n" > file
printf "four\n" > -l

# options after files
wc file -l
echo "exit: $?"

# end of options
wc -- -l
echo "exit: $?"
wc -c -- -l file
echo "exit: $?"

# long options, and abbreviations of them
wc --lines file
echo "exit: $?"
wc --by --wo file
echo "exit: $?"
wc --max-line file
echo "exit: $?"

# grouped short options and repeats
wc -lwc file
echo "exit: $?"
wc -l -l file
echo "exit: $?"
