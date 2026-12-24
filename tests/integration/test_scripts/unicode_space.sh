#!/bin/sh

# Which characters split words? NBSP, figure space, narrow NBSP, em space,
# ideographic space, next line, and the ASCII separators FS/GS/RS/US.
printf 'a\302\240b\n' > nbsp
printf 'a\342\200\207b\n' > figure
printf 'a\342\200\257b\n' > narrow
printf 'a\342\200\203b\n' > em
printf 'a\343\200\200b\n' > ideographic
printf 'a\302\205b\n' > nel
printf 'a\034b\035c\036d\037e\n' > separators

wc -w nbsp figure narrow em ideographic nel separators
POSIXLY_CORRECT=1 wc -w nbsp figure narrow em ideographic
