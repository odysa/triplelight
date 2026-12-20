# Cost of a second meeting label and bounded cursor residency

A second label can certify an entire product even when the first one is
a decoy. Finding the next unresolved pair and keeping cursors alive both
cost memory and CPU. The two decisions are independent in this experiment.
The existing executor remains the default.

## Execution

```mermaid
flowchart LR
  subgraph Before
    P[Weighted product] --> G[One exterior label per root]
    G --> L[Pending columns and one group per label]
    L --> R[Keep opened cursors until completion]
  end
  subgraph After
    Q[Weighted product] --> M{Cap live roots}
    M -->|Off| W[Whole product with optional matching]
    M -->|K at least two| S[One row and up to K minus one columns]
    W --> D[Find a disjoint column]
    S --> D
    D -->|Found| V[Resume paired searches]
    V --> E[Pay or retire certified cells]
    E --> D
    D -->|None| A[Add row weight times outstanding mass]
    A --> B[Release state at row or strip boundary]
  end
```

Set `TL_CRJ=paired` and choose `TL_CRJ_FACTOR` in a fresh worker.

| Factor | Exterior labels per cursor | Initial pivots |
|---|---:|---|
| `retire` | 0 | None |
| `hub` | 1 | None |
| `matching` | 1 | Disjoint row and column pairs |
| `two` | 2 | None |
| `two_matched` | 2 | Disjoint row and column pairs |

The eligible aggregate is global `COUNT(*)` over independent factors
and a positive single-link closure. The [producer restrictions](crj-products.md)
continue to apply. The first two distinct discoveries outside the **full**
endpoint union are retained, including across strips. A common label
supplies a directed nonempty walk. A missing common label leaves the
answer open until a direct hit, exhaustion or further progress.

The operator groups columns by label set. It removes each probed column
from the unpaid mass before advancing either search. Once every remaining
column intersects the row's labels, the operator adds their total weight
times the row weight once. Two witnesses of one pair therefore contribute
only once. A surviving probed column re-enters under its updated label set
for the next row. Reverse exhaustion settles the eligible remaining rows
of a column first. Forward exhaustion then excludes all settled columns.

The disjointness test needs only three singleton groups, three heavy
labels, three neighbors of one unblocked heavy label and five light edges.
It stores actual representatives in dense lists with removal handles.
This is a specialization of dynamic hitting set. The
[proof and prior work](crj-bounded-meet.md) give the threshold argument,
including when a group becomes empty or crosses the degree threshold.

## Memory and replay

`TL_CRJ_STRIP=K` uses the smaller factor as columns and processes one
strip of at most $K-1$ columns at a time. `TL_CRJ_STRIP_RETIRE=1` also
retires an exhausted row across future strips. These controls work with
`retire`, `hub` and `two`. A malformed or incompatible cap declines the
optimization. It never silently uncaps the same speculative count.

The cap bounds simultaneous root searches. A single BFS can still reach
the whole graph. Charge input staging, both factor dictionaries, work
lists, search states and the disjointness index to the query budget. A
failed speculative count releases its reservations before falling back.
The caller can still hit a resource limit.

For $q$ strips the [work proof](crj-strips.md) gives
$W \leq 2(U_c+qU_r)$ in the fixed prefix model. Replayed rows pay again.
The uncapped two-competitive guarantee uses each policy's own certificate
family. The bounds do not compare elapsed time or physical I/O. The
[small exact replays](../bench/vldb/crj/strips/README.md) test this model
separately from the throughput experiment below.

## Experimental design

