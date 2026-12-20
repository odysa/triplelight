# Wave 46 · Exact verification one predicate at a time

On the [Wave 48 derived WDBench graph](perf-vldb-wave48.md), the
external verifier checked **1,253,567,798 triples in 396.22 s**, down
from 557.69 s. Temporary storage fell from 15.04 GB to 2.02 GB and
peak process memory rose 0.5%. Both revisions used a 128 MiB decoded cache
target. The improvement comes from comparing pairs within a predicate
and writing only the oversized runs to temporary storage.

The external verifier checked the same 10,882,381-triple WatDiv SF100
snapshot in **2.086 s**, down from **4.334 s** at a 128 MiB cache target.
Sampled scratch fell from 124.539 MiB to zero. Peak process memory
rose by 31.8 MiB. When the predicate directory fits, the new algorithm
sorts one predicate at a time, so the largest predicate determines the
spill size. The general fallback still handles larger directories.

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
sequences in contiguous runs. The verifier must also prove
that PSO and POS describe the same triples.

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
bits. An oversized predicate needs scratch for its own pairs. The verifier
truncates and reuses the file between large predicates, bounding its
logical size by the largest run times the pair width.

Each active cursor holds one block of 256 pairs. A 48 MiB limit on those
blocks admits 24,576 compact predicates or 12,288 wide ones. The number
of predicates must also fit the PSO block count to bound repeated decodes
at run boundaries. Otherwise each non-SPO order uses the general external
comparison, up to 12 bytes per default-graph triple or 24 with wide IDs.
The 48 MiB covers active pairs only. Sort capacity, directories, lookup
metadata, decoding buffers and allocator behavior affect process RSS.
A writable scratch parent outside the snapshot is required even when
the file stays empty.

## Integrated comparison

[Integrated samples](../bench/results/vldb-wave46/integrated.json) compare
Wave 41 on `72c45174` with `200fcce2`. The only runtime changes are in
the two external verification modules and CLI help. Later commits in
this series add tests, documentation and measurements. Each cell shows
baseline → candidate. The ratio divides baseline wall time by candidate
wall time.

| Input | Scratch wall s | CPU s | Peak RSS MiB | Sampled scratch MiB | Ratio |
|---|---:|---:|---:|---:|---:|
| 8,604 dense | 3.359 → 1.275 | 3.660 → 1.545 | 86.8 → 55.2 | 50.414 → 0.000 | 2.635× |
| Single 6.29M | 1.784 → 1.254 | 2.009 → 1.503 | 79.0 → 80.3 | 72.000 → 48.000 | 1.423× |
| 24,577 dense | 4.391 → 4.395 | 4.389 → 4.375 | 84.6 → 86.9 | 72.003 → 72.003 | 0.999× |
| WatDiv SF100 | 4.334 → 2.086 | 5.689 → 3.640 | 94.5 → 126.4 | 124.539 → 0.000 | 2.078× |

Wall time fell by 62.1% on the six-order grid and 29.7% on a single
large predicate that still spilled. The latter used a third less scratch.
With one more predicate than the limit, the fallback took 0.1% longer
and used 2.3 MiB more peak RSS. On WatDiv SF100, CPU time fell by
36.0% and wall time by 51.9%.

### A billion triples on a separate host

[WDBench samples](../bench/results/vldb-wave46/wdbench.json) use the
same two executables and cache target on the immutable Wave 48
`derived-55-v1` store. Its four orders contain **1,253,567,798 triples**.
The six files total 26,451,598,094 bytes. The import substitutes one
language tag and 54 IRIs under a pinned source hash. This comparison
checks consistency of the derived graph. [Wave 49](perf-vldb-wave49.md)
checks the two source releases separately.

| Input | Scratch wall s | CPU s | Peak RSS MiB | Sampled scratch MiB | Ratio |
|---|---:|---:|---:|---:|---:|
| WDBench derived | 557.69 → 396.22 | 797.13 → 627.85 | 1,206.3 → 1,212.5 | 14,345.945 → 1,925.705 | 1.408× |

