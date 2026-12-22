# Do the reachability gains survive result materialization?

On these **15 selected stress queries** the opt-in combination raised
completion from 40/60 to 56/60 on each of HTTP, Rust IDs and Rust owned
terms. All 288 completed calls across the three jobs had the expected
HDT typed result bag. The remaining 72 hit memory limits. This is
evidence about hard cases. The selection does not estimate a speedup on
the 2,658-query corpus.

## Matched observations

For ten queries every attempted pair completed, had independent
reference coverage and agreed across interfaces. We took each policy's
median over two mirrored blocks of two launches, divided base by
integrated per query and took the equal-weight geometric mean. Each
ratio below uses that same set. The last column removes each eligible
query in turn. It measures sensitivity to membership, without claiming
a confidence interval.

| Interface | Comparable pairs | Geometric mean | Removing one query |
| --- | ---: | ---: | ---: |
| HTTP | 40 | 5.474× | 4.355–6.595× |
| Rust IDs | 40 | 6.352× | 4.629–7.779× |
| Rust owned | 40 | 5.153× | 4.066–6.170× |

No common query had a slower integrated median on any interface.
The large effect is uneven. For example, on owned terms `c2rpqs/143`
fell from 174.132 s to 4.007 s, while `c2rpqs/124` moved from
491.0 ms to 481.8 ms. Check all single-launch choices and exact
medians in [report.json](report.json).

On every interface `c2rpqs/6`, `c2rpqs/152`, `c2rpqs/273` and
`paths/201` recovered from memory refusal on all four attempts.
`c2rpqs/217` ran out of query memory on both arms every time.
These five cases are excluded from the ratios above. None is given
a timeout penalty or a fabricated completion time.

## Latency, rate and memory

Latencies below are nearest ranks over the 40 or 56 **completed**
exchanges for the given arm, so populations differ. Rates count
completions per second of exchange wall time across all 60 attempts,
including failures. Measurements are serial. Cgroup and process peaks
are in GiB and include more than the query allocator. The cgroup tracks
a worker's whole lifetime and includes the cache.

| Interface | Arm | p50 ms | p95 ms | p99 ms | Complete/s | Cgroup | Process HWM |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| HTTP | Base | 1,602.364 | 170,288.416 | 172,568.816 | 0.046 | 7.450 | 6.976 |
| HTTP | Integrated | 487.937 | 4,004.974 | 4,042.706 | 0.997 | 6.943 | 6.808 |
| Rust IDs | Base | 1,481.247 | 168,649.477 | 168,819.997 | 0.046 | 7.429 | 6.883 |
| Rust IDs | Integrated | 477.598 | 1,539.265 | 1,588.581 | 0.980 | 6.757 | 6.616 |
| Rust owned | Base | 1,673.692 | 172,173.548 | 177,577.853 | 0.045 | 7.522 | 6.907 |
| Rust owned | Integrated | 499.798 | 3,970.585 | 4,159.994 | 0.953 | 7.150 | 6.773 |

The HTTP clock includes a new loopback connection and the entire reply.
The Rust clocks include visiting the ID slices or materialized terms.
Export to the independent checker is included in exchange time. Whole
jobs, including startup, bookkeeping, matching and shutdown, completed
0.090, 0.090 and 0.089 calls/s respectively across both arms.

## Protocol and reproduction

The [frozen experiment](../../vldb/wdbench/result-interfaces.md) uses
the 1,253,567,798-triple derived WDBench snapshot. All eight launches
per interface share a GCP boot and the same binary per interface. Base
has no CRJ settings. Integrated sets `TL_CRJ=auto`, `TL_CRJ_SUPPORT=bits`
and `TL_CRJ_CLOSED=components` together. The order was ABBA then BAAB,
four threads, 6 GiB cache, 1 GiB query budget, 12 GiB worker group,
180 s query deadline plus 2 s grace and at most 1M rows / 512 MiB.
OS cache state is uncontrolled here. No single component, warm-cache
effect or dispatch decision is identifiable from this contrast.

The engine pin is `ed33705aefcbf06dd5332fd5cf146186be2130e9`. It
predates the later RDF comparison fix. The driver is
`e00d7778a5c296e8d4c80a727c98a2a6b2124ff4`. Each archive contains
every attempt, worker and measurement contract. It retains digests
and resource counters, leaving private query answers out of the
publication. From the repository root run

```sh
d=bench/results/crj-interfaces-1
python3 -B bench/vldb/wdbench/owned_report.py "$d/http.json.gz" "$d/ids.json.gz" "$d/owned.json.gz" --verify "$d/report.json"
```

The replay checks assignments, typed digests and clock arithmetic
from existing records. Generating the HDT answers again requires the
registered independent reference data. No original failure is promoted
to a match by this replay.
