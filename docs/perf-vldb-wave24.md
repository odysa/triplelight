# Wave 24 · External builds at small advisory budgets

At `--build-memory-mb=1`, the sum of the three synthetic build medians
fell from 97.63 to 57.52 seconds. Peak RSS dropped from 245–252 MiB to
37–41 MiB on these inputs. The setting guides the sorter. It cannot
cap total process memory, especially when a single term can occupy 16 MiB.

## What changes

```mermaid
flowchart TD
  subgraph Before
    A[Small single-shard target] --> B[Large runs without automatic hints]
    B --> C[Encode up to 32 dictionary blocks]
    C --> D[Materialize directory bytes]
  end
  subgraph After
    E[Split target between run and checked hints] --> F[Spill large records separately]
    F --> G[Bound pending blocks by count and estimated bytes]
    G --> H[Stream directory with incremental checksum]
    I[Copy ordinary literal spans] --> G
  end
```

A single parser uses its sort runs directly in the final merge. In
automatic mode up to one ninth of its budget goes to ID hints. A hint
is usable only after the complete bytes match the live term in that
run. Large individual records can exceed the run target and spill on
their own. A spill invalidates old offsets. The maximum RDF term size
and the space needed for merge heads still apply.

Keep the serialized block boundaries fixed. Limit the active and
queued blocks by their estimated canonical length plus record overhead
to 16 MiB plus 8 KiB and drain at most 32 queued blocks together. The
writer hashes the directory incrementally and the reader validates
it without buffering the complete encoded directory. Index metadata,
decoder state, merge buffers, allocator overhead and codec scratch
remain separate. Literal formatting and parsing copy ordinary spans
in slices, retaining the scalar escape semantics.

## Matched build and verification runs

Compare `ada2ebf6` and `b8874c3a` on one GCP `n2-highmem-4`
boot with four vCPUs on two physical cores, 31 GiB RAM, 50 GB SSD,
Ubuntu 24.04, Rust 1.100.0 release and four Rayon threads. These
revisions include intervening changes, so the table measures the
combined change. Every cell shows A → B. Times are medians of two
processes per build in ABBA order. RSS and allocated space use the
larger of the two peaks. The latter samples the build directory every
50 ms, including output files, and can miss transient peaks.

All runs build four permutations. Compare file names, sizes and SHA-256
values after every build. A separate ABBA verification uses the last A
snapshot, with the file signatures checked again afterwards. Across the
two experiments below, 88 builds and 88 verifications passed. All
candidates produced byte-identical files for each given input.

| Synthetic input | Target | Build s | CPU s | RSS MiB | Allocated MiB | Verify s |
|---|---|---:|---:|---:|---:|---:|
| bsbm | auto | 8.35 → 8.25 | 25.63 → 25.43 | 484.5 → 479.1 | 330.4 → 330.4 | 1.67 → 1.72 |
| lubm | auto | 11.18 → 10.46 | 31.93 → 31.11 | 506.5 → 507.3 | 506.5 → 506.5 | 1.91 → 1.74 |
| watdiv | auto | 4.21 → 4.01 | 12.62 → 12.26 | 284.2 → 277.8 | 211.2 → 211.2 | 0.79 → 0.77 |
| bsbm | 1 MiB | 37.30 → 21.01 | 37.79 → 20.70 | 249.9 → 41.1 | 2,016.2 → 621.7 | 1.65 → 1.71 |
| lubm | 1 MiB | 43.67 → 26.36 | 44.66 → 26.02 | 251.6 → 36.8 | 2,441.5 → 904.8 | 1.92 → 1.75 |
| watdiv | 1 MiB | 16.66 → 10.15 | 17.13 → 10.09 | 245.5 → 39.9 | 882.6 → 327.7 | 0.80 → 0.79 |
| wide | auto | 3.58 → 2.06 | 4.59 → 2.24 | 496.4 → 535.5 | 208.1 → 208.1 | 0.91 → 0.59 |
| wide | 1 MiB | 4.53 → 2.57 | 4.99 → 2.07 | 473.6 → 219.2 | 208.0 → 208.0 | 0.92 → 0.59 |
| wide | auto | 3.62 → 2.06 | 4.66 → 2.23 | 500.2 → 533.7 | 208.1 → 208.1 | 0.92 → 0.59 |
| wide | 4 MiB | 4.53 → 2.55 | 4.98 → 2.04 | 470.0 → 201.3 | 208.0 → 208.0 | 0.92 → 0.59 |

The two automatic wide rows are independent repeats paired with the
1 and 4 MiB targets respectively. Eight input rows contain five
distinct literals at the 16 MiB limit including quotes. Automatic peak
RSS rose by 39.1 and 33.5 MiB despite lower wall time. BSBM verification
was also slightly slower. See [ordinary inputs](../bench/results/vldb-wave24/literal-main.json),
[wide at 1 MiB](../bench/results/vldb-wave24/literal-wide-1.json)
and [wide at 4 MiB](../bench/results/vldb-wave24/literal-wide-4.json).

## Earlier experiment and limitations

The first pass `ada2ebf6` → `7f30ba80` changed the budget and
directory handling before the literal copy changes. It accounted for
most of the low-budget improvement but made wide builds slower.

| Input and target | Build s | Maximum RSS MiB |
|---|---:|---:|
| [Three ordinary inputs, automatic](../bench/results/vldb-wave24/main.json) | 23.51 → 23.77 | 502.5 → 510.5 |
| [Three ordinary inputs, 1 MiB](../bench/results/vldb-wave24/main.json) | 96.87 → 58.25 | 251.6 → 39.5 |
| [Distinct terms, 1 MiB](../bench/results/vldb-wave24/distinct.json) | 14.25 → 12.66 | 269.2 → 32.8 |
| [Wide, automatic](../bench/results/vldb-wave24/wide-1.json) | 3.60 → 4.10 | 500.4 → 500.3 |
| [Wide, 1 MiB](../bench/results/vldb-wave24/wide-1.json) | 4.58 → 4.81 | 483.4 → 229.1 |
| [Wide, 4 MiB](../bench/results/vldb-wave24/wide-4.json) | 4.57 → 4.51 | 516.1 → 232.5 |

The distinct-term case was only in the first pass. Every budget is
advisory. These development workloads do not establish a bound for
arbitrary literals or for the resident set of a production importer.

## Reproduce

Use two release binaries built with the server feature and a fresh
output directory. The [driver](../bench/vldb/storage.py) records
binary hashes, boot, inputs, build flags and samples. Set `B` to
the first-pass binary for the last command.

```sh
export RAYON_NUM_THREADS=4
unset TRIPLELIGHT_DEDUP_TERMS TRIPLELIGHT_DEDUP_MAP_MB
python3 bench/vldb/workload.py input
python3 bench/vldb/build_wide.py wide.nt
python3 bench/vldb/storage.py "$A" "$B" input main.json --low-memory 1 --sample-space-ms 50
for size in 1 4
do
    python3 bench/vldb/storage.py "$A" "$B" wide.nt "wide-$size.json" --low-memory "$size" --sample-space-ms 50
done
python3 bench/vldb/build_pressure.py pressure
python3 bench/vldb/storage.py "$A" "$B" pressure/high-cardinality.nt distinct.json --low-memory 1 --sample-space-ms 50
```
