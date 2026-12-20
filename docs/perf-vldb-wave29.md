# Wave 29 — Intersect triangle candidates in the disk cursor

On UBA100 the 264-row LUBM q2 took 8.436 → 3.983 ms over HTTP,
7.333 → 3.514 ms through the owned Rust API and 6.525 → 2.817 ms
through the ID API. The 4,462-row q9 took 21.452 → 17.575 ms over
HTTP. A synthetic q9 with 1.2 million output rows took 456.732 →
458.139 ms over HTTP even as its ID time fell from 34.507 to 31.058 ms.
When a response is very large the join can be a small share of latency.

## Structure and invariants

```mermaid
flowchart LR
  subgraph Before
    A[Triangle join] --> B[Probe count]
    B --> C[Collect both short sorted lists]
    C --> D[Merge lists in executor]
  end
  subgraph After
    E[Triangle join] --> F[Collect bounded left list in one walk]
    F --> G{Right side reusable?}
    G -->|Yes| H[Reuse short list]
    G -->|No| I[Intersect candidates in disk cursor]
    I --> J[Emit matches in order]
    H --> J
  end
```

Each pair fixes a prefix in two different permutations. Collecting up
to 4,096 left neighbors in one pass avoids a count followed by another
lookup. On the right, the next unmatched left ID lower-bounds the search
in the block directory. Intersect directly in the decoded block and skip
irrelevant gaps. Once a whole block is behind the next candidate, resume
the search from that candidate. A shared short right neighborhood can
still be cheaper to collect once and reuse across consecutive pairs.

The default probe supports bounded collection and declines fused
intersection without emitting. If an update changes a prefix, the overlay
reads its merged view for that prefix. Unchanged prefixes retain base
access. A high degree, missing capability or failed admission leaves the
existing sorted-list or leapfrog strategy available. The same ordered
matches drive row production and counting. Tests cover crossing block
boundaries, nested cursor reads, revisiting prefixes in reverse order,
overflowing the list bound and edits to a single prefix.

## Reproduction and limits

[Raw samples](../bench/results/vldb-wave29/) compare `05de8020` and
`9c4079c3` on the same x86-64 n2-highmem-4 boot with four workers, 6144
MiB cache and statistics enabled. Use the [mode driver](../bench/vldb/README.md#compare-http-and-embedded-rust)
with those baseline and release builds. Run `bench/lubm` with
`--runs 11` on the [UBA100 snapshot](perf-vldb-wave22.md) and
`synthetic:lubm` with `--runs 7` on the [synthetic snapshot](perf-vldb-wave13.md).

Each cell gives the mean of two process medians in milliseconds before →
after, with two warmups per process and ABBA order. HTTP includes reading
the entire JSON body. Owned returns decoded Rust terms. IDs returns local
identifiers. Sums count each file once. In LUBM q1 repeats q10 and q6
repeats q14. The two largest queries dominate the HTTP sum. The aggregate
control rose from 2.343 to 2.777 ms over HTTP while both embedded medians
were slightly lower. Two process starts per binary give little resolution
on small changes. These binaries predate the independent planner changes
in [Wave 28](perf-vldb-wave28.md).

All 17 typed answers, query hashes and snapshot manifests match the
corresponding earlier reports. Reproduce both tables with the following
commands.

```sh
R=bench/results/vldb-wave29
python3 bench/vldb/mode_summary.py bench/lubm "$R/lubm.json" \
    --reference bench/results/vldb-wave22/modes-lubm100.json
python3 bench/vldb/mode_summary.py synthetic:lubm "$R/control.json" \
    --reference bench/results/vldb-wave13/lubm.json
```

### lubm

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| q1 | 4 | 0.417 → 0.433 | 0.016 → 0.015 | 0.020 → 0.019 |
| q10 | 4 | 0.416 → 0.423 | 0.014 → 0.014 | 0.014 → 0.019 |
| q11 | 10 | 0.424 → 0.439 | 0.015 → 0.015 | 0.014 → 0.018 |
| q12 | 125 | 0.738 → 0.797 | 0.201 → 0.191 | 0.161 → 0.186 |
| q13 | 265 | 0.685 → 0.742 | 0.157 → 0.145 | 0.077 → 0.099 |
| q14 | 795,970 | 105.415 → 106.831 | 35.384 → 34.526 | 5.593 → 5.778 |
| q2 | 264 | 8.436 → 3.983 | 7.333 → 3.514 | 6.525 → 2.817 |
| q3 | 6 | 0.442 → 0.447 | 0.018 → 0.018 | 0.025 → 0.020 |
| q4 | 10 | 0.557 → 0.533 | 0.062 → 0.064 | 0.070 → 0.054 |
| q5 | 532 | 0.563 → 0.565 | 0.073 → 0.077 | 0.064 → 0.047 |
| q6 | 795,970 | 105.849 → 105.429 | 35.801 → 35.433 | 5.811 → 5.663 |
| q7 | 59 | 0.558 → 0.569 | 0.055 → 0.071 | 0.058 → 0.043 |
| q8 | 5,916 | 7.385 → 7.468 | 4.879 → 4.562 | 1.105 → 1.153 |
| q9 | 4,462 | 21.452 → 17.575 | 20.192 → 17.044 | 13.292 → 9.847 |
| Sum | | 253.336 → 246.234 | 104.200 → 95.689 | 32.830 → 25.762 |

### control

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| lubm_q9_triangle_wcoj | 1,200,000 | 456.732 → 458.139 | 188.454 → 184.989 | 34.507 → 31.058 |
| lubm_q14_large_scan | 1,200,000 | 137.259 → 136.743 | 53.676 → 52.235 | 9.976 → 9.937 |
| lubm_agg_dept_score | 10 | 2.343 → 2.777 | 2.163 → 2.113 | 2.092 → 2.075 |
| Sum | | 596.334 → 597.659 | 244.293 → 239.336 | 46.575 → 43.069 |
