#!/bin/sh

# Display widths for -L
printf 'cafe\314\201\n' > combining
printf '\344\275\240\345\245\275\n' > cjk
printf 'zero\342\200\213width\n' > zwsp
printf '\360\237\230\200\n' > emoji
printf '\357\274\241\357\274\242\n' > fullwidth
printf 'x\t\344\275\240\ty\n' > tabbed

for f in combining cjk zwsp emoji fullwidth tabbed; do
    wc -mL "$f"
done