The [GCP records](../bench/results/crj-products-v2) compare the
[control](https://github.com/odysa/triplelight/tree/7c91e25757e8f89a0556a2ca845bca7df7a8f8b2)
and [two-label candidate](https://github.com/odysa/triplelight/tree/e9b42206ef7c16a01b77e86e26ac5325346b43f5)
on one boot of an N2 high-memory VM with four vCPUs. Both use the
same immutable store per fixture, four Rayon threads, a 6,144 MiB cache
and no predicate statistics. Each mirrored block starts a new process
for each arm, then repeats in reverse order. The OS cache is uncontrolled.
Diagnostics run separately. The timed candidate predates integration of
the strip cap. Do not infer strip performance from these timings.

The [driver](https://github.com/odysa/triplelight/tree/e9c0787e5fa9a6cd76326ed25e049c56e9b3a541/bench/vldb/crj)
uses the original query text in both modes. IDs time embedded Rust
execution. HTTP includes the response path. Serial queries per second
use total request wall time. For each group, latency and throughput use
only queries that complete on every attempt in every arm, including
warm-ups in the eligibility test. Quantiles exclude warm-ups and are
computed across the remaining individual samples. The peak is the largest
observed process high-water mark across the group, including failures
when still readable. A failed worker may exit before sampling. The raw
records retain all attempts and statuses.

| Group | Sizes | Query memory | Timeout | Blocks | Warm-ups + samples per start |
|---|---|---:|---:|---:|---:|
| Small | 16, 128, 256 | 256 MiB | 8 s | 2 | 1 + 3 |
| Scale | 512, 2,048, 4,096 | 128 MiB | 6 s | 1 | 0 + 1 |
| Labels | 128, 512, 2,048, 4,096 | 256 MiB | 8 s | 3 | 1 + 5 |

Small and scale each cover common hubs, decoys, split paths, negatives,
diagonals, skew and inverse links. The labels group isolates a common
witness and an early decoy. It uses only the four combinations of label
capacity and initial matching. These are constructed cases selected for
mechanism coverage. A block is the unit of replication, with only one
block for the scale check.

## Outcomes

The archive has **10,516 attempts** including diagnostics and warm-ups.
There were 9,830 successful typed and ordered results, 484 memory refusals
and 202 timeouts. The replay regenerates all fixtures, verifies queries and
counter logs against the checksums and checks every successful count.
No failure is converted into a timing or an answer.

### Second label and matching

Both two-label policies finished all 288 requests per mode in the timed
labels group. With either single-label policy, 216 finished, 36 timed out
and 36 hit the query budget. The shared set has six queries. It excludes
the 2,048 and 4,096 decoys. The table includes peak memory for those failures.

| Mode | Policy | p50 ms | p95 ms | p99 ms | Serial QPS | Peak MiB |
|---|---|---:|---:|---:|---:|---:|
| IDs | hub | 2.913 | 182.549 | 187.824 | 30.7 | 447.5 |
| IDs | matching | 1.605 | 107.254 | 121.976 | 51.9 | 419.6 |
| IDs | two | 0.722 | 5.311 | 5.543 | 550.2 | 47.0 |
| IDs | two_matched | 0.379 | 2.246 | 2.434 | 1,130.8 | 33.0 |
| HTTP | hub | 4.889 | 177.383 | 187.107 | 30.5 | 490.5 |
| HTTP | matching | 2.256 | 109.519 | 119.841 | 49.3 | 463.4 |
| HTTP | two | 1.620 | 6.296 | 6.596 | 378.5 | 122.5 |
| HTTP | two_matched | 1.134 | 3.633 | 4.376 | 627.7 | 130.7 |

Each [block contrast](../bench/results/crj-products-v2/effects.json) is
the geometric mean of the six control / treatment ratios. Each query
contributes one median from its two starts and five timed repetitions per
start in that block. Larger than one favors the treatment. These are
replications on one host, with no confidence claim across hosts.

| Change | Embedded IDs, blocks 1–3 | HTTP, blocks 1–3 |
|---|---|---|
| Second label with ordinary pivots | 3.58, 3.81, 3.73 | 2.75, 2.75, 2.78 |
| Second label with matching | 4.87, 4.86, 4.46 | 2.95, 3.08, 3.10 |
| Matching with one label | 1.53, 1.60, 1.69 | 1.47, 1.48, 1.48 |
| Matching with two labels | 2.08, 2.04, 2.03 | 1.58, 1.65, 1.65 |

**The averages hide a mechanism-specific loss.** With ordinary pivots,
the second label on the common 128 square produced HTTP ratios of only
0.65–0.70. On the 512 decoy the same ratios were 67.43–70.81. Once the
first witness is sufficient, another index can add work. Even with matching
the smallest common HTTP case ranged from 0.78 to 1.10. Conversely,
`two_matched` finished the two excluded decoys in 2.296 and 5.211 ms on
IDs and 4.310 and 6.685 ms over HTTP, using medians of the block medians.
There is no paired latency ratio for those cases.

### Seven families and negative cases

All ten arms completed all 21 queries in the small group. With
`two_matched`, 19 of 21 per-query medians improved over `matching` on IDs
and 20 of 21 on HTTP. The worst ratios of new / old were 1.101 on
`split-256` for IDs and 1.044 on `split-16` for HTTP. Holding the two-label
index fixed, matching lost on four ID queries and seven HTTP queries.
The largest such HTTP regression was 1.122 on `decoy-128`.

| Mode | Policy | p50 ms | p95 ms | p99 ms | Serial QPS | Peak MiB |
|---|---|---:|---:|---:|---:|---:|
| IDs | main | 41.235 | 2,644.072 | 2,760.377 | 2.0 | 31.8 |
| IDs | meeting | 2.513 | 16.974 | 26.643 | 175.8 | 55.5 |
| IDs | matching | 0.195 | 11.427 | 20.003 | 498.3 | 53.1 |
| IDs | two | 0.198 | 4.866 | 13.529 | 961.9 | 29.0 |
| IDs | two_matched | 0.166 | 3.543 | 12.255 | 1,054.2 | 29.0 |
| HTTP | main | 41.380 | 2,619.114 | 2,633.456 | 2.0 | 59.6 |
| HTTP | meeting | 3.640 | 18.442 | 28.581 | 146.4 | 145.8 |
| HTTP | matching | 0.636 | 18.766 | 23.400 | 351.1 | 90.6 |
| HTTP | two | 0.657 | 4.638 | 13.623 | 645.8 | 76.5 |
| HTTP | two_matched | 0.584 | 4.958 | 13.718 | 677.3 | 74.6 |

In the separate ID diagnostic pass, full meeting used 178,416 events and
91,804 edges, with 71.34 ms attributed to scheduling and 9.87 ms to probes.
The two-label matching product used 175,552 events and 88,573 edges, with
16.80 ms and 8.85 ms respectively. Similar logical work can therefore
coexist with a much lower scheduling cost. This comparison changes both
the producer and certificate family. The within-product contrasts above
isolate the label and ordering decisions. Profiling clocks themselves
incur overhead.

At scale the two modes have the same completion counts. Per mode, main
completed 6 of 42 attempts, paired and filter 16 each, retirement 24,
one-label policies 34 each and two-label policies 38 each. Both two-label
policies exhausted the budget twice on each of `split-2048` and `split-4096`.
Only three queries finished on all arms, the 512 negative, diagonal and
skew cases. The shared subset is too narrow to support a general speedup
claim. Retain the explicit controls pending a policy that accounts for
memory and the usefulness of a second label on real data.

## Reproduction

```sh
r=bench/results/crj-products-v2
python3 -B bench/vldb/crj/replay_campaign.py "$r" | cmp "$r/summary.json" -
python3 -B bench/vldb/crj/label_effects.py "$r" | cmp "$r/effects.json" -
TL_CRJ=paired TL_CRJ_FACTOR=two_matched cargo test --locked --test query reachability::
TL_CRJ=paired TL_CRJ_FACTOR=two TL_CRJ_STRIP=2 TL_CRJ_STRIP_RETIRE=1 \
  cargo test --locked --test query reachability::
```

For a new experiment build the exact control and candidate as in the
[product protocol](crj-products.md#reproduction). Use the sizes and budgets
above, the group-specific `arms` and `families` in
[campaign.json](../bench/results/crj-products-v2/campaign.json), and the
pinned driver. Keep the diagnostic and timed passes separate. Each
`manifest.json` records the binary, boot, immutable store and query hashes,
the order and the execution settings. The [complete summaries](../bench/results/crj-products-v2/summary.json)
include every arm, per-query time or outcome histogram, and counters.