In execution order, the four elapsed times were 571.967 s (A),
396.402 s (B), 396.029 s (B) and 543.407 s (A). The median wall time
fell 29.0%, CPU time fell 21.2% and peak RSS rose 0.5%. Sampled logical
scratch fell 86.6%.
An independent pass over a file with the same PSO digest counted 8,604
contiguous predicate IDs. Of these, 29 have more than 6,291,456 rows.
The largest has 252,406,041 rows, so its pairs occupy 2,019,248,328
bytes. Wave 41 partitions all triples into 15,042,813,576 bytes.
The sampled maxima matched both file sizes.

For the same comparison, follow the build instructions below, set
`WD_STORE` to the imported snapshot and use an empty writable
`SCRATCH` directory with free space for the larger file plus overhead.

```bash
RAYON_NUM_THREADS=4 python3 -B bench/vldb/verify.py "$A" wdbench.json --candidate "$B" \
    --mode scratch --input "$WD_STORE" --scratch "$SCRATCH" --cache-mb=128 --sample-space-ms=40
```

To recover the run lengths, open the PSO file with
`DiskIndex::<3>::open`. Starting at row zero, read the first field with
`get(row)?[0]`, obtain `range(&[predicate])?`, record its length and
advance directly to the end of that range. Repeat until the index ends.

### Earlier prototype

[Prototype samples](../bench/results/vldb-wave46/direct.json) compare
`cc6b0e00` with `e81ea550` on the same four inputs. Those revisions
also differ outside the verifier. WatDiv SF100 took 47.5% less
wall time with 22.4 MiB more peak RSS. Both builds selected the
fallback at 24,577 predicates, where the prototype took 0.5% longer.

| Input | Scratch wall s | CPU s | Peak RSS MiB | Sampled scratch MiB | Ratio |
|---|---:|---:|---:|---:|---:|
| 8,604 dense | 3.342 → 1.276 | 3.634 → 1.547 | 86.7 → 55.1 | 50.414 → 0.000 | 2.620× |
| Single 6.29M | 1.788 → 1.268 | 2.017 → 1.528 | 78.5 → 81.2 | 72.000 → 48.000 | 1.410× |
| 24,577 dense | 4.395 → 4.416 | 4.386 → 4.411 | 84.8 → 86.6 | 72.003 → 72.003 | 0.995× |
| WatDiv SF100 | 4.274 → 2.244 | 5.710 → 4.262 | 99.9 → 122.3 | 124.539 → 0.000 | 1.905× |

## Changes measured separately

### Sorting one predicate

[Triple transposition](../bench/results/vldb-wave46/vbuffer-vtransposed.json)
compares `bb6f6da4` → `5ecb1b45`. At this point the sort still holds all
three IDs. Each cell reports scratch verification except the ordinary wall
column. The ratio uses scratch wall time.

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

### Compact cursors and direct lookup

[Cursor comparison](../bench/results/vldb-wave46/cursors.json) compares
`620e0a9d` → `439ccea5`. This step combines storing checked compact
endpoints with direct indexing and the single-predicate comparison. It
keeps the earlier limit of 9,557 predicates.

| Input | Scratch wall s | CPU s | Peak RSS MiB | Sampled scratch MiB | Ratio |
|---|---:|---:|---:|---:|---:|
| 8,604 dense | 2.596 → 1.294 | 2.866 → 1.568 | 71.2 → 55.1 | 0.000 → 0.000 | 2.007× |
| 8,604 sparse | 2.644 → 2.318 | 2.960 → 2.626 | 72.3 → 56.1 | 0.000 → 0.000 | 1.141× |
| 17 dense | 0.188 → 0.155 | 0.249 → 0.214 | 33.1 → 33.1 | 0.000 → 0.000 | 1.211× |
| Single 4.19M | 1.163 → 1.008 | 2.129 → 1.950 | 74.9 → 74.8 | 0.000 → 0.000 | 1.154× |
| Single 6.29M | 1.388 → 1.289 | 1.626 → 1.520 | 80.1 → 80.2 | 48.000 → 48.000 | 1.076× |
| 9,558 dense | 1.607 → 1.569 | 1.722 → 1.718 | 64.7 → 64.5 | 28.002 → 28.002 | 1.025× |

