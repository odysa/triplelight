# Choosing the physical axis for unordered projections

An open edge can be enumerated in either direction. A compressed predicate
frame has a primary row direction. Driving from the other side may repeatedly
reconstruct reverse rows even when the requested projection imposes no order.
This experiment uses the orientation already recorded in the frame.
No additional index or query-specific timing model is needed.

## 39 original single edges selected by the previous volume window

| Alternating schedule | Subject complete | Stored axis complete | Subject seconds | Stored axis seconds |
|---|---:|---:|---:|---:|
| 2 s inclusive deadline | 32 | 36 | 28.1634 | 26.0279 |
| 2 s inverted first position | 32 | 35 | 28.6074 | 26.6131 |
| 12 s inverted diagnostic | 39 | 39 | 33.1099 | 28.8955 |

Both short passes gained single_bgps/109, /257 and /259 without losing a
control success. Only the first also gained /128, finishing within 3 ms of
the deadline. Across both passes, 64 vs 71 completions took 56.771 vs 52.641
request-seconds including failures. These are repeated attempts on the same
39 requests. Neither the number of distinct queries nor the whole-corpus
throughput improved by that ratio. Tracked peak reservation was 20,368 bytes
in both arms. RSS moved in both directions.

An earlier diagnostic forcing object order on all 39 requests gained five
and lost eight. Subject delivery including hashing took 0.1612 of 28.4331
seconds. The timer does not separate row construction, graph access, and
other work outside the consumer. It does rule out consumer hashing as the
dominant cost here.

## Ten larger original queries outside the development cohort

The operator budget rose from 16 to 64 MiB to admit larger projections under
the same window. At two seconds both arms completed one request each.
The stored axis gained /118 and lost /238. Eight requests timed out on both
paths. No improvement in completion or throughput on this cohort.

At 12 seconds both completed all ten in 42.1608 vs 35.5130 seconds. Only
/104 changed its ordered digest. That request alone went from 11.023 to
4.631 seconds, accounting for 6.392 of the 6.648 seconds saved. The short
deadline crossings on /118 and /238 are weak evidence for a routing effect.

## Correctness boundary and handoff

An immutable physical row contains every edge of that center once. Swapping
the driver and leaf and remapping their projection slots therefore preserves
the multiset for two distinct projected variables and one fixed predicate.
It can change iteration order. Apply this only to the direct projection of
a single BGP without modifiers, after volume admission and before delivery.
No change to ordered, correlated, bound, multi-edge or aggregate queries.
Readers without a preference keep the subject driver. TL_OPEN_PIVOT=physical
is opt-in in the research reader with TL_STAR_SINGLE=window. No default change.

Both extended runs checked all 49 counts against an independent HDT scan.
The cross-direction additive bag screens matched. Ordered digests differed
for 12 queries. The screens do not independently establish binding identity.
The [report](report.txt) retains all timeout counts and partial deliveries.
See [the design](plan.md) and [reproduction instructions](reproduce.md).

Local embedded Rust only, warm OS cache, 1,253,567,798 edges and a separate
128 MiB graph target per reader. The 39 queries are selected from the
[previous experiment](../embedded-integrated-01/). The additional ten were
held out of the direction diagnostic, not of earlier corpus measurements.
A follow-up should directly measure frame decodes and rank lookups per
delivered pair on /74 and /122, which missed both short deadlines in both
arms. The independent replay below addresses /104.

## Independent check of the largest measured saving

A separate [lexical replay](lexical/replay.sh) of /104 decoded every pair
from the pinned HDT and from the physical reader. Sorting without deduplication
and comparing byte for byte matched all 2,682,328 pairs. The dump and timed
physical runs shared the same ordered ID digest. This check covers /104 only.
