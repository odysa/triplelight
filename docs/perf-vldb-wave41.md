# Wave 41 · Exact verification when SPO outgrows its cache

At a 128 MiB decoded cache target, checking predicate runs directly
reduced scratch verification time by 46–51% on three synthetic stores.
The six-order predicate grid improved by 30%. The fallback grid changed
by only 3%. These are comparisons with the earlier external verifier.
The feature is opt-in. The same-binary measurements below show where
external verification can also lose to ordinary probes.

## Which comparisons establish equality

```mermaid
flowchart TD
  subgraph Before
    A[Check the dictionary and every block] --> B[Probe SPO for each row of every other order]
    B --> C[Resolve SPO IDs and verify graphs]
  end
  subgraph After
    D[Check dictionary and blocks in batches] --> E{Scratch requested}
    E -->|No| F[Same exact SPO membership checks]
    E -->|Yes| G{Bounded predicate directory fits}
    G -->|No| H[Partition each other order by SPO ranges and compare sorted keys]
    G -->|Yes| I[Partition OSP by SPO ranges and compare sorted keys]
    I --> J[Compare per-predicate rows against PSO and POS]
    J --> K[Resolve SPO IDs and verify graphs]
    H --> K
    F --> K
  end
```

S, P and O are subject, predicate and object. Each index has its own
checksums, block boundaries, strict ordering and row count checked. The
dictionary verifier validates raw canonical IRIs with the borrowed grammar.
Escaped terms and RDF 1.2 triples keep the full parser. Grouping adjacent
reads retains the checksum and ordering checks of each block. The reader
checks each dictionary block's last text against the directory and the first
text against its preceding same-kind boundary.

With `--scratch`, invert the other order's columns and route each triple
by the last keys of disjoint SPO ranges. Each range must fill exactly.
Sort it and compare every row with the corresponding SPO slice. A scratch
checksum detects file damage. Equality depends on comparing the full keys.

One such comparison suffices when PSO has at most 9,557 predicates and
at most one predicate per block on average. For any fixed P, filtering
SPO or SOP leaves the same ordered (S, O) pairs as that predicate's PSO
run. Filtering OSP or OPS similarly leaves POS's (O, S) pairs. A cursor per
predicate checks every pair against its run, including the predicate ID,
and must end exactly at its boundary. The SPO–OSP comparison connects both
families. This covers all four required orders and both optional orders.
Larger predicate counts use the full external comparison for every non-SPO
order. Neither route changes the persisted format.

## Space and limits

* Supply an existing writable directory outside the snapshot. The verifier
  creates one private file and unlinks it immediately, reusing the space
  across orders. Logical size reaches 12 bytes per default-graph triple
  for 29-bit ordinals with base tags, or 24 bytes for wide IDs. Named
  graphs retain their ordinary quad and catalog checks. Allow filesystem
  overhead. Scratch failures propagate to the caller.
* One partition spans at most 16,384 blocks of 256 triples. Sorting uses
  48 MiB compact or 96 MiB wide at that limit. Write buffers share a
  64 MiB target, at most 256 KiB per partition, and are released before
  sorting. Metadata grows with partition count. The cursor limit budgets
  56 MiB for decoded blocks at 24 bytes per row. The integrated version
  stores only the two varying IDs, reusing the completed sort buffer.
* `--cache-mb` controls decoded cache targets. Process RSS also includes
  directories, threads, transient buffers and allocator overhead. The OS
  may cache the input and scratch files. The usual cache target is a
  quarter of physical memory. Plain `verify` remains available without
  scratch and may be faster when SPO fits. These timings characterize a
  constrained cache, with no claim about default-cache performance.

## Same-binary comparisons

The [first external verifier](../bench/results/vldb-wave41/scratch.json),
`7de717ef`, used external sorting for every non-SPO order. Each cell shows
ordinary → scratch. The wall ratio divides ordinary by scratch time.

| Input | Wall s | CPU s | Peak RSS MiB | Wall ratio | Scratch MiB |
|---|---:|---:|---:|---:|---:|
| BSBM-like | 21.565 → 7.006 | 84.851 → 8.246 | 132.1 → 85.4 | 3.08× | 105.37 |
| LUBM-like | 6.609 → 7.924 | 24.018 → 10.493 | 135.2 → 79.9 | 0.83× | 111.24 |
| WatDiv-like | 5.121 → 3.246 | 19.817 → 4.235 | 128.9 → 92.0 | 1.58× | 49.12 |
| WatDiv SF100 | 47.906 → 9.015 | 189.294 → 11.663 | 131.1 → 90.7 | 5.31× | 124.54 |
| LUBM100 | 21.629 → 10.866 | 84.464 → 13.524 | 132.1 → 91.6 | 1.99× | 153.46 |

