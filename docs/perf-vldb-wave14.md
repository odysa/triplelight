# Wave 14 · Faster external construction and exhaustive verification

The external builder uses fewer scratch bytes and parses each distinct
dictionary term once. Verification can index complete subject runs using
space left over in the SPO block cache. The file format stays the same.
Every file in the four-order and six-order tests matched its counterpart,
including the manifest.

## Data flow

```mermaid
flowchart TB
  subgraph Before
    A["Shard assignments"] --> B["Sort by local ID"]
    B --> C["24-byte triple sort records"]
    D["Each row of each secondary order"] --> E["Probe SPO index by complete key"]
  end
  subgraph After
    F["Shard assignments"] --> G{"Translation table fits?"}
    G -->|yes| H["Scatter to dense local IDs"]
    G -->|no| B
    H --> I["12-byte triple records when ordinals fit"]
    J["One verification pass"] --> K{"SPO and run offsets fit in share?"}
    K -->|yes| L["Pin decoded blocks and find subject interval"]
    L --> M["Exact predicate and object binary search"]
    K -->|no| E
  end
```

Each local ID maps to exactly one canonical term. Missing or duplicate
assignments are errors. A direct table uses the smaller of the mapping
sort's 128 MiB allowance and the build strategy budget. When the dictionary
has at most 2²⁸ terms, four tag bits and 28 ordinal bits preserve equality
and order in big-endian scratch records. Full-width triples and graph-first
quad runs remain available. Canonical term parsing and validation still
happen before publication.

For an SPO range with minimum subject ID `a`, offsets `i` and `i+1` delimit
all rows with subject `a+i`. Equal offsets represent a hole. Strict ordering
and equal permutation lengths, followed by an exact membership check of
every secondary row against SPO, prove set equality. The directory uses
one 32-bit offset per slot and a sentinel, plus a pointer per block. The
ordinary index handles sparse spans, unaddressable sizes, insufficient
space and overlapping passes. One verifier at a time may pin blocks.
An overlapping validation uses a scratch block to reread the file.

Tests cover the full-width path, corrupted and truncated blocks, concurrent
verification and a damaged RDF 1.2 parts table following a successful
verification. The parts table now receives its own share within the cache
target. See [persistence](persistence.md#block-cache).

## Timings and resident memory

A is `71bb4dfb` and B is `4d15cfa5`. Rust 1.100.0 release builds ran on
the [Wave 13](perf-vldb-wave13.md) GCP `n2-highmem-4` boot, four vCPUs,
31 GiB RAM, 50 GB SSD. Build A, B, B, A with fresh output directories.
Verify the final A store in the same ABBA order using separate processes.
Each time is the median of two samples and each peak is the larger
process high-water mark. Hashing outside the timer warms the OS page cache.

| Synthetic input | Orders and optional build budget | Build s | Build peak MiB | Verify s | Verify peak MiB |
|---|---:|---:|---:|---:|---:|
| bsbm | 4 | 10.42 → 8.35 | 549 → 482 | 4.51 → 1.69 | 1,043 → 1,057 |
| bsbm | 4, 128 MiB | 23.82 → 22.04 | 245 → 262 | 4.40 → 1.66 | 1,045 → 1,059 |
| bsbm | 6 | 12.25 → 9.30 | 553 → 478 | 6.55 → 2.24 | 1,555 → 1,569 |
| lubm | 4 | 15.05 → 12.62 | 831 → 845 | 4.02 → 1.96 | 1,104 → 1,111 |
| lubm | 4, 128 MiB | 28.36 → 26.55 | 307 → 294 | 4.03 → 1.96 | 1,103 → 1,111 |
| lubm | 6 | 17.05 → 13.60 | 809 → 849 | 5.58 → 2.46 | 1,641 → 1,649 |
| watdiv | 4 | 6.71 → 5.87 | 441 → 307 | 1.87 → 0.84 | 497 → 501 |
| watdiv | 4, 128 MiB | 10.81 → 10.04 | 284 → 306 | 1.84 → 0.81 | 497 → 501 |
| watdiv | 6 | 7.31 → 6.25 | 538 → 302 | 2.61 → 1.06 | 735 → 739 |

Across the three inputs the sum of four-order build times fell from
32.18 s to 26.84 s. The verification sum fell from 10.39 s to 4.49 s.
With six orders the corresponding sums were 36.61 → 29.16 s for the build
and 14.74 → 5.76 s for verification.

The 128 MiB setting guides build strategy and does not cap RSS. In this
run the smaller budget increased peak build RSS on the BSBM-like and
WatDiv-like inputs relative to A. For LUBM-like data peak build RSS
increased under both default-budget configurations. The standalone verifier uses its native one-quarter
RAM target throughout, so the two four-order rows verify identical files
with identical settings. The run directory consumes some free cache space
and can increase peak RSS. This protocol does not measure cold storage or
the crossover once SPO outgrows the cache.

[All 72 measurements](../bench/results/vldb-wave14/storage.json) include
CPU time and byte counts. An [earlier screen](../bench/results/vldb-wave14/screen.json)
compares `aeb55b45` to `a60eb30b` before the concurrent validation and
RDF 1.2 cache fixes. It produced identical file hashes. Its timings are
kept separate.

## Reproduction

Generate the inputs with [workload.py](../bench/vldb/workload.py).
Build each checkout with `cargo build --release --locked --features server --bin triplelight`.
Then use the [storage driver](../bench/vldb/storage.py) from this revision.

```sh
python3 bench/vldb/storage.py baseline/triplelight candidate/triplelight \
  input storage.json --low-memory 128 --six-orders
```
