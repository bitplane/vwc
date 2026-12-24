#!/bin/sh

printf "\r\nWindowsy\r\n"           > win.txt
printf "Windowsy\r\nWithout Final"  > win_eof.txt

wc win.txt win_eof.txt
wc -L win.txt win_eof.txt
