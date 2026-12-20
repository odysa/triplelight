# Wave 21 · Reusing pending sort records in parallel N-Triples builds

Aggregate four-order build time for three synthetic inputs fell from 26.47 s
to 23.58 s (10.9%). With a 128 MiB advisory build budget, it fell from
57.73 s to 26.21 s (54.6%). The benefit depends on repetition, available
memory and the number of external passes. BSBM at the default budget
changed by less than 1%.

## Why earlier assignments suffice

```mermaid
flowchart TB
  subgraph Before
    A[Shard parser] --> B[Separate term map and sort records]
    A --> C[Three 64-bit local IDs per row]
    B --> D[Dictionary merge and full local translation]
    C --> D
  end
  subgraph After
    E[Shard parser] --> F[Two bounded hints into the pending sort run]
    F -->|full text match| G[32-bit reuse distance]
    F -->|miss| H[Append a sort record and write zero]
    H --> I[Dictionary merge]
    I --> J{Translation array fits?}
    J -->|yes| K[Direct lookup]
    J -->|no| L[Sorted assignments and reuse window]
    G --> M[Replay the row stream]
    H --> M
    K --> M
    L --> M
  end
```

A parser already has a copy of the canonical term in its pending sort
run. Each four-byte hint holds a position and an eight-bit hash tag.
The two candidates share the same total space. The parser reuses an ID
only after checking the entire term record, including its kind. Flushing
a run or replacing a hint can introduce an extra assignment. The dictionary
merge unifies all such copies. Automatic hints use at most 8 MiB per
shard and at most one eighth of the worker's sort budget.

In first-occurrence order a zero introduces the next dense local ID.
A positive integer counts back from the next ID. Only terms in one
pending run can hit, bounding the distance even on inputs with billions
of assignments. Three references now take 12 bytes per row. A spilled
translation stream consumes assignments in order and retains only the
longest observed lookback for that shard. It checks the number of rows,
translations and references. On-disk snapshots stay unchanged.

The worker count accounts for the memory needed for merging long terms.
The final sorter owns the scratch tree so it can retry cleanup after
workers exit. The CLI reports loader failures and rejects invalid parser
counts. The advisory budget still permits total RSS above the requested
value, particularly at small budgets.

## Measurements

A is `6df6f7a7`, B is `ada2ebf6`. Both are Rust 1.100.0 release builds
on one GCP `n2-highmem-4` boot, four vCPUs, 50 GB pd-ssd, four Rayon
threads. The inputs come from [workload.py](../bench/vldb/workload.py).
They are synthetic controls. See [Wave 22](perf-vldb-wave22.md) for the
separate generated graphs.

Each row includes four fresh external builds in ABBA order. File names,
lengths and SHA-256 digests matched across the four builds, across budgets
for the same order set and across the two screens. Both binaries verified
the last A snapshot in ABBA order, with a final digest check. Input and
snapshot hashing outside timing warms the filesystem cache. Times are
medians of two processes per revision. RSS and allocated space are the
larger observed peaks. Disk sampling every 50 ms includes the final
snapshot, can miss temporary files and adds metadata traffic. Small
differences need more replications.

| Input | Orders and budget | Build s | User + system s | Peak RSS MiB | Sampled disk MiB | Verify s |
|---|---:|---:|---:|---:|---:|---:|
| bsbm | 4 | 8.36 → 8.29 | 26.22 → 25.31 | 478.9 → 478.6 | 435.0 → 330.4 | 1.66 → 1.60 |
| lubm | 4 | 12.32 → 11.09 | 34.17 → 31.66 | 873.5 → 505.3 | 615.5 → 506.5 | 1.96 → 1.89 |
| watdiv | 4 | 5.79 → 4.20 | 17.25 → 12.56 | 304.6 → 279.7 | 257.9 → 211.2 | 0.81 → 0.80 |
| bsbm | 4, 128 MiB | 21.98 → 9.18 | 45.07 → 22.49 | 270.0 → 188.9 | 2,166.4 → 627.6 | 1.65 → 1.58 |
| lubm | 4, 128 MiB | 25.68 → 12.47 | 52.25 → 28.63 | 295.8 → 197.5 | 3,071.2 → 675.4 | 1.96 → 1.91 |
| watdiv | 4, 128 MiB | 10.07 → 4.56 | 20.68 → 10.95 | 312.0 → 195.6 | 1,088.2 → 285.6 | 0.83 → 0.79 |
| bsbm | 6 | 9.35 → 9.21 | 27.80 → 26.88 | 482.0 → 475.5 | 435.0 → 330.4 | 2.24 → 2.12 |
| lubm | 6 | 13.43 → 12.21 | 36.05 → 33.51 | 849.5 → 502.1 | 615.5 → 506.5 | 2.46 → 2.38 |
| watdiv | 6 | 6.21 → 4.60 | 17.95 → 13.25 | 309.0 → 277.8 | 257.9 → 211.2 | 1.08 → 1.02 |

The verification code is unchanged. The six-order build sum was
28.99 → 26.01 s. An earlier [screen](../bench/results/vldb-wave21/screen.json)
from `098bc56e` to `52203826` measured 26.84 → 23.87 s with four
orders and 57.93 → 26.44 s at 128 MiB. The
[main report](../bench/results/vldb-wave21/storage.json) also includes
all 36 individual verification samples and binary digests.

## Collision and spill controls

The [pressure test](../bench/vldb/build_pressure.md) compares the first
implementation with one hint (`52203826`) to the final two-choice build
(`ada2ebf6`). This comparison includes cleanup and CLI changes. Two
inputs deliberately target the old first slot. Their results quantify
sensitivity to that collision pattern. They cannot estimate its frequency
in ordinary data. Local IDs count assignments before the global merge.

| Input | Build s | User + system s | Peak RSS MiB | Sampled disk MiB | Local IDs |
|---|---:|---:|---:|---:|---:|
| high-cardinality | 8.51 → 8.14 | 12.70 → 11.87 | 175.9 → 163.7 | 671.4 → 671.4 | 8,600,065 → 8,600,070 |
| seeded | 2.27 → 1.55 | 3.56 → 2.35 | 311.9 → 210.4 | 217.6 → 114.6 | 5,400,000 → 2,400,020 |
| auto | 1.15 → 0.42 | 3.45 → 1.50 | 452.4 → 144.7 | 140.8 → 13.8 | 3,600,000 → 48 |

The seeded and automatic tables recovered almost all avoidable duplicates.
The high-cardinality case still exceeded the 65 MiB translation budget
and required a spill. The second choice added five assignments there.
Every snapshot matched, including the manifest, and the verifier passed
all 12 runs. [Raw samples and per-shard counts](../bench/results/vldb-wave21/pressure.json)
include each shard's maximum lookback.

## Reproduction

Build each revision with
`cargo build --release --locked --features server --bin triplelight`.
Set `A`, `B` and `ONE` to the absolute paths of the baseline, final and
one-choice executables. Run the [driver](../bench/vldb/storage.py) on Linux
from this revision with a fresh output directory on the tested volume.

```sh
export RAYON_NUM_THREADS=4
unset TRIPLELIGHT_DEDUP_TERMS TRIPLELIGHT_DEDUP_MAP_MB
python3 bench/vldb/workload.py input
python3 bench/vldb/storage.py "$A" "$B" input storage.json \
    --six-orders --low-memory 128 --sample-space-ms 50
python3 bench/vldb/build_pressure.py pressure
python3 bench/vldb/storage.py "$ONE" "$B" pressure pressure.json \
    --pressure --sample-space-ms 50
python3 -B -m unittest bench.vldb.test_storage
```
