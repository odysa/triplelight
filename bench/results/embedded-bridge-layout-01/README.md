# Avoiding repeated leaf decoding at fixed memory

This experiment addresses a failure of a uniform cache allocation on
[two original WDBench chains](../embedded-projected-leaves-01/). A wider
entry helped /151, but /435 did better with more keys. Both workloads
project all three variables. Each incoming bridge must replay every
right-hand binding with its original multiplicity.

## One shared suffix for four endpoints

The prior 96 KiB direct-mapped array stores 4,096 entries of 24 bytes.
Each includes a full endpoint ID, one value and the reader reservation.
The alternative groups four slots into one 96-byte bucket. The first
64 bytes store four exact endpoint/first-value pairs. The last 32
bytes identify one owner by its full key and hold ranks 1 through 3.
Across the table, one scalar stores the largest reader reservation seen.
The retained arrays are equal in size. This does not constrain stack
layout or allocator overhead. The measured query peaks agreed.

~~~text
Prior     key -> one of 4096 slots -> empty or one value
Shared    key -> bucket, slot -> empty or first value
                    |                 |
                    +-- owner match --+-> append complete suffix
                    +-- conflict -------> invalidate old owner's slot
~~~

**Why an eviction cannot truncate a result.** A key has one deterministic
primary slot. A cache miss changes no result. An insert is allowed only
after an exact empty probe, or normal completion with every requested
list rank captured for a width of one to four. Incomplete reads and
larger lists cannot populate a slot. An insert into the owner's primary
first detaches the old suffix. An insert needing an occupied suffix
invalidates the previous primary before reassigning the owner. Hence
every live multi-value primary still owns its complete suffix. A hit
tests both the exact primary key and the owner key, never just a hash.
Every hit replays all values for this particular incoming edge. The
table belongs to one query, one snapshot and one fixed right arm.
Hits on nonempty lists temporarily reserve the maximum recorded reader
workspace. On reservation failure the operator falls back to the reader.

This is a cache policy for factorized execution. It can avoid repeated
physical probes, but the consumer still enumerates and hashes every row.
Two frequent multi-value endpoints in the same bucket can evict one
another on every access. There is no bound on speedup.

## Equal-capacity comparison

[Two passes](split.tsv) alternate the order for each query. The same
executable runs per-mode readers. Both modes reported 106,272 bytes
peak query reservation, including their 98,304-byte table. Median here
is the midpoint of just two observations. Report both timings in
seconds to expose variation.

| Original query | Single value | Shared suffix | Ratio of medians |
|---|---:|---:|---:|
| multiple_bgps/151 | 37.515, 37.539 | 9.859, 9.447 | 3.888× |
| multiple_bgps/435 | 19.629, 18.996 | 18.663, 16.908 | 1.086× |

Four requests per method took 113.680 and 54.878 seconds respectively.
All eight ordered digests matched the independent audit. RSS was
239,812,608 and 238,059,520 bytes. The small difference on /435 is
insufficient to infer a stable win. This comparison does not establish
a two-second completion or a cold-cache benefit.

## Can exact weights prune projected results?

For an outgoing bridge B and a single outgoing right predicate R,
the sum of R degrees over B neighbors is zero exactly when the
subject has no successful extension. The fixed guard and the
structural B arm already match. The driver visits each subject
in increasing order. A monotone compressed lookup recovers the
sum from the subject's B degree plus the residual stream. Reject
only zero. Every survivor still goes through full ranked projection.

The [residual ablation](zero.tsv) used the 1,024-slot four-value table
in both processes. Before timing, **both** built the same 9,057,579
and 236,951 byte residual streams. The control spent 14.352 seconds
building them and the filter process spent 15.214 seconds.

| ID | Candidates | Rejected | Control seconds | Filter seconds |
|---|---:|---:|---:|---:|
| 151 | 6,446,811 | 2,917 | 12.246, 12.185 | 12.156, 11.987 |
| 435 | 2,789,336 | 32,379 | 21.714, 21.142 | 22.977, 20.469 |

