#!/bin/sh

printf "lf\n\nonly\n"     > lf.txt
printf "lf\nwithout\nend" > lf_eof.txt

wc lf.txt lf_eof.txt
wc -L lf.txt lf_eof.txt
