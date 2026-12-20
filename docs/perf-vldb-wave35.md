# Wave 35 · Discover sorted index orders while assigning IDs

A builder preparing several permutations often receives triples in
a useful order. On 4.3 million unique subject and object pairs, the
four-order build median fell from 6.73 to 6.35 seconds. The largest
space savings appeared when the input repeated the same triples many
times in order. On scrambled data, build time changed by less than
2% and peak RSS increased.

## Monotonicity certificate

```mermaid
flowchart LR
  subgraph Before
    A[Remap IDs] --> B[Write scratch triples]
    B --> C[Sort every requested permutation]
    C --> D[Deduplicate neighbors and encode]
  end
  subgraph After
    E[Remap IDs] --> F[Write triples and track remaining orders]
    F --> G{Permutation still monotone}
    G -->|Yes| H[Read permuted records directly]
    G -->|No| I[Fixed width sort]
    H --> J[Deduplicate neighbors and encode]
    I --> J
  end
```

Keep a six-bit mask and the previous triple in remapped ID space.
If all three columns stay equal or increase, every permutation remains
locally ordered. Otherwise compare adjacent triples in each surviving
lexicographic order and clear any violated bit permanently. This
continues across parser shard boundaries. After the last record, a
surviving bit proves the entire stream is sorted in that order.
After the mask reaches zero there is no further tracking work.

The decision is made after writing scratch, so an inversion in the
last record can still send a permutation through the normal sorter.
Both paths check scratch length, deduplicate adjacent rows and use the
same strict index encoder. Tests cover duplicates, mixed permutations,
compact and full widths, missing and extra records and reordered scratch.
The quad builder keeps its existing path.

## Inputs and controls

The [generator](../bench/vldb/build_ordered.py) uses one predicate.

* **Ordered** repeats each diagonal pair 2,048 times, for 4,194,304
  input records and 2,048 unique triples.
* **Late** appends the first triple to that stream. All six order
  certificates fail. The final graph is unchanged.
* **Partial** enumerates a 2,048 by 2,048 grid in subject-major order.
  SPO, SOP and PSO survive. **Random** uses a deterministic affine
  permutation of that grid. The name refers to the scrambled order.
* **Unique** uses increasing, distinct endpoints on both sides. The
  4.3 million triples require 8,600,001 dictionary entries.

The [60 builds and 60 verification runs](../bench/results/vldb-wave35/)
compare `14475d2c` with `204bb5ae` on one GCP n2-highmem-4 boot.
The host had four vCPUs on two cores, 31 GiB RAM, Ubuntu 24.04, a 50 GB
SSD and Rust 1.100.0. Four Rayon threads ran the release binaries.
Each row uses ABBA for builds and a separate ABBA verification of
the final A store. File hashes agree across all builds for a given
graph and order count, including the ordered/late and partial/random
pairs. The 65 MiB advisory setting applies to four orders. Other rows
use the automatic setting. It does not cap the full process.

## Results

Wall and process CPU times are medians in seconds. RSS and allocated
filesystem blocks are maxima in MiB. Space includes the final store
and scratch, with samples every 100 ms that can miss short peaks.
Verification uses the native default cache. It changed little on
the diagonal and slowed slightly on both grids and the unique input.
These are two observations per version, with no change to verification
logic in the measured diff.

| Input | Orders | Build s | CPU s | Peak RSS MiB | Sampled space MiB | Verify s |
|---|---|---:|---:|---:|---:|---:|
| ordered | four | 0.857 → 0.676 | 3.047 → 2.360 | 282.2 → 82.5 | 59.1 → 48.1 | 0.006 → 0.006 |
| ordered | four, 65 MiB | 1.041 → 0.639 | 2.796 → 1.232 | 108.5 → 52.4 | 240.1 → 50.1 | 0.006 → 0.005 |
| ordered | six | 0.999 → 0.699 | 3.326 → 2.406 | 268.5 → 82.5 | 59.1 → 59.1 | 0.006 → 0.005 |
| partial | four | 1.143 → 1.071 | 3.948 → 3.453 | 256.4 → 190.7 | 67.2 → 64.0 | 0.913 → 0.948 |
| partial | four, 65 MiB | 1.392 → 1.224 | 3.824 → 2.688 | 118.7 → 92.7 | 252.6 → 160.0 | 0.911 → 0.968 |
| partial | six | 1.517 → 1.458 | 4.624 → 4.007 | 284.6 → 138.5 | 78.0 → 75.7 | 1.397 → 1.434 |
| random | four | 1.258 → 1.246 | 4.476 → 4.468 | 276.5 → 290.6 | 66.7 → 67.0 | 0.902 → 0.947 |
| random | four, 65 MiB | 1.514 → 1.491 | 4.470 → 4.421 | 106.6 → 114.6 | 251.1 → 251.8 | 0.927 → 0.964 |
| random | six | 1.642 → 1.624 | 5.267 → 5.235 | 280.5 → 282.5 | 76.5 → 78.0 | 1.409 → 1.469 |
| late | four | 0.880 → 0.861 | 3.137 → 3.096 | 282.6 → 292.6 | 59.9 → 49.0 | 0.006 → 0.005 |
| late | four, 65 MiB | 1.041 → 1.017 | 2.807 → 2.740 | 102.6 → 116.6 | 240.1 → 240.1 | 0.005 → 0.005 |
| late | six | 1.040 → 1.024 | 3.451 → 3.384 | 264.5 → 290.6 | 58.9 → 57.1 | 0.005 → 0.006 |
| unique | four | 6.732 → 6.348 | 12.674 → 11.649 | 861.7 → 857.8 | 541.3 → 541.3 | 1.319 → 1.353 |
| unique | four, 65 MiB | 7.695 → 7.141 | 11.191 → 9.481 | 167.7 → 157.5 | 671.4 → 671.4 | 1.313 → 1.335 |
| unique | six | 6.885 → 6.478 | 12.932 → 11.869 | 857.8 → 851.9 | 541.3 → 541.3 | 1.438 → 1.476 |

## Reproduce

Build both commits with
`cargo build --release --locked --features server --bin triplelight --example embedded_bench`.
Save their `triplelight` binaries as A and B. Use a fresh work directory.

```sh
export RAYON_NUM_THREADS=4
for p in ordered partial random late unique; do
  python3 bench/vldb/build_ordered.py "$work/$p.nt" --pattern "$p"
  python3 bench/vldb/storage.py "$A" "$B" "$work/$p.nt" "$work/$p.json" \
    --six-orders --low-memory 65 --sample-space-ms 100
done
```
