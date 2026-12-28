# Does the price of another copy change latency?

**Keep the saturated schedule opt-in.** All 2,560 calls matched the registered
typed references. Embedded Rust ID time was 3.04% higher after eviction
and 2.86% higher on repeat with saturation. Both HTTP averages changed by under 0.3% and
reversed direction when one large query was removed. Median improvements
on repeat Rust came with a longer tail. The two arms occupied disjoint run
positions in each interface. These comparisons cannot isolate a policy effect.

![Per-block time ratios for ten path cases. Both Rust means are below 0.98. Both HTTP means cross one when query 143 is omitted.](figure/sat8-primary.svg)

The graph has 1,253,567,798 triples. These ten cases previously reached the
path operator. Selection, order and limits were frozen before execution.
The [assignment record](replay/order.json) covers all eight policies.
The primary comparison keeps meeting, integer precision and the certified
copy budget fixed. It changes cumulative reserve (arm 4) to saturation at
the full copy bound (arm 5). A comparison to the frozen main changes more
than one decision.

## How to read the numbers

The experiment ran eight blocks on one Linux boot. Every policy got both
interfaces and two fresh-process starts. In the first start, all six store
files had zero resident pages at the session boundary. The second start
followed without eviction. Requests later in a session could reuse pages.
Each point divides the ten-query sum for arm 4 by the sum for arm 5.
Above one favors saturation. Geometric means weight each block equally.

| Interface | Start | 4 / 5 | Arm 5 wins | p95 ms, 4 → 5 | Peak MiB, 4 → 5 |
| --- | --- | ---: | ---: | ---: | ---: |
| Rust IDs | After eviction | 0.97052 | 1/8 | 2,137 → 2,175 | 7,035 → 7,016 |
| Rust IDs | Repeat | 0.97220 | 1/8 | 1,891 → 1,968 | 5,680 → 5,629 |
| HTTP | After eviction | 0.99756 | 5/8 | 3,566 → 3,577 | 7,045 → 7,054 |
| HTTP | Repeat | 0.99734 | 5/8 | 3,027 → 3,084 | 5,762 → 5,693 |

The Rust ID clock ends before typed export. HTTP includes request and
response handling. The [analysis](analysis/README.md) gives p50, p99,
throughput, all paired differences and sensitivity to block, order and
query composition. With 80 durations per arm and setting, nearest-rank
p99 equals the observed maximum. None of the runs timed out or restarted.

The reference set at registration used Jena for `c2rpqs/234` and the
earlier HDT reference for nine queries. That is 256 and 2,304 requests
respectively. A [later full-graph Jena check](answers/README.md)
matched all ten reference bags, including five earlier timeouts.
Those checks cover 732,075 rows across distinct bags. Both policies also answered `/143`, whose omission moves
the HTTP means to 1.00115 and 1.00101. The omission tests sensitivity.
The primary result retains every assigned query.

## Reproduce the comparison

Run `bash bench/results/wd-saturation-01/check.sh` from the repository root.
The [replay](replay/README.md) validates assignments, recorded grades,
resource checks, session order and available diagnostic fields. The
separate [analysis](analysis/README.md#reproduction) regenerates all tables
from the sealed session records, and the [figure](figure/README.md)
regenerates the chart. The checks need no store or network.

Raw result terms, traces, credentials and machine identities are excluded.
A reader can audit every recorded comparison but cannot reconstruct bags
from the released commitments. The primary comparison is conditional on
this graph, order, workload and pair of worker builds. A full-corpus claim
requires a separate acquisition.