The early algorithm used less CPU and peak RSS on every input but took
20% longer on the LUBM-like store. Sorting and synchronizing temporary
files can extend elapsed time despite the CPU savings. The WatDiv SF100
result measures this early revision. The later predicate comparison below
uses a separate control set.

The first three workloads are the [Wave 11 deterministic stress
cases](perf-vldb-wave11.md). The two generator datasets match the
[WatDiv SF100](../bench/results/vldb-wave22/receipt-watdiv-sf100.json)
and [LUBM100](../bench/results/vldb-wave22/receipt-lubm100.json) manifest
identities. The latter appears as `store` in the receipts. All five retain
four orders. Scratch MiB is the maximum sampled allocated space across
scratch processes for that input.

## Isolating changes

The [canonical IRI](../bench/results/vldb-wave41/canonical.json),
[batched index read](../bench/results/vldb-wave41/vbat.json) and
[predicate run](../bench/results/vldb-wave41/vruns.json) comparisons
measure successive development revisions. The last pair also changes the
untimed harness. Cells show baseline wall time
divided by candidate wall time in ordinary / scratch modes. Below 1 means
the candidate took longer.

| Input | IRI validation | Index reads | Predicate runs |
|---|---:|---:|---:|
| BSBM-like | 0.987× / 1.021× | 1.019× / 1.029× | 0.991× / 2.033× |
| LUBM-like | 1.004× / 1.020× | 0.998× / 1.029× | 1.011× / 1.865× |
| WatDiv-like | 0.932× / 1.014× | 0.990× / 1.030× | 1.012× / 1.948× |
| Predicate grid | 1.092× / 1.002× | 0.970× / 1.031× | 0.964× / 1.423× |
| Fallback grid | 1.009× / 1.025× | 0.924× / 1.054× | 0.999× / 1.029× |

The six-order `sets` grid has 8,604 predicates with 512 rows each,
4,405,248 rows in all. The four-order `spill` grid has 9,558 predicates
with 256 rows each, 2,446,848 in all. Its predicate count exceeds the
cursor cap by one. The two grids isolate admission and fallback behavior
within each comparison. The grids differ in size and retained orders.

For `16e5c7b6` → `ef84fdb3`, the exact per-predicate check produced the
largest measured time reduction in this screen. The following table
reports scratch mode only.

| Input | Wall s | CPU s | Peak RSS MiB | Wall ratio | Scratch MiB |
|---|---:|---:|---:|---:|---:|
| BSBM-like | 6.638 → 3.265 | 7.249 → 4.062 | 90.8 → 89.0 | 2.03× | 105.37 |
| LUBM-like | 7.569 → 4.057 | 9.635 → 6.360 | 91.3 → 92.5 | 1.87× | 111.24 |
| WatDiv-like | 3.123 → 1.603 | 3.920 → 2.379 | 98.2 → 98.9 | 1.95× | 49.12 |
| Predicate grid | 4.841 → 3.401 | 5.191 → 3.697 | 80.8 → 107.7 | 1.42× | 50.41 |
| Fallback grid | 1.604 → 1.559 | 1.720 → 1.707 | 72.9 → 62.8 | 1.03× | 28.00 |

Elapsed time fell on the four admitted inputs. On the predicate grid,
peak RSS rose from 80.8 to 107.7 MiB. The fallback grid
runs the same external algorithm on both revisions. The smaller changes
in the first two comparisons vary by input and mode. Ordinary WatDiv-like
verification took 7% longer in the IRI pair and ordinary fallback-grid
verification took 8% longer in the index-read pair. In that pair the
fallback grid's scratch RSS rose from 54.9 to 86.9 MiB. The same binary
measured 72.9 MiB as baseline in the next pair, so the exact magnitude
of that memory increase is uncertain.

## Measured revisions and integration

The successive binaries are `7de717ef`, `6c6d3874`, `16e5c7b6` and
`ef84fdb3`. The integrated code in `cc6b0e00` also includes batched
dictionary reads from `7b694be4` and cursor buffer reuse from `988a24d1`.
It keeps the newer ordinary dictionary decoder and split index modules
of `920ed25e`, uses typed cursor blocks for Rust 1.100 and leaves the
builder untouched.

The [integration check](../bench/results/vldb-wave41/final.json) compares
`ef84fdb3` → `cc6b0e00` on the same five inputs. This measures the combined
effect of the integration and both additional changes.

