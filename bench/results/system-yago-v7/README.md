# Two embedded Rust interfaces on the exact positive packet

All **27,956** requests returned strict typed bags. The expanded graph
shows an interface-dependent result. The full query bundle took less
time by pooled median on 80/106 ID queries and more time on 93/106
owned queries. None of the expanded diagnostic requests recorded an
accepted packed intersection. These results leave the cause of the
[earlier HTTP regression](../system-yago-v5/) unresolved.

## Coverage

The [protocol](../../vldb/yago_embedded/README.md) fixes the two
YAGO projections, byte-identical compact snapshots and 106 positive
operations per graph. The question texts and direct targets are the
same as in the HTTP packet. The boot fingerprint and loader binary
match that experiment. All three executables are from
`b936ea84ab187a3485b9511a9ea9c31664bff52d`. This local shared-host
comparison has no cache eviction or concurrency.

The [ledger](ledger.json.gz) preserves 27,520 timed-process requests
on 64 fresh workers and 436 separate diagnostic requests on four
additional workers. Each response has a digest binding it to one of
107 distinct serialized bodies. The typed verifier checks RDF terms,
bag multiplicity, cardinality and worker framing. There were no
timeouts, retries, missing slots or failures. The
[recomputed summary](summary.json) gives startup, server CPU, peak
RSS, opening request, first pass, warm latencies, per-label medians,
factor effects and diagnostic decisions.

The original and adapted YAGO data are from the YAGO team at
Télécom Paris under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
Please cite [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).

## Clocks and policy comparison

Base uses default settings. CFP combines paired CRJ options, auto
factorized COUNT and calibrated packed-reader options. Each cell has
two fresh workers with complementary order. Quantiles are nearest
ranks of 636 exact warm requests per cell. Engine times measure
execution and the row scan before JSON serialization. Pipe QPS
includes serialization and the request/response transfer, excluding
the independent verification step. Both QPS columns describe a
single sequential client. Memory is the maximum peak worker RSS of
the two processes, including startup and guard requests.

| Graph | Mode | Flags | p50 μs | p95 μs | p99 μs | Engine QPS | Pipe QPS | MiB |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Compact | IDs | Base | 24.0 | 103.8 | 705.5 | 22,457 | 6,887 | 19.6 |
| Compact | IDs | CFP | 22.4 | 68.2 | 143.4 | 25,122 | 11,936 | 19.6 |
| Compact | Owned | Base | 27.1 | 130.8 | 1,129.8 | 15,242 | 8,849 | 19.8 |
| Compact | Owned | CFP | 27.5 | 85.0 | 198.9 | 27,012 | 12,077 | 19.8 |
| Expanded | IDs | Base | 27.9 | 110.4 | 192.9 | 24,038 | 11,073 | 16.3 |
| Expanded | IDs | CFP | 24.7 | 84.0 | 135.2 | 31,091 | 13,891 | 16.3 |
| Expanded | Owned | Base | 21.8 | 53.2 | 83.7 | 39,873 | 19,392 | 16.4 |
| Expanded | Owned | CFP | 22.9 | 61.9 | 116.2 | 35,973 | 18,009 | 16.5 |

For each query divide its base median by its CFP median. Each block
uses three warm observations. The pooled row uses all six per label
and policy. Ratios below one mean CFP was slower. Consistent gains
and losses require the same strict direction in both blocks.

| Graph | Mode | Block 1 geometric | Block 2 geometric | Pooled geometric | Pooled ratio of sums | Pooled gains / losses | Consistent gains / losses |
|---|---|---:|---:|---:|---:|---:|---:|
| Compact | IDs | 1.438 | 0.925 | 1.051 | 1.056 | 72 / 34 | 9 / 11 |
| Compact | Owned | 1.497 | 0.765 | 1.005 | 1.034 | 51 / 55 | 9 / 16 |
| Expanded | IDs | 1.064 | 1.359 | 1.121 | 1.126 | 80 / 26 | 62 / 4 |
| Expanded | Owned | 0.941 | 0.933 | 0.939 | 0.944 | 13 / 93 | 1 / 55 |

On compact, the geometric direction reverses in both modes between
blocks. On expanded, the owned loss persists in both blocks. For
`id-030`, which produced the worst single-run HTTP outlier, the
expanded ratios are 0.995 for IDs and 0.996 for owned. This experiment
does not reproduce the extreme HTTP spike.

## Marginal groups and observed decisions

Each entry below is a geometric mean over 106 labels times four settings
of the other groups. Each pair uses the six-sample medians and divides
the disabled-group time by its enabled-group counterpart. The four
settings and the labels are repeated measurements. They are unsuitable
as independent samples for confidence intervals.

| Graph | Mode | C | F | P |
|---|---|---:|---:|---:|
| Compact | IDs | 1.007 | 1.037 | 1.062 |
| Compact | Owned | 0.891 | 1.080 | 1.065 |
| Expanded | IDs | 1.094 | 1.054 | 0.916 |
| Expanded | Owned | 1.006 | 0.921 | 1.026 |

The only accepted packed intersections in the separate ID trace are
compact `id-036` and `id-037`, two variants of one shape. Both expose
558 and 646 input rows over eight blocks. Each graph has 14 planned
cursor choices under CFP. Neither graph produced any CRJ or weighted
COUNT dispatch record. Absence of an entry cannot establish zero
planning cost. The first-pass trace does not guarantee the same
warm choices.

On this packet large apparent effects occur even when the diagnostic
shows no accepted alternative operator. The combination of shared-host
noise, process order and possible planner overhead prevents attribution
to a specific kernel. No deployment recommendation or general engine
ranking follows. These are positive intersections and joins, separate
from the path-heavy part of the HTTP experiment.
