# What changes when Rust returns owned terms?

[Two complete owned-term sweeps](../../bench/results/wd-owned1/)
extend the [ID and HTTP comparison](../../bench/results/crj-fresh1/).
The six sweeps assigned all 2,658 WDBench queries on the same
1,253,567,798-triple derived graph. We independently checked **all**
7,273 complete answers, including 1,209 query IDs present in all six
runs. No complete bag differed. The remaining 8,675 assignments did
not produce complete bags. Even under the integrated policy, fewer
than half the assigned queries completed on any one interface.

```mermaid
flowchart LR
    subgraph Before
        Q[Ordered requests] --> I[Embedded IDs]
        Q --> H[Loopback HTTP]
    end
    subgraph After
        Q --> O[Owned RDF terms]
        I --> R[Replay six separate schedules]
        H --> R
        O --> R
        R --> B[Check every complete bag independently]
        R --> F[Retain every status and wall clock]
        B --> C[Compare within each interface]
    end
```

## Exposure and coverage

B is the default policy. I selects automatic CRJ, support bits and
closed components together. Both used engine revision
`ed33705aefcbf06dd5332fd5cf146186be2130e9` and the same immutable
store. This revision precedes the later term-identity fix. The
[ID and HTTP trials](fresh_pair.py) ran ID B, ID I, HTTP I, HTTP B.
The separate owned-term build ran B then I later in the same boot.
The local boot file gives the two pinned SHA-256 values with and
without a trailing LF. The [two archive formats](rescore.md)
record different digests. Public replay enforces each protocol's
pins and the order of runs. Relating those boot hashes requires
the original file. Other work occurred between campaigns.

Latency in milliseconds uses nearest ranks over complete answers
in each run. Throughput uses whole-job elapsed time including
failures and restarts, with one-second clock resolution on the
earlier jobs. Query deadlines were 60 seconds, with 100,000-row
and 32 MiB output caps.

| Interface | Complete | p50 | p95 | p99 | Attempts/s | Complete/s |
|---|---:|---:|---:|---:|---:|---:|
| Rust IDs B | 1,209 | 3.06 | 852.69 | 8,015.85 | 0.758 | 0.345 |
| Rust IDs I | 1,214 | 2.49 | 702.81 | 3,764.31 | 0.840 | 0.384 |
| HTTP B | 1,211 | 14.10 | 810.14 | 3,668.35 | 0.477 | 0.217 |
| HTTP I | 1,215 | 13.82 | 778.81 | 3,102.62 | 0.482 | 0.220 |
| Rust owned B | 1,210 | 20.62 | 873.25 | 6,113.17 | 0.463 | 0.211 |
| Rust owned I | 1,214 | 18.56 | 804.11 | 3,749.71 | 0.483 | 0.221 |

The [clocks](../../bench/vldb/wdbench/README.md#owned-result-worker)
end at different boundaries. Rust ID mode visits ID slices. Owned
mode also decodes terms and visits the results. Both validate
through bounded output after stopping the interface timer. HTTP
includes the loopback connection, POST and the final JSON byte.
Compare policies within one interface. A difference between
interface medians cannot isolate the cost of term decoding.

| Interface | Memory limit | Worker OOM | Rows over cap | Bytes over cap | Timeout | Unsupported blank node |
|---|---:|---:|---:|---:|---:|---:|
| Rust IDs B | 751 | 0 | 643 | 1 | 10 | 44 |
| Rust IDs I | 748 | 0 | 644 | 1 | 7 | 44 |
| HTTP B | 752 | 0 | 116 | 530 | 5 | 44 |
| HTTP I | 748 | 0 | 116 | 531 | 4 | 44 |
| Rust owned B | 752 | 58 | 582 | 1 | 11 | 44 |
| Rust owned I | 748 | 57 | 584 | 1 | 10 | 44 |

The same four memory refusals became complete under I on all
three interfaces, at `c2rpqs/6`, `/152`, `/273` and `paths/201`.
They added 1,537 rows in the owned runs. Rust IDs also recovered
`c2rpqs/320` from timeout. In contrast, `c2rpqs/143` moved from
timeout to a cap on every interface. Rust IDs changed
`paths/129` from timeout to a memory refusal. The owned worker
changed `single_bgps/234` from OOM to the row cap. None of these
three changes yielded a checked bag.

The owned runs reached the full 12 GiB worker cgroup limit.
Observed process high-water marks reached 12,835,868,672 and
12,848,353,280 bytes, with 58 and 57 unavailable samples. This
interface can allocate the serialized string before checking
its byte length. The [raw jobs](../../bench/results/wd-owned1/report.json)
retain the restarts, including approximately 296 and 287 seconds
spent starting workers. A process kill, a logical memory refusal
and an oversized result mean different things.

## Sensitivity to query selection

Use per-query B/I clock ratios, then a geometric mean. The first
column includes all independently matched pairs for that interface.
The second holds the 1,209 query IDs fixed. The last two split
the first by an earlier, separately observed set of ten CRJ-active
queries. Only nine of the ten completed on both arms.

| Interface | Matched | Same six runs | Nine active | Remaining matched | Slower on I |
|---|---:|---:|---:|---:|---:|
| Rust IDs | 1.278 | 1.278 | 3.953 | 1.267 | 380 / 1,209 |
| HTTP | 1.013 | 1.014 | 3.661 | 1.003 | 483 / 1,211 |
| Rust owned | 1.119 | 1.119 | 4.413 | 1.107 | 429 / 1,210 |

On the nine active queries all three clocks improved for every
matched query. Dropping any one gives ranges 3.383–4.623, 3.086–4.280
and 3.476–5.310 in table order. These ranges measure sensitivity
to the query mix. The sweeps supply no independent repetitions
from which to estimate timing variability.

The earlier active set saved 95.85 seconds of HTTP exchange
time across its ten assignments including the failure. The rest
**lost 33.60 seconds**. The two owned runs recorded 75.50 and
58.88 GB of cgroup reads. Outside the ten, the B/I ratio shrinks
from 1.107 to 1.017 across the 305 completed pairs with zero
recorded read bytes and major faults on both executions. Among
the 112 pairs showing I/O only on B it reaches 1.660. Among the
13 showing I/O only on I it falls to 0.695. These are post-execution
groups, vulnerable to order and selection effects. Cache state
was uncontrolled. The broad timing differences cannot be
attributed to CRJ alone.

## Replay

```sh
python3 -B -m unittest docs.vldb.test_three_results
python3 -B -m docs.vldb.three_results | cmp - bench/results/wd-owned1/summary.json
```

The [summary](../../bench/results/wd-owned1/summary.json)
records every interface discrepancy, status change and reference
partition. Each owned arm initially lacked references for 137
complete results. The [independent HDT supplement](rescore.md)
checks all 137 on each arm. Count-only outcomes remain outside
that denominator. Even an independently verified row count
cannot confirm a returned multiset. To reproduce the measurements
use the [worker contract](../../bench/vldb/wdbench/result-interfaces.md)
and the [earlier cohort](../../bench/results/crj-interfaces-1/).
