# Wave 46 · Exact verification one predicate at a time

At a 128 MiB cache target, transposing one predicate at a time reduced
scratch verification time by 42–46% on three synthetic stores. A single
oversized predicate took 2.1% longer. Sorting only its endpoints
eliminated that spill and cut a second, larger spill by one third.

The diagram and space bounds describe the integrated code. The measured
comparisons below isolate the first two changes, before admitting more
predicate cursors.

## Where the equality check moved

```mermaid
flowchart TD
  subgraph Before
    A[Validate every block and directory] --> B{"At most 9,557 runs and enough blocks"}
    B -->|Yes| C[Partition all OSP triples by SPO range]
    C --> D[Sort and compare to SPO]
    D --> E[Check other orders with per-predicate cursors]
    B -->|No| F[Compare each non-SPO order to SPO by range]
  end
  subgraph After
    G[Validate every block and directory] --> H{Cursor blocks fit and enough index blocks}
    H -->|Yes| I[Check each POS predicate against its PSO interval]
    I --> J{Endpoint pairs fit}
    J -->|Yes| K[Sort pairs in memory]
    J -->|No| L[Spill just that predicate by PSO range]
    K --> M[Compare every pair to PSO]
    L --> M
    M --> N[Compare each remaining order to its predicate runs]
    H -->|No| O[Compare each non-SPO order to SPO by range]
  end
```

S, P and O denote subject, predicate and object. Filtering a single
predicate from SPO or SOP gives ordered (S, O) pairs. Doing the same
for OSP or OPS gives ordered (O, S) pairs. PSO and POS store these two
sequences in contiguous runs. Checking the two groups independently
would miss a disagreement between the groups.

During block validation the verifier records the position immediately
after each PSO run. For each run it checks the predicate of every row in
the corresponding POS interval, sorts the (S, O) pairs and compares each
with PSO, including the expected predicate. Each cursor for a remaining
order must consume exactly its run. The earlier pass proves strict order
and equal row counts, so these checks establish set equality. Checksums
detect file damage. Equality uses the complete IDs. The dictionary, term
references, named graphs, RDF 1.2 parts table and file formats are unchanged.

A single predicate allows a block-by-block comparison. For multiple
predicates, strict ordering proves the IDs are contiguous exactly when
the largest minus the smallest equals the number of runs minus one.
That allows indexing by a checked offset. A hash map handles gaps without
allocating space proportional to the largest ID. No comparison accepts
an out-of-range ID by truncation.

## Working space

The sort buffer holds 4,194,304 triples or 6,291,456 endpoint pairs.
At capacity it uses 48 MiB for 8-byte compact pairs or 96 MiB for
16-byte wide pairs. Compact IDs preserve the base tag and all 29 ordinal
bits. An oversized predicate needs scratch for its own pairs. The file
is truncated and reused between such predicates, so peak logical size is
bounded by the largest run times the pair width.

Each active cursor holds one block of 256 pairs. A 48 MiB limit on those
blocks admits 24,576 compact predicates or 12,288 wide ones. The number
of predicates must also fit the PSO block count to bound repeated decodes
at run boundaries. Otherwise each non-SPO order uses the general external
comparison, up to 12 bytes per default-graph triple or 24 with wide IDs.
The 48 MiB covers active pairs only. Sort capacity, directories, lookup
metadata, decoding buffers and allocator behavior affect process RSS.
A writable scratch parent outside the snapshot is required even when
the file stays empty.

## Changes measured separately

### Sorting one predicate

In every table each cell shows baseline → candidate. The ratio divides
baseline scratch wall time by candidate scratch wall time.

[Triple transposition](../bench/results/vldb-wave46/vbuffer-vtransposed.json)
compares `bb6f6da4` → `5ecb1b45`. At this point the sort still holds all
three IDs. Each cell reports scratch verification except the ordinary wall
column.