At 8,604 predicates the two grids have identical endpoint relationships.
The dense IDs allow direct lookup, while sparse IDs need a hash map.
Both grids used about 16 MiB less peak RSS. Wall time fell by 50.2% on
the dense grid and 12.3% on the sparse grid. The single-predicate paths
took 7.1–13.3% less time without changing the amount spilled.

### More predicates at the same active block budget

[Admission comparison](../bench/results/vldb-wave46/threshold.json)
compares `439ccea5` → `e81ea550`. The 24,576 and 24,577 controls differ
by exactly one 256-row predicate. The larger grid selects the general
fallback in both builds.

| Input | Scratch wall s | CPU s | Peak RSS MiB | Sampled scratch MiB | Ratio |
|---|---:|---:|---:|---:|---:|
| 8,604 dense | 1.330 → 1.290 | 1.599 → 1.566 | 55.1 → 55.2 | 0.000 → 0.000 | 1.031× |
| 9,558 dense | 1.602 → 0.417 | 1.707 → 0.501 | 63.8 → 54.1 | 28.002 → 0.000 | 3.842× |
| 9,558 sparse | 1.675 → 0.731 | 1.964 → 0.863 | 77.7 → 58.2 | 28.002 → 0.000 | 2.290× |
| 24,576 dense | 4.571 → 1.186 | 4.566 → 1.384 | 84.7 → 87.2 | 72.000 → 0.000 | 3.853× |
| 24,576 sparse | 4.787 → 2.496 | 5.133 → 2.804 | 84.8 → 88.8 | 72.000 → 0.000 | 1.917× |
| 24,577 dense | 4.416 → 4.414 | 4.405 → 4.410 | 84.6 → 86.8 | 72.003 → 72.003 | 1.000× |

Admitting the four newly eligible grids reduced wall time by 47.8–74.0%.
Their peak RSS fell for 9,558 predicates but rose by 2.4–4.0 MiB at
24,576. Both 24,577-predicate builds used the same scratch space and
their wall times differed by less than 0.1%. The abrupt change between
24,576 and 24,577 comes from the bounded cursor array. The fallback
sorts every other order against SPO.

## Measured builds and integration

The left column identifies the earlier experimental builds.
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
representation, ordinary IRI decoder and builder.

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

The 288 non-WDBench samples share one Linux x86-64 boot. The four
WDBench samples share a second boot. Both hosts used four logical CPUs,
four Rayon threads and an explicit 128 MiB cache target. Receipts
replace each boot identifier with its SHA-256 digest. Independent
arm64 rebuilds of all ten generated controls matched each of the
66 file digests recorded on x86-64.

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
`72c45174` and `200fcce2` run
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

### Check the scratch boundary without sampling

On Linux or macOS, limit the size of each regular file the verifier can
write. Send its output through pipes so the limit applies to its single
scratch file. The dense and sparse grids at the cursor limit must pass
with zero writable bytes. Each spilling case must also fail one byte
below its expected size. This checks logical file extent outside timing.
Physical allocation and cumulative I/O can differ.

```bash
python3 -B - "$B" "$work" <<'PY'
import errno, resource, signal, subprocess, sys
from pathlib import Path

binary, work = sys.argv[1], Path(sys.argv[2])
scratch = work / "scratch"

def verify(name, limit):
    def restrict():
        signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
        resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))

    run = subprocess.run([binary, "verify", work / name, "--cache-mb=128",
                          f"--scratch={scratch}"], capture_output=True, preexec_fn=restrict)
    assert not any(scratch.iterdir())
    return run

for name, size in [("medium", 0), ("stripes24576", 0), ("big", 0),
                   ("many", 6_291_712 * 12), ("large", 6_291_473 * 8)]:
    passed = verify(name, size)
    assert passed.returncode == 0 and passed.stdout.startswith(b"snapshot verified\n")
    if size:
        failed = verify(name, size - 1)
        assert failed.returncode == 1 and f"os error {errno.EFBIG}".encode() in failed.stderr
    print(name, size)
PY
```
