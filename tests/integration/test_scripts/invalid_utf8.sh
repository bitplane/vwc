#!/bin/sh

# Bytes that aren't valid UTF-8: a stray continuation byte, a truncated
# sequence, an overlong encoding and 0xff, mixed with valid text.
printf 'ok \200 \303 caf\303\251\n\300\257 \377\377 end\n\343\201' > bad.txt

wc bad.txt
wc -m bad.txt
wc -w bad.txt
wc -L bad.txt
wc -cmlwL bad.txt
