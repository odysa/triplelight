# A smaller bridge cache when the requested table does not fit

A two-center join may revisit the same key many times. The embedded
reader remembers complete short lists and proved misses for the right
arm. The original 4,096-slot cache requests 96 KiB. Admission allows at
most one eighth of available memory, so a 256 KiB request cannot use it.
Can a compact fallback recover enough reuse to matter?

**Keep this opt-in.** At 256 KiB a smaller cache repeatedly rescued
query 355. Both compact and ordinary entries worked. At 16 MiB the
compact cache reduced tracked memory but lost two completions. None
of the variants resolved the query 126 deadline consistently.

## Matched results

All connected trees with no common center in the [240 original binding
requests](../embedded-forest-01/) form this 27-query panel. Three order
rotations give 81 observations per arm, including repeated queries.
Compare within each block. The later fallback uses a new binary.

| Experiment | Cache | Completed | Timeouts | Completed/s | Mean peak bytes |
|---|---|---:|---:|---:|---:|
| 16 MiB | Original | 60 | 21 | 0.8551 | 101,576 |
| 16 MiB | Same slots, packed | 58 | 23 | 0.8372 | 66,987 |
| 16 MiB | Same bytes, packed | 58 | 23 | 0.8318 | 101,576 |
| 256 KiB fixed | Original | 53 | 28 | 0.7054 | 32,399 |
| 256 KiB fixed | 24 KiB ordinary | 57 | 24 | 0.8132 | 49,693 |
| 256 KiB fixed | 24 KiB packed | 57 | 24 | 0.8165 | 49,693 |
| 256 KiB fallback | Original | 53 | 28 | 0.7002 | 32,399 |
| 256 KiB fallback | 24 KiB ordinary | 57 | 24 | 0.8125 | 49,693 |
| 256 KiB fallback | Adaptive, 12 KiB | 56 | 25 | 0.7908 | 41,033 |

At 16 MiB the same-slot packed arm saved 49,152 bytes in 57 requests
and tied in 24. Both packed configurations lost 126 twice. Doubling
the slot count within the original byte budget did not recover either
loss. The saved bytes are accounting peaks, not RSS reductions.

At 256 KiB the fixed alternatives both gained 355 three times and
216 once. In the separate fallback block the adaptive path gained 355
three times and 357 once but lost 216 once. The loss produced 32 of 98
required rows. Its recorded 5,016-byte peak is below the nominal 12 KiB
table. The data do not attribute this loss to cache hits or eviction.
In that block the ordinary small table gained the same four completions
without losing 216. Its throughput was higher. For 355 the adaptive
path finished in 0.740–0.785 seconds across the three passes. The
original timed out each time. All six tight arms timed out on 126.

The adaptive arm increased throughput by 12.9% relative to original in
its block, with an 8,634-byte higher mean peak. It saved 8,660 bytes on
average compared with the small table. The observations support trying
a smaller allocation when admission fails. They do not establish a
speed advantage from narrower entries at equal memory.

## What is stored

Four direct-mapped entries share one suffix of up to three extra IDs.
The suffix owner is invalidated on displacement. Cache insertion still
requires a complete list of at most four values or a proved miss.
One compact ID uses the two low bits of the original four-bit tag and
30 low payload bits. Admission requires decoding that candidate back to
the full original 64-bit ID exactly. Conversion must succeed for the
key and the entire row before any mutation. A rejected key cannot hit.
Thus no two admitted IDs alias, and unrepresentable values continue
through the ordinary storage path. The zero sentinel remains reserved.
Hashing uses the original key. No persisted IDs or lexical identities
change. The shared suffix rules and replay workspace charge are unchanged.

The adaptive mode first tries the original request. If denied, it halves
the number of compact slots until a power of two down to 256 fits a
nominal one-sixteenth allowance. The existing allocation check and
reservation still apply. The fraction is a policy choice. This leaves
headroom for readers and output. It does not provide a global RSS bound.

## Evidence

[Report](report.txt) includes elapsed request seconds, completion rates,
peak reservation and spill, process RSS, nearest-rank observed p50/p95/p99
in ms, paired differences and all partial row counts. The tails include
interrupts. Negative values in the query tables are partial row counts.
An exploratory breakdown isolates 19 keys with a 48 KiB peak difference
in the first regular pass. This is a post hoc diagnostic. All 27 keys
remain in the main analysis.

Every success matched prior binding digests and independent HDT counts.
Partial counts are bounded by the oracle, which cannot prove individual
bindings. The cache tests separately exercise displacement, overflow
rejection and budget release. [Reproduction](reproduce.md) includes
the exact research base and limitations.
