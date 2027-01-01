# Exact degree reuse in linked star groups

## Why a separate table for degrees?

In an independent linked star, fix a snapshot, predicates, guards,
directions and the variable at the bridge. For one bridge endpoint, every
guard contributes zero or one and at most one unconstrained right arm
contributes its degree. The resulting multiplier is a function of that
endpoint alone. Equal endpoints still contribute independently to each
outer binding. A stored zero is a negative certificate. No partial result,
cursor or borrowed row can be installed. The table is query-local.

The general cache spends 24 bytes on key, value and replay workspace.
A count needs no replay workspace. For keys in the interval
[2^60, 2^60 + 2^32), subtract the lower endpoint, then multiply by
0x9e3779b9 modulo 2^32. This is a permutation since the multiplier is odd.
In a table with 2^b slots the high b bits specify the slot. The low
32-b bits go into the upper 32-b bits of that slot's 32-bit word.
Store degree + 1 in the b available low bits. If either key or value
is out of range, skip insertion and retain the ordinary probe.

A hit requires an identical slot address and stored upper field and a
nonzero low field. The two comparisons determine the complete permuted
key, hence the complete original key. Collisions can only evict entries.
The largest representable degree is 2^b - 2. The table reserves its
storage before allocation and declines when it would consume over half
of currently available tracked memory. The old cache remains an option
on decline. General value replay uses the original cache throughout.
This is an opt-in experiment on the private 1646 engine.

## Three previous timeouts, relaxed to 60 seconds

Wikidata, 1,253,567,798 triples, Apple M1 Max, embedded Rust, ID consumer.
One observation per cell. Rotate the first process by query. Time in
seconds includes parsing counts and hashing ID/count pairs. The traced
runs include counters. Every completed stream matches the prior
[1646 audit](../embedded-star-groups-03/pivot1646.tsv).

| Case | 24 KiB full | 32 KiB packed | 128 KiB packed | Hit rate full → 128 KiB |
|---|---:|---:|---:|---:|
| 151 | 7.866 | 7.333 | 7.346 | 93.0% → 99.5% |
| 435 | 7.745 | 6.016 | 5.497 | 38.2% → 74.3% |
| 144 | 10.548 | 9.985 | 10.359 | 37.6% → 74.4% |
| Total | 26.159 | 23.334 | 23.203 | |

The largest table saved over a million probes on 435. On 144 it
avoided more probes than the 32 KiB table but ran slower. On 151 the
miss count fell from 595,087 to 41,732, yet elapsed time fell only 6.6%.
Endpoint reuse alone cannot remove the cost of recovering bridge keys.
All nine observations exceeded the original two-second deadline.

## Reversing order with a smaller table

The second build compares 4,096 packed slots (16 KiB) against 1,024 full
slots (24 KiB). In each pass rotate the first process, then swap the
process order for the next pass. All six pairs favored the smaller
table, though 435 on the second pass differed by less than 1%.
Total time was 24.959 → 23.851 s and 25.248 → 23.994 s.
Combining passes within each case gives reductions of 3.11% for 151,
3.66% for 435 and 6.51% for 144. The tracked peak fell by 8,192 bytes
in each case. Whole-process RSS differed by only 180,224 bytes.
All twelve ordered digests matched, with zero spill and no two-second
completions. The two passes do not establish a stable effect size.

## Restore the deadline and the IRI consumer

Run all 29 [derived grouped queries](../embedded-star-groups-01/roster.tsv)
three times with a two-second deadline, delayed IRI decoding, 128 MiB
graph cache and 1 MiB tracked query budget. Each mode runs first,
second and third once per case. Each has 87 attempts. Throughput counts
completed queries divided by the sum of all its attempt times including
timeouts. Common elapsed time covers 76 query/pass pairs that all three
modes completed. RSS is the larger high-water mark across the two
process starts, in bytes.

| Degree table | Complete | Queries/s | Common seconds | Peak RSS |
|---|---:|---:|---:|---:|
| Full 24 KiB | 78 | 1.636 | 26.482 | 243,056,640 |
| Packed 16 KiB | 78 | 1.659 | 25.886 | 238,960,640 |
| Packed 128 KiB | 76 | 1.544 | 27.220 | 242,810,880 |

All 232 successes match the previous audit. All 29 failures were
timeouts. Cases 151, 435 and 144 still failed every time. The largest
table also lost case 357 twice and had lower throughput than full on
all three passes. On 126 it was consistently fastest. The smallest
table had lower throughput than full on the first pass. Its combined
1.4% throughput gain is modest and it did not increase completion.
Every mode peaked at 407,432 tracked bytes on the panel. Savings for
linked counts do not imply a reduction in the panel maximum. No spill
was recorded. Preserve the default. Next isolate the cost of recovering
the bridge key itself on the high-hit cases.

See [replay and limitations](replay.md) for the two checks, raw data
layout and source dependencies. These are local, embedded, selected
aggregates. No original WDBench or HTTP improvement is implied.
