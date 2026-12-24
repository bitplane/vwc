#!/bin/sh

echo "one" > one
printf "two\nlines\n" > two
printf "one\0two\0" > list
printf "one\0missing\0\0two" > bad_list

wc --files0-from=list
echo "exit: $?"
wc -l --files0-from list
echo "exit: $?"
wc --files0-from=- < list
echo "exit: $?"
wc --files0-from=bad_list
echo "exit: $?"
wc --files0-from=list one
echo "exit: $?"
wc --files0-from=nope
echo "exit: $?"
