After losing one /138 to the 32768-ID packed pool, keep a displaced
slot's allocation if the replacement fits. Invalidate all capacity
metadata on wrap. Use the same fixed control, 512 slots, 8192 and
32768-ID pools, three rotations, 2 seconds and 16 MiB. Compare each
to its in-build control. Do not infer wrap rates from request times.
Aim for six target successes and under 512 KiB peak. Report all losses.