| Input | Ordinary wall s | Scratch wall s | CPU s | Peak RSS MiB | Sampled scratch MiB | Ratio |
|---|---:|---:|---:|---:|---:|---:|
| BSBM-like | 22.250 → 22.091 | 3.328 → 1.800 | 4.120 → 2.834 | 90.1 → 72.2 | 105.367 → 0.000 | 1.849× |
| LUBM-like | 6.496 → 6.442 | 4.063 → 2.342 | 6.255 → 4.643 | 92.0 → 97.0 | 111.237 → 0.000 | 1.735× |
| WatDiv-like | 5.411 → 5.233 | 1.640 → 0.925 | 2.376 → 1.690 | 102.2 → 80.4 | 49.114 → 0.000 | 1.772× |
| 8,604 dense | 12.874 → 13.315 | 3.374 → 2.696 | 3.675 → 2.968 | 86.4 → 71.0 | 50.414 → 0.000 | 1.252× |
| 9,558 dense | 3.477 → 3.478 | 1.597 → 1.562 | 1.712 → 1.705 | 64.6 → 64.9 | 28.002 → 28.002 | 1.023× |
| Single 4.19M | 20.076 → 19.312 | 1.876 → 1.915 | 2.707 → 2.777 | 88.4 → 88.6 | 48.000 → 48.000 | 0.980× |

Only the two external comparison modules changed in this step. Scratch
wall time fell by 42–46% and CPU time by 26–31% on the three synthetic
stores. Their observed scratch peaks fell from 49–111 MiB to zero.
Peak RSS rose by 5.0 MiB on the LUBM-like store and fell on the other
two. The six-order grid with 8,604 predicates took 20% less time.

Two controls still wrote all rows. The 9,558-predicate grid exceeded
the admission limit by one. The single run of 4,194,321 triples
exceeded the sort capacity by 17 rows and took 2.1% longer. Both changes
are small beside the variation in the unchanged ordinary verifier,
whose medians moved between −3.8% and +3.4% in this comparison.

### Sorting only endpoints

[Checked pair projection](../bench/results/vldb-wave46/pair.json)
compares `5ecb1b45` → `620e0a9d`. The two single-predicate inputs exceed
the triple and pair capacities respectively by 17 rows.

| Input | Scratch wall s | CPU s | Peak RSS MiB | Sampled scratch MiB | Ratio |
|---|---:|---:|---:|---:|---:|
| 8,604 dense | 2.669 → 2.598 | 2.943 → 2.867 | 71.0 → 71.2 | 0.000 → 0.000 | 1.027× |
| 9,558 dense | 1.597 → 1.565 | 1.701 → 1.718 | 64.8 → 64.7 | 28.002 → 28.002 | 1.020× |
| Single 4.19M | 1.895 → 1.151 | 2.727 → 2.102 | 88.6 → 74.8 | 48.000 → 0.000 | 1.646× |
| Single 6.29M | 1.833 → 1.410 | 2.017 → 1.629 | 78.9 → 78.9 | 72.000 → 48.000 | 1.300× |

Each pair saves one third of the compact record. The smaller single run
now fits in memory, cutting wall time by 39.2% and peak RSS by 13.8 MiB.
The larger one still spills. Its largest observed logical file shrank from
75,497,676 to 50,331,784 bytes, exactly 12 and 8 bytes per row. The
grids moved little. CPU time on the 9,558-predicate fallback rose 1.0%
even though its median wall time fell 2.0%.

## Measured builds and integration

The left column identifies the experimental builds in the receipts.
Use the right column for checkouts from the published branch. In each
row the source files for [partitioning](../crates/triplelight-storage/src/disk_snapshot/partitioned.rs)
and [predicate cursors](../crates/triplelight-storage/src/disk_snapshot/partitioned/predicate_runs.rs)
match byte for byte. The surrounding code and binary hashes can differ.

| Measured | Integrated | Change |
|---|---|---|
| `cc6b0e00` | `72c45174` | Wave 41 |
| `5ecb1b45` | `52de2793` | Transpose each predicate |
| `620e0a9d` | `f7a4a3f9` | Store the two endpoints |
| `439ccea5` | `c3463186` | Compact cursors, aligned comparison and direct lookup |
| `e81ea550` | `8b8080fc` | Admit runs by endpoint width |

The earlier `bb6f6da4` also corresponds to `72c45174` with one local
binding moved across allocations in the cursor module. The integrated
sequence starting at `72c45174` retains that revision's literal
representation, ordinary IRI decoder and builder. The historical controls include other changes.