The filter took 67.588 seconds across four requests against 67.287
for the control. Even excluding construction there is no net win.
Only 0.045% and 1.16% of candidates could be removed. On this pair
the extra table has little justification for projection alone.

## Opening a single right leaf

The [point ablation](point.tsv) retains the four-value memo for both
methods. On a miss the general operator opens a star, allocates rank
windows and sets up a search over a singleton center. For a fixed
center and exactly one free arm, the specialized operator resolves the
role and degree in one reader lease. It releases the lease before the
callback, retains just one rank window and decodes values only when
requested. A missing center emits nothing. No fixed guard or multi-arm
intersection takes this shortcut.

| Original query | General star, seconds | Single leaf, seconds | Ratio of medians |
|---|---:|---:|---:|
| 151 | 12.659, 12.838 | 10.804, 10.848 | 1.178× |
| 435 | 24.292, 22.586 | 19.741, 17.253 | 1.267× |

Total time fell from 72.375 to 58.646 seconds. Query peak reservation
fell from 57,120 to 53,856 bytes. Both modes used the same new binary
and neither built any weight stream. Separate forward and reverse tests
on two stored orientations cover empty and literal centers, repeated
and backward ranks, reentry, denied allocations and stopped consumers.
This ablation does not estimate the interaction with the shared suffix.

## Scope and verification

These are embedded Rust runs on one warm local graph of 1,253,567,798
triples. Request times include full rank enumeration and ordered ID
hashing. Dictionary decoding and sorted lexical file output were run
separately. Each mode has a persistent process and one request is active
at a time. Both passes reverse the order within each case. The deadline
is 120 seconds. A 1 MiB tracked query budget excludes the 128 MiB graph
target, process runtime and external audit files. A faster ID consumer
does not establish the same gain for decoded results or HTTP.

All three ablations are opt-in. The two development queries and
additional fixed-shape cases do not represent the full corpus. See
[reproduction and prerequisites](replay.md).

## Transfer to the other eight exact guarded chains

The [roster](roster.py) selects all ten exact three-edge guarded
chains from the original multiple_bgps requests, omitting /151 and
/435 used in development. These are additional tests on the same
graph. Past work has studied these queries. They are not a blind
evaluation on a new dataset.

The direct HDT scan generated [944,065 rows](counts) over the eight
additional requests. Ordered ID streams from the split reader were
decoded separately and checked against sorted complete lexical bags,
including the zero-row case and the different join variable order on
/515. Across these eight and the prior two audits, 19,633,626 rows
were checked. Each of the [32 timed streams](transfer.tsv) matched its
audit. No tracked query spill was reported.

| ID | Rows | Single ms | Shared ms |
|---|---:|---:|---:|
| 126 | 335,165 | 2620.522, 2751.167 | 2436.059, 2348.588 |
| 286 | 585 | 9.528, 8.851 | 9.731, 8.143 |
| 354 | 13,087 | 52.458, 48.095 | 64.851, 47.278 |
| 355 | 546,090 | 713.344, 763.065 | 718.854, 771.601 |
| 356 | 8,504 | 42.531, 51.803 | 42.649, 74.861 |
| 357 | 1,327 | 1515.342, 1623.378 | 1521.059, 1571.831 |
| 438 | 0 | 0.180, 0.236 | 0.215, 0.174 |
| 515 | 39,307 | 144.721, 182.281 | 123.209, 142.548 |

Total request time fell 6.1% from 10.528 to 9.882 seconds, almost
entirely due to /126. Excluding /126 leaves 5.156 and 5.097 seconds.
All three P17/P297 cases (/354, /355, /356) had worse median times,
with /356 up about 25%. The two observations per case do not isolate
whether that comes from collisions, lookup overhead or run variation.
Both configurations reported a query peak of 106,272 bytes. These
regressions argue against enabling the layout unconditionally.

[All recalculated metrics](report.txt) include per-process RSS.
