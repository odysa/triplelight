# Direction maps before arbitrary later lookups

[Source](../../study/fixtures/directory-points.md)
`723ec3c0bf4967f0dcac1aa8eb1bcddb9d95f1a6` passed 205 tests.
[Registration](../../study/fixtures/directory_points.py)
`1acc4a0c1b776adbc6fc132e67e7c132293d7097` fixed 12 synthetic
inputs with six readers each. All 84 calls, including 12 builds, passed.
Every query answered correctly and each restored image matched.
The [ledger](forest.jsonl) and [summary](forest.txt) retain all cases.
These are logical comparisons. No elapsed claims.

The empty and singleton probes plus the matching-profile calibration
leave nine tests with later requests disjoint from the supplied
(slot, direction) profile. The split uses the same permutation
throughout a comparison. A reversed preference can turn a favorable
profile into a poor deployment.

| Mode | Beats cheaper uniform after planning, all 12 | Beats its equal-size optimistic cache after planning, all 12 |
|---|---:|---:|
| Dense | 4 | 3 |
| Forest-0 | 2 | 1 |
| Forest-1 | 2 | 1 |
| Forest-2 | 2 | 1 |

The empty case tied throughout. Dense had lower total charged traffic
than each forest on every nonempty control. Accounting for the chosen
layout and a known byte price does not guarantee low planning overhead.

In the range control, the two 512-slot regions prefer opposite
directions. Forecast and future requests are disjoint. The 1,024-slot
image serves 32,768 lookups. Forest-1 needs two four-byte records,
compared to 128 bytes of dense bits. It charges 688,128 bytes of lookup
traffic against Dense's 819,200. Its total including planning and
restoration is 1,671,076 versus 1,206,136 for Dense. The cheaper
uniform charges 4,734,976 before free selection, and the eight-byte
optimistic cache charges 4,630,528. The smaller direction map helps
under an eight-byte resident allowance. Both are expensive to plan.
If the same deployment served fresh requests at these per-batch
rates, including preparation and restoration just once, Forest-1
would first beat Dense at five batches. This is only arithmetic on
the reported prices. It does not address adaptation or caching across
batches. Reversing future preferences in range-shift creates a net
loss of 5,291,940 against uniform for Forest-1.

In the lanes control, the raw permutation shifts by 64 modulo 1,024.
Every 64-slot leaf mixes the two preferences. Forest-1 now stores
200 bytes and costs 1,081,344 in lookup traffic. Its solver inspects
171,872 residual arcs cumulatively, against 23,228 for Dense.
The extra preparation turns a positive forecast gain into a loss.
This case also has 64 parallel cycles of length 16. A shared directory
could collapse them, but doing so indiscriminately ties all lane
directions. That is a separate structural budget problem.

Even at zero profile size, the 1,253,567,798-row ceiling with the
21,750,296,393-byte point image bound would require 372,687,709,201
vector bytes for the present Forest-1 solver. No large run is suggested.

```sh
python3 -B study/fixtures/directory_points.py results/staircase/forest.jsonl
```