The same campaign also measured [batched dictionary validation](../bench/results/vldb-wave46/vruns-vbatdict.json)
(`ef84fdb3` → `7b694be4`), [buffer reuse and integration](../bench/results/vldb-wave46/vbatdict-vbuffer.json)
(`7b694be4` → `bb6f6da4`) and [the original external verifier against
triple transposition](../bench/results/vldb-wave46/scratch-vtransposed.json)
(`7de717ef` → `5ecb1b45`). The first two comparisons changed scratch
wall time by −2.2% to +0.4% and −2.3% to +3.3% respectively. The latter
includes other integration changes. Wave 41 already included both
optimizations. The earliest external verifier took 3.39–3.88 times as
long as `5ecb1b45` on the three synthetic stores. That comparison spans
multiple changes, including the earlier predicate cursors.

## Protocol

All 208 samples ran on one Linux x86-64 boot with four logical CPUs,
four Rayon threads and an explicit 128 MiB cache target. The receipts
replace the shared boot identifier with its SHA-256 digest.

The [runner](../bench/vldb/verify.py) launches a fresh process for each
observation, hashes every snapshot file before and after the comparison,
and requires the exact expected file-size listing and an empty scratch
directory. The initial read warms filesystem caches. CPU time is user
plus system time. RSS is the high-water mark from `wait4`. Linux samples
of the unlinked file via `/proc` every 40 ms can miss short peaks. Tables
show the largest observed logical size in MiB on each side. An em dash
means no observation. The JSON retains allocated and logical bytes for
every sample. A sampled zero by itself cannot establish that no write
took place.

Each mode uses one ABBA block per input. In two-mode tests the order
is ordinary A B, scratch A B B A, ordinary B A. Each reported median
averages two observations. These results apply to the stated
inputs and cache target. Small differences are inconclusive. Ratios from
separate comparisons cannot be multiplied to infer a direct speedup.

## Reproduce the controls

Use Linux, Python 3.10 or later, and Rust 1.100. In separate checkouts of
`72c45174` and this revision run
`cargo +1.100.0 build --locked --release --features server --bin triplelight --example embedded_bench`.
Set `A` and `B` to absolute paths of the two `triplelight` binaries.
From this checkout run the following in Bash. Each immutable snapshot is
built once and reused across both binaries.

```bash
set -eu
export RAYON_NUM_THREADS=4
work=$(mktemp -d)
mkdir "$work/scratch"
inputs=()
grid() {
    local name=$1 pattern=$2 predicates=$3 rows=$4 orders=$5
    local nt="$work/$name.nt" base="$work/$name"
    local args=(--pattern "$pattern" --rows "$rows")
    if [[ "$pattern" != partial ]]; then args+=(--predicates "$predicates"); fi
    python3 -B bench/vldb/build_ordered.py "$nt" "${args[@]}"
    "$A" build-disk "$nt" "$base" --build-external --build-memory-mb=128 --parallel-load=2 --orders="$orders"
    "$A" verify "$base" --cache-mb=128 --scratch="$work/scratch"
    rm -- "$nt"
    inputs+=(--input "$base")
}
grid sets predicates 8604 4405248 6
grid sparse sparse-predicates 8604 4405248 6
grid mixed predicates 17 1114112 4
grid spill predicates 9558 2446848 4
grid stripes9558 sparse-predicates 9558 2446848 4
grid medium predicates 24576 6291456 4
grid stripes24576 sparse-predicates 24576 6291456 4
grid many predicates 24577 6291712 4
grid big predicates 1 4194321 6
grid large partial 0 6291473 4
python3 -B bench/vldb/verify.py "$A" "$work/controls.json" --candidate "$B" \
    --mode scratch --scratch "$work/scratch" --cache-mb=128 --sample-space-ms=40 "${inputs[@]}"
```

For each comparison select the input subset and order in the corresponding
JSON. Omit `--mode scratch` to measure both modes. The dense and sparse
[grids](../bench/vldb/build_ordered.py) preserve subject–predicate pairs
and object equality. The sparse version interleaves object and predicate
IRIs in dictionary order, changing ID locality and potentially compressed
size. The [Wave 41 recipe](perf-vldb-wave41.md#reproduce) identifies the
three synthetic inputs. The [WatDiv SF100 receipt](../bench/results/vldb-wave22/receipt-watdiv-sf100.json)
identifies the real generator input and snapshot.
