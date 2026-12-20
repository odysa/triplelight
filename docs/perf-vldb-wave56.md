# Wave 56 · Shared limits on join expansion

With 4,096 input rows, an independent equality pattern used to examine the same 8,192 candidates once per input row. For three matches the four-thread embedded ID time fell from **203.500 to 0.234 ms** for all 12,288 rows. This is a constructed worst case for repeated probes. Timings of refusals are reported separately below.

[Generator and worker protocol](../bench/vldb/wdbench/join_limits.md) · [Raw observations](../bench/results/vldb-wave56)

## Accounting before output

```mermaid
flowchart TD
  subgraph Before
    A[Input] --> B[Repeat equality probes for every row]
    A --> C[Expand one parallel task at a time against full allowance]
    C --> D[Check totals after allocation]
  end
  subgraph After
    E[Disconnected free variables] --> F[Filter equalities once]
    F --> G[Reserve copies for each survivor]
    H[Connected rows] --> I[Group adjacent probes and batch values]
    I --> J[One input plus all claimed output across tasks]
    J --> K[Append in input and index order]
    G --> K
  end
```

The match count of `?y :p ?y` can be much smaller than the number of triples for `:p`. When no input binds a variable of that pattern, each actual match contributes exactly one answer per input. Charge this multiplicity while scanning, then copy the first group with the bound slots of each later row. This preserves duplicate inputs. A raw prefix count would overcharge the empty and sparse cases.

For connected joins, parallel tasks share a counter initialized to the input length. Each update reserves enough IDs for its output before copying them. Equality filters charge surviving rows only. Exact-boundary tests hold an additional 19 bytes, check equality with the ordinary evaluator at the available limit and require a refusal one byte below it. The guard covers logical input and output. Other allocations, including vector capacity, temporary sort buffers, caches and the final concatenation, can make RSS substantially larger.

## Direct comparison

On one n2-highmem-4 boot (Ubuntu, four vCPUs, two physical cores), compare `f9c040e6` to `8164ff5b`. The only executor changes are in the join step. Each worker receives all 14 queries for two warmups and seven measured iterations in the same order. Run A, B, B, A as separate processes per thread setting. Statistics are off, cache 32 MiB, logical query budget 1 MiB, engine timeout 20 s. Cells give the mean of two worker medians in milliseconds. The ID timer includes parsing and evaluation. Full response checking follows the timer.

### Successful queries

| Case | Rows | One thread | Four threads |
|---|---:|---:|---:|
| equal0 | 0 | 387.090 → 0.217 | 203.118 → 0.198 |
| equal3 | 12,288 | 387.468 → 0.243 | 203.500 → 0.234 |
| dense | 16,384 | 2.021 → 1.123 | 1.417 → 1.034 |
| generic1 | 2,048 | 0.682 → 0.672 | 0.652 → 0.700 |
| merge1 | 8,192 | 0.359 → 0.321 | 0.365 → 0.326 |
| hash1 | 16,384 | 1.457 → 1.548 | 1.480 → 1.361 |
| cursor1 | 2,048 | 0.309 → 0.180 | 0.307 → 0.254 |
| sorted1 | 16,384 | 5.976 → 1.962 | 3.617 → 1.347 |

Both one-thread `hash1` and four-thread `generic1` regressed. The input consists of 235,015 generated triples. Eight expected typed bags were enumerated independently from the generator. Every successful response matched, including duplicates, with the same wire hash for each query across both binaries and thread settings.

### Time to report memory_limit

| Case | One thread | Four threads |
|---|---:|---:|
| equal128 | 201.264 → 0.174 | 103.316 → 0.170 |
| generic128 | 2.172 → 1.001 | 2.201 → 0.900 |
| merge128 | 19.244 → 0.350 | 21.635 → 0.381 |
| hash32 | 5.983 → 2.052 | 4.497 → 2.092 |
| cursor128 | 1.933 → 0.330 | 1.786 → 0.377 |
| sorted32 | 17.282 → 1.713 | 10.994 → 1.351 |

All 432 expected refusals, including warmups, were immediately followed by successful answers on the same worker. The direct comparisons contain 1,008 observations in total. Whole-worker peak RSS ranged from 103.88–104.00 to 65.34–66.42 MiB at one thread, and from 158.90–171.53 to 97.27–109.07 MiB at four. Four-thread worker CPU time, including startup and serialization, fell from 19.28–19.35 to 0.41 seconds. Repeated equality scans dominate this mix. There is no corpus-wide throughput estimate.

### Earlier controls

The two `before-guard` files compare `902c48b1` to `57d33691`. The `eq-guard` pair uses `ac25f839` with the equality optimization already present. In that second comparison four-thread `merge128` time to refusal fell from 18.632 to 0.398 ms, but `dense` rose from 0.910 to 1.129 ms. These four earlier reports lack a boot ID. They are retained as diagnostics and excluded from the direct comparison. The new driver captures the ID.

Follow the linked [reproduction procedure](../bench/vldb/wdbench/join_limits.md), setting `--runs 7` and `RAYON_NUM_THREADS` to 1 and then 4. To validate the archived data, run each candidate separately.

```sh
v=bench/vldb/wdbench
r=bench/results/vldb-wave56
python3 -B "$v/check_join_limits.py" "$r"/main-guard-*.json
python3 -B "$v/check_join_limits.py" "$r"/before-guard-*.json "$r"/eq-guard-*.json
```
