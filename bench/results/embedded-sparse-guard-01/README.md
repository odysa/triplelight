# Reuse a sparse guarded intersection across different right predicates

On original WDBench multiple_bgps/357, a role pivot scans a support of
13,789,505 positions against a guard with 9,181,487 members. Only 1,221
centers reach the bridge. A one-block record of these survivors lets
later queries with the same two left arms skip the pivot entirely.

**Scope.** This is an embedded Rust experiment on a local 1,253,567,798-edge
graph, with warm OS caches. The timed family contains one original query
and seven deliberate variations. The gain measures reuse across requests
on one snapshot. It does not measure a single pass of original WDBench.

## Diagnosing the cost

The [diagnostic](census.txt) counts exact distinct right endpoints and
separates time inside a right probe or cache replay (including downstream
consumption) from the rest of the walk. Time outside that region includes
driver access, hashing endpoints and diagnostic overhead. It cannot all be
attributed to the intersection. The exact set is unbounded and absent
from the performance binary.

| Original ID | Bridges | Distinct endpoints | Misses | Multi-value hits | Right-side fraction, lazy / fused |
|---|---:|---:|---:|---:|---:|
| 151 | 8,501,245 | 15,519 | 224,305 | 4,991,444 | 29.8% / 25.6% |
| 435 | 2,802,352 | 236,588 | 1,326,658 | 17,971 | 65.0% / 64.7% |
| 357 | 1,229 | 131 | 132 | 89 | 0.59% / 0.67% |

All six ordered digests matched the original audits. On /357 the two
paths each located 116 short physical rows. All 116 eager rows were
consumed. This sample gives little support to attributing the earlier
/357 regression to wasted decoding. It does not explain that regression.

A failed alternative retained in [warm.tsv](warm.tsv) tried the existing
reject-only and full-reuse semijoin masks. The [trace](trace-mask-4096.err)
shows zero coverage. The pivot returns before the mask installation path.
The three configurations do equivalent pivot work here. Timing differences
give no evidence for mask effectiveness.

## Representation and publication

~~~text
Previously   guard × role → pivot → center, local ordinal → right lookup
First scan   guard × role → pivot → center, local ordinal → right lookup
                                       ↓ delta encode
                             private candidate ≤ 64 KiB
                                       ↓ only on exhaustion
Later scan   full left signature → replay ordered pairs → right lookup
~~~

TL_CENTERS=sparse admits two arms with one fixed object or subject and
one free neighbor when the chosen driver has at least 65,536 positions.
The ordered signature contains both predicates, orientations and fixed
terms. Slots belong to one immutable reader. A signature match supplies
the compact center and the free arm's local ordinal, in original order.
Reopening the leaf on the same snapshot recovers its exact degree and
rank stream. The bridge and right side still run for every request.
Changing the right predicate is safe because nothing about its answers
is cached. Matching the center alone would be insufficient.

The first scan also performs the ordinary join. Cancellation, denial,
a nonmonotone delta or overflow discards the unpublished candidate.
Publication happens after full delivery. Existing entries remain stable
across nested reads. Four shared intersection slots are available. Each
candidate has at most one 65,536-byte payload block. Concurrent builders,
metadata and temporary compaction require additional charged space.
For this family the [trace](audit.err) reported 4,093 payload bytes,
4,197 retained bytes including directory and signature, and a 72,253-byte
publication peak. Dense /151 retained no entry and returned the full
15,860,639 audited rows. The boundary test also checks exact capacity
and rejection of the first additional pair.

## Cross-query experiment

Starting with /357, replace only P30 with P297, P298, P36, P38, P41,
P47 and P625 in that order. Labels 9001–9007 are local derived IDs.
The independent HDT scan matched all 15,987 lexical rows including
duplicates across the eight requests. No answer cache is used. The
control uses the shared suffix and lazy direct lookup. Sparse adds
intersection reuse. Both run the same executable, one request at a time,
with fresh readers for each panel. The per-query timer excludes reader
startup. The ID consumer hashes each row. Both modes reported 103,008
peak tracked query bytes, no tracked spill and about 240 MB process RSS.

| 120 s panel | Control ms | Sparse ms |
|---|---:|---:|
| First /357, includes construction | 1,897.842 | 1,715.926 |
| Seven new right predicates combined | 11,846.663 | 74.301 |
| Second pass, all eight | 12,883.573 | 65.556 |
| All 16 requests | 26,628.078 | 1,855.783 |

Both completed 16/16. The 14.35× ratio of total times is specific to
this deliberately shared family. First use alone shows no reliable win.
Under a separate two-second deadline, the control completed 15/16 and
sparse completed 16/16. The control timed out on derived 9001 with
1,169 of 1,182 rows. A single timeout is insufficient evidence for a
general change in completion rate. In this second panel the first /357
was slower with recording (1,736 vs 1,653 ms). Only two passes per
panel were collected. [All metrics](report.txt) include failed time.

## Opportunity on original requests

The [structural scan](coverage.txt) reads the pinned 2,658-query corpus
and analyzes the 681 multiple_bgps requests. It counts outgoing guard
and bridge signatures without requiring the optimizer to select them.

| Shape | Queries | Signatures | Repeated signatures | Queries in repeat groups |
|---|---:|---:|---:|---:|
| Pair anywhere | 248 | 275 | 77 | 145 |
| Pair followed by a free right leaf | 26 | 28 | 3 | 7 |
| Exact three-edge chain | 10 | 10 | 0 | 0 |

The /357 signature occurs only once in this category. No cross-query
reuse exists within a single pass of the ten exact chains. The broader
counts are opportunities only. Additional constraints, physical planning,
density, slot occupancy and request ordering can prevent reuse. Keep
this experiment opt-in. The next evaluation should record actual admission
and hit rates on unmodified requests before extending the cache.

[Protocol](protocol.md) · [Reproduction](reproduce.md)
