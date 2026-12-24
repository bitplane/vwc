#!/bin/sh

# Control characters in words and lines
printf 'a\001b \002 \003\004\n' > ctrl
printf 'tab\tvtab\vff\fcr\rend\n' > spacing
printf '\033[1mbold\033[0m\n' > ansi
printf '\177\177 del\n' > del

for f in ctrl spacing ansi del; do
    wc "$f"
    wc -mL "$f"
done
