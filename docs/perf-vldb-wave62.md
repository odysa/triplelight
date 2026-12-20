# Waves 61 and 62. Apply endpoint restrictions before expanding a join

A long list of permitted endpoints can answer a membership question for many rows. A short one can also identify the middle terms of a path from the other direction. These two cases have different multiplicity rules. A membership test keeps each qualifying input once. A path must keep every qualifying witness, even if projection hides it.

```mermaid
flowchart TB
  subgraph Before
    A[Bound rows] --> B[Probe separately or expand an edge]
    B --> C[Materialize another relation]
    C --> D[Check endpoint]
  end
  subgraph After
    E[Sorted bound keys] --> F[Scan or seek through the unary list]
    F --> G[Compact input in place]
    H[Bounded endpoint list] --> I[Reverse lookup of middle and endpoint pairs]
    I --> J[Intersect and replay each witness]
    I -->|Insufficient proof or space| K[Ordinary ordered plan]
  end
```

## What changed

- **Wave 61** checks that every key is bound and the input is sorted. The engine scans a unary list up to 20 entries per distinct key and uses seeks across larger gaps. It writes survivors into the existing buffer. A large control needs 768 KiB of input IDs and 384 KiB of output IDs if they coexist.
- **Wave 62** recognizes the last three steps of a greedy join under a query budget. The engine first proves where the endpoint test would occur, then works backward to find viable middle terms. The table has at most 65,536 pairs, 20 per input row and one per 128 free bytes after the input. The most restrictive cap wins. The implementation retains hidden witnesses and falls back if the proof, table or result does not fit. See the [eligibility conditions and fixtures](../bench/vldb/wdbench/join_limits.md).
- The integrated build also charges completed leapfrog bindings at full row width across parallel workers. A failed prefix produces no result charge. These acyclic microbenchmarks do not measure the effect on cycles. Executor tests cover the separate cyclic limit.

## Experimental design

These [20 synthetic reports](../bench/results/vldb-wave62) use the embedded ID worker, on one GCE `n2-highmem-4` boot, Ubuntu 24.04, x86-64, Rust 1.100.0 release builds. Each file records an A B B A sequence of fresh workers with two warm rounds, then seven measured rounds for membership or five for the anchored chains. The cache is 32 MiB. All calls have a 20 second engine deadline. The ID timer ends before export and answer checking. Counts below include the warm rounds. These results concern generated patterns, separate from HTTP, decoded Rust and WDBench comparisons.

The earlier membership and anchor pilots omitted the boot ID. We pinned their original executables by SHA-256 and repeated both comparisons with the ID recorded. Only the reruns and the additional same-boot comparisons are included. The [measurement branch](https://github.com/odysa/triplelight/tree/codex/vldb-evidence-matching-joins) retains the exact revisions.

| Report prefix | A | B | Interpretation |
|---|---|---|---|
| `member62` | `57d33691` | `9573eb9a` | Isolate sorted membership |
| `members` | `8164ff5b` | `f3cc1814` | Repeat on the later Wave 56 base |
| `union61` | `8164ff5b` | `0ca866cf` | Integrated membership check |
| `anchor62` | `a107c5ad` | `60cd620e` | Isolate the anchored tail |
| `union62` | `a107c5ad` | `0ca866cf` | Integrated anchored check |

## Results

Each latency sum is the sum of per-query means of two process medians, in milliseconds. Paired counts include only queries answered by both workers. Wins count smaller B times. The geometric mean uses A divided by B. Restored counts queries refused by A and correctly answered by B, excluded from the ratios.

| Series | Workers | MiB | Paired | A → B ms | Wins | Geometric mean | Restored |
|---|---:|---:|---:|---:|---:|---:|---:|
| member62 | 1 | 8 | 8 | 36.832 → 8.019 | 8 | 4.443 | 0 |
| member62 | 4 | 8 | 8 | 21.493 → 7.881 | 8 | 2.669 | 0 |
| members | 1 | 8 | 8 | 36.809 → 7.945 | 8 | 4.532 | 0 |
| members | 4 | 8 | 8 | 21.187 → 7.904 | 8 | 2.605 | 0 |
| union61 | 1 | 8 | 8 | 36.752 → 7.726 | 8 | 4.623 | 0 |
| union61 | 4 | 8 | 8 | 21.435 → 7.624 | 8 | 2.762 | 0 |
| member62 | 1 | 1 | 6 | 19.310 → 4.881 | 6 | 4.169 | 2 |
| member62 | 4 | 1 | 6 | 11.003 → 4.937 | 6 | 2.330 | 2 |
| members | 1 | 1 | 6 | 19.000 → 4.876 | 6 | 4.113 | 2 |
| members | 4 | 1 | 6 | 10.904 → 4.812 | 6 | 2.359 | 2 |
| union61 | 1 | 1 | 6 | 19.045 → 4.740 | 6 | 4.264 | 2 |
| union61 | 4 | 1 | 6 | 11.533 → 4.632 | 6 | 2.573 | 2 |
| anchor62 | 1 | 64 | 38 | 266.588 → 18.808 | 35 | 7.164 | 0 |
| anchor62 | 4 | 64 | 38 | 191.208 → 19.297 | 36 | 6.025 | 0 |
| union62 | 1 | 64 | 38 | 269.812 → 18.852 | 35 | 7.173 | 0 |
| union62 | 4 | 64 | 38 | 190.923 → 19.385 | 34 | 5.997 | 0 |
| anchor62 | 1 | 1 | 13 | 6.527 → 3.752 | 10 | 1.942 | 25 |
| anchor62 | 4 | 1 | 13 | 6.483 → 3.774 | 10 | 1.938 | 25 |
| union62 | 1 | 1 | 13 | 6.494 → 3.672 | 10 | 1.984 | 25 |
| union62 | 4 | 1 | 13 | 6.429 → 3.678 | 10 | 1.973 | 25 |

At 1 MiB the integrated worker answers all 46 cases, up from 19. Across the grid, 10,352 calls returned the expected typed bag and 1,616 returned the expected memory refusal. All 80 processes ended with a correct answer, without restarts. The membership workload has 86,016 rows per complete round. The anchored workload has 105,056, including a three-witness case that would detect a mistaken set reduction.

The large anchored gains come from avoiding nonmatching fanout. At four workers and 64 MiB, the integrated `f32-g64-h64-m1` case fell from 29.419 to 1.546 ms. With three hidden witnesses `f8-g16-h32-m3` fell from 2.662 to 0.771 ms. Four of 38 controls were slower. The wide fallback rose from 0.525 to 0.666 ms. Two fresh starts per arm give limited precision on submillisecond queries.

The query budget tracks logical working memory. At four workers the maximum observed worker peak for integrated anchored chains at 64 MiB fell from 281.2 to 75.2 MiB. At 1 MiB the same peak rose from 84.0 to 89.1 MiB, and membership rose from 89.8 to 103.9 MiB. The candidate completes more work in these low-budget comparisons. Worker peaks include the cache, allocator and export and cannot be assigned to one individual query.

## Recheck

```sh
w=bench/vldb/wdbench
python3 -B "$w/check_matches.py" bench/results/vldb-wave62
python3 -B -m unittest discover -s "$w" -p test_match_receipts.py
```

The checker regenerates both inputs and their bag oracles, checks all samples including order, budgets, worker identity and successful wire fingerprints, then recomputes the table. To time a new build, follow the [worker recipe](../bench/vldb/wdbench/join_limits.md) for each revision pair, set `RAYON_NUM_THREADS` to 1 and 4, and use seven runs for membership and five for anchor. Keep one builder across the grid and record the boot ID on Linux.