| Input | Ordinary wall s | Scratch wall s | Scratch CPU s | Scratch peak RSS MiB |
|---|---:|---:|---:|---:|
| BSBM-like | 21.553 → 21.768 | 3.315 → 3.295 | 4.123 → 4.065 | 93.1 → 90.4 |
| LUBM-like | 6.236 → 6.093 | 4.060 → 3.790 | 6.354 → 5.239 | 90.8 → 90.8 |
| WatDiv-like | 5.117 → 4.841 | 1.615 → 1.576 | 2.384 → 2.172 | 101.0 → 100.3 |
| Predicate grid | 12.390 → 10.943 | 3.323 → 3.360 | 3.603 → 3.646 | 98.6 → 86.6 |
| Fallback grid | 3.582 → 3.521 | 1.593 → 1.561 | 1.707 → 1.714 | 62.8 → 64.6 |

On the six-order predicate grid the integrated build used 12.0 MiB less
peak RSS with scratch. Elapsed time rose 1.1%. LUBM-like scratch verification
used 18% less CPU. Looking only at the integrated binary in this interleaved
comparison, the LUBM-like case now took 3.790 s with scratch versus 6.093 s
without.

## Protocol and scope

Linux x86-64, four logical CPUs and four Rayon threads. Every child uses
`--cache-mb=128`. The harness hashes each immutable input before timing,
which warms the filesystem cache, then checks every file's size and hash
again after the runs. Each observation launches a fresh CLI process.
Wall time covers launch through exit. CPU is user plus system time, and
RSS is the child high-water mark from `wait4`. Linux samples of the
unlinked file through `/proc` every 50 ms can miss a peak. Missing or
restricted samples stay explicit in the JSON.

One binary runs ordinary, scratch, scratch, ordinary. Two binaries run
ordinary A B, scratch A B B A, ordinary B A. Each comparison uses the
median of two measurements per side, their arithmetic mean. This is a
single ABBA block per input, without confidence intervals. Small differences
are inconclusive. All 180 child processes across five reports share one boot digest.
Every child had zero exit status,
the exact expected file-size receipt, empty stderr and an empty scratch
directory on return. Raw reports retain SHA-256 identities and every sample.
The only sanitization replaces the boot UUID with its SHA-256 digest.

## Reproduce

Run from the checkout root on Linux. Use an otherwise idle host and a
fresh work directory. The script requires Python 3.10 or later. The
following reproduces the two control inputs and compares both modes of
the binary built from this checkout.

```sh
set -eu
export RAYON_NUM_THREADS=${RAYON_NUM_THREADS:-4}
export CARGO_TARGET_DIR=${CARGO_TARGET_DIR:-target}
cargo +1.100.0 build --locked --release --features server --bin triplelight --example embedded_bench
bin="$CARGO_TARGET_DIR/release/triplelight"
work=$(mktemp -d)
mkdir "$work/scratch"
build_grid() {
    python3 -B bench/vldb/build_ordered.py "$work/$1.nt" --pattern predicates --predicates "$2" --rows "$3"
    "$bin" build-disk "$work/$1.nt" "$work/$1" --build-external --build-memory-mb=128 --orders="$4" --parallel-load=2
}
build_grid sets 8604 4405248 6
build_grid spill 9558 2446848 4
python3 -B bench/vldb/verify.py "$bin" "$work/grid.json" --scratch "$work/scratch" \
    --cache-mb 128 --sample-space-ms 50 --input "$work/sets" --input "$work/spill"
```

The [grid generator](../bench/vldb/build_ordered.py) produces SHA-256
`e7b72446023fe0010e7af1106e7d62876d2f07520d1f3cfc9c9f716c108b2443`
for `sets.nt` and
`6a4111f65a35a03d5645e84a77f1fe80b8398240519308584ae3fa6bc80bb444`
for `spill.nt`. Both locally rebuilt grids matched every file hash of the
original Linux snapshots built with `7de717ef`. Check file identities in
the reports before comparing across builds.

For the other five inputs use the [synthetic generator](../bench/vldb/README.md)
and [generator suite instructions](../bench/vldb/engines/README.md).
Prepare each four-order base once from its N-Triples file with
`build-disk INPUT BASE --build-external --orders=4`. Point `--input` at
each bare snapshot directory. Reuse the same files for every binary.
To compare two builds, set `other` to the path of a second binary that
supports both modes. Use a new output path on each invocation.

```sh
python3 -B bench/vldb/verify.py "$bin" "$work/pair.json" --candidate "$other" \
    --scratch "$work/scratch" --cache-mb 128 --sample-space-ms 50 \
    --input "$work/sets" --input "$work/spill"
```
