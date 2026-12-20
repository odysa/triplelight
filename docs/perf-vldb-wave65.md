# Wave 65 · Reuse validated dictionary text during external builds

On 4.3 million triples with distinct subjects and objects, median build time
fell from **6.344 to 5.227 seconds** with four orders. The checked builder
used as the baseline already validates each staged ID. Keeping those checks
and reusing the canonical text reduced build time by 15.31–17.62% across
the three unique-input configurations. On three other synthetic workloads,
the reductions were 2.78–5.50%. Peak process memory increased in 13 of the
15 comparisons.

## One source of canonical bytes

An external build stores terms in a private dictionary and replays its
recorded byte ranges in ID order. The previous reader parsed a term and
compared its rendering with the staged bytes. The writer then rendered
that same term again to check text ordering and determine its length.
[The writer](../crates/triplelight-storage/src/lazy_dictionary/mod.rs)
now uses the validated bytes for both operations. The block encoder still
receives the parsed term. Writers starting with an in-memory term continue
to produce canonical text.

```mermaid
flowchart TD
  subgraph Before
    A[Read staged bytes] --> B[Parse term and check canonical rendering]
    B --> C[Check ordinal and range]
    C --> D[Render term again for length and order]
    D --> M[Check sort order and term kind]
    M --> E[Encode dictionary block]
  end
  subgraph After
    F[Read staged bytes] --> G{Validated unescaped IRI?}
    G -->|Yes| H[Keep staged bytes and construct the term]
    G -->|No| I[Parse term and check canonical rendering]
    I --> J[Check ordinal and range]
    H --> J
    J --> K[Use validated bytes for length and order]
    K --> N[Check sort order and term kind]
    N --> L[Encode dictionary block]
  end
```

A bracketed IRI takes the direct path only when `NamedNodeRef::new` accepts
the complete interior. Its canonical representation is the validated
IRI enclosed in angle brackets. This shares the
[block decoder's check](../crates/triplelight-storage/src/term_block_codec.rs).
Other spellings take the full parser and must render byte for byte like
the input. The checks for UTF-8, embedded NULs, length, contiguous kinds,
ordinal, range extent, lexical order and RDF 1.2 features remain in place.
The [regression tests](../crates/triplelight-storage/src/lazy_dictionary/tests.rs)
alternate paths through the same buffer, comparing with independent full
parsing and rendering. They cover malformed brackets, escapes, Unicode,
fragments, literal suffixes, blanks and a quoted triple.

## Measurements

All samples came from one Linux x86-64 boot with four logical CPUs and four
Rayon threads. Each comparison used four fresh build directories in ABBA
order. The verifier then ran four times in ABBA order against the final A
store. Each sample starts a separate process. Hashing outside the timer
warms the OS page cache. Each time is the median of two samples per arm.
Peak RSS and sampled space are the **larger** of the two per-process peaks.
Arrows show A → B and change is `100 × (B/A − 1)` in wall time.

* A = `9d3bdc40` (`ordinal`) isolates replay after the exact staged ID
  check. A = `e8133755` (`codeimport`) is an extra unique-input control
  from before that check. Both comparisons use B = `b91b8aba`
  (`stagedbytes`). The second control includes both changes.
* The integrated patch is `210de791` on `3a0c94a8`, where `ac4c6a8d`
  already supplies the ID check. Its storage source and the timed
  [driver](../bench/vldb/storage.py) are identical to `b91b8aba`.
  The full integrated executable includes later executor work and was
  not timed here.
* The [unique generator](../bench/vldb/build_ordered.py) creates
  8,600,001 distinct IRIs including the predicate. The
  [development fixtures](../bench/vldb/workload.py) have 9,207,080
  BSBM-like, 9,720,000 LUBM-like and 4,291,667 WatDiv-like input rows.
  These measurements cover external N-Triples builds on synthetic data.
  They do not establish HDT import performance or a cross-engine ranking.

### Builds

All builds force the external path. Where shown, the advisory memory
budget applies to a four-order build. The other cases use the default
budget. Space includes temporary and output files in the build directory,
sampled every 100 ms. The sampler can miss short peaks.

| Baseline | Input | Orders | Wall s | Change | CPU s | Peak RSS MiB | Sampled space MiB |
|---|---|---|---:|---:|---:|---:|---:|
| `9d3bdc40` | Unique | 4 | 6.344 → 5.227 | −17.62% | 11.652 → 10.639 | 845.93 → 864.04 | 541.34 → 541.34 |
| `9d3bdc40` | Unique | 4, 65 MiB | 7.264 → 6.152 | −15.31% | 9.682 → 8.510 | 157.61 → 171.64 | 671.36 → 671.36 |
| `9d3bdc40` | Unique | 6 | 6.508 → 5.408 | −16.91% | 11.943 → 11.007 | 863.97 → 864.10 | 541.34 → 541.34 |
| `e8133755` | Unique | 4 | 6.292 → 5.228 | −16.91% | 11.707 → 10.645 | 848.10 → 864.05 | 541.34 → 541.34 |
| `e8133755` | Unique | 4, 65 MiB | 7.201 → 6.132 | −14.85% | 9.543 → 8.481 | 157.89 → 171.70 | 671.36 → 671.36 |
| `e8133755` | Unique | 6 | 6.470 → 5.348 | −17.34% | 11.929 → 10.853 | 882.06 → 872.23 | 541.34 → 541.34 |
| `9d3bdc40` | BSBM-like | 4 | 5.602 → 5.298 | −5.44% | 15.792 → 15.661 | 483.54 → 487.67 | 330.44 → 330.44 |
| `9d3bdc40` | BSBM-like | 4, 128 MiB | 6.579 → 6.217 | −5.50% | 16.184 → 15.795 | 218.98 → 220.30 | 623.62 → 621.37 |
| `9d3bdc40` | BSBM-like | 6 | 6.568 → 6.252 | −4.81% | 17.408 → 17.140 | 529.74 → 578.11 | 330.44 → 330.44 |
| `9d3bdc40` | LUBM-like | 4 | 7.337 → 7.110 | −3.09% | 19.705 → 19.569 | 506.86 → 513.97 | 506.47 → 506.47 |
| `9d3bdc40` | LUBM-like | 4, 128 MiB | 8.668 → 8.319 | −4.02% | 19.901 → 19.473 | 219.35 → 231.82 | 678.41 → 676.66 |
| `9d3bdc40` | LUBM-like | 6 | 8.331 → 8.088 | −2.91% | 21.237 → 21.121 | 508.17 → 505.08 | 506.47 → 506.47 |
| `9d3bdc40` | WatDiv-like | 4 | 2.821 → 2.735 | −3.03% | 7.936 → 7.874 | 299.77 → 311.73 | 211.16 → 211.16 |
| `9d3bdc40` | WatDiv-like | 4, 128 MiB | 3.194 → 3.079 | −3.60% | 7.678 → 7.550 | 205.70 → 209.80 | 283.65 → 284.65 |
| `9d3bdc40` | WatDiv-like | 6 | 3.211 → 3.122 | −2.78% | 8.594 → 8.553 | 303.92 → 309.62 | 211.16 → 211.16 |

All 15 build wall and CPU medians fell. The largest RSS increase was
**48.37 MiB** in the six-order BSBM-like run. The 65 MiB setting still
allowed a 171.64 MiB peak on the unique input against `ordinal`. The
samples cannot isolate the cause of the memory differences. Sampled
space differed by at most 4 KiB on default-budget builds. At 128 MiB,
sampled space changed by −2.25 MiB on BSBM-like, −1.74 MiB on LUBM-like
and +1.00 MiB on WatDiv-like.

### Verification and file equality

The verifier uses its native cache target of one quarter of physical
memory, with a 256 MiB fallback when RAM is unknown. It has the same
settings in both four-order rows. Eight verification medians rose, with changes
across all cases between −1.36% and +1.28%. Verification peak RSS rose
by up to 12.15 MiB. Two starts per arm support a descriptive comparison
only. In particular the small changes here give no basis for claiming a
verification speedup.

| Baseline | Input | Orders | Wall s | Change | CPU s | Peak RSS MiB |
|---|---|---|---:|---:|---:|---:|
| `9d3bdc40` | Unique | 4 | 0.762 → 0.766 | +0.41% | 2.624 → 2.619 | 527.27 → 527.13 |
| `9d3bdc40` | Unique | 4, 65 MiB | 0.764 → 0.767 | +0.46% | 2.648 → 2.653 | 527.38 → 527.23 |
| `9d3bdc40` | Unique | 6 | 0.891 → 0.890 | −0.12% | 2.928 → 2.901 | 765.27 → 761.14 |
| `e8133755` | Unique | 4 | 0.755 → 0.758 | +0.49% | 2.628 → 2.620 | 527.27 → 527.25 |
| `e8133755` | Unique | 4, 65 MiB | 0.757 → 0.753 | −0.58% | 2.632 → 2.610 | 527.28 → 527.35 |
| `e8133755` | Unique | 6 | 0.888 → 0.889 | +0.12% | 2.963 → 2.990 | 761.37 → 763.21 |
| `9d3bdc40` | BSBM-like | 4 | 1.346 → 1.364 | +1.27% | 4.723 → 4.666 | 1,063.23 → 1,065.23 |
| `9d3bdc40` | BSBM-like | 4, 128 MiB | 1.378 → 1.365 | −0.95% | 4.723 → 4.697 | 1,061.24 → 1,061.31 |
| `9d3bdc40` | BSBM-like | 6 | 1.957 → 1.930 | −1.36% | 6.596 → 6.549 | 1,569.27 → 1,567.38 |
| `9d3bdc40` | LUBM-like | 4 | 1.514 → 1.507 | −0.44% | 5.194 → 5.184 | 1,111.22 → 1,123.37 |
| `9d3bdc40` | LUBM-like | 4, 128 MiB | 1.491 → 1.492 | +0.05% | 5.143 → 5.093 | 1,111.78 → 1,111.34 |
| `9d3bdc40` | LUBM-like | 6 | 1.994 → 1.967 | −1.35% | 6.958 → 6.881 | 1,653.36 → 1,653.56 |
| `9d3bdc40` | WatDiv-like | 4 | 0.681 → 0.681 | +0.09% | 2.353 → 2.363 | 505.75 → 505.77 |
| `9d3bdc40` | WatDiv-like | 4, 128 MiB | 0.680 → 0.688 | +1.28% | 2.345 → 2.364 | 505.61 → 505.68 |
| `9d3bdc40` | WatDiv-like | 6 | 0.942 → 0.937 | −0.53% | 3.293 → 3.194 | 747.62 → 741.73 |

All 60 builds and 60 verifications passed. The driver checks each file's
size and SHA-256 for every build, then rechecks the last A store after
verification. All 56 expected file entries across the eight combinations
of input and order count matched the [Wave 47 receipts](../bench/results/vldb-wave47).
This is a byte-identity comparison across waves. The timing baselines
differ, so the earlier percentages do not combine with these.

The [five reports](../bench/results/vldb-wave65) preserve each measurement
and binary, input and output digests. The boot identifier is replaced with
its SHA-256 digest. File prefixes identify the A executable and suffixes
identify the input.

## Reproduce

From the repository root, use a fresh directory and Rust 1.100.0.
The two patches below reconstruct the measured source trees using commits
from the integrated history. Both checks compare the complete Git tree
before compiling. A different environment can change executable hashes.

```bash
set -euo pipefail
work=$(mktemp -d)
export CARGO_TARGET_DIR="$work/target" RAYON_NUM_THREADS=4
unset TRIPLELIGHT_DEDUP_TERMS TRIPLELIGHT_DEDUP_MAP_MB TRIPLELIGHT_DEDUP_TRACE
git worktree add --detach "$work/src" e8133755

build_replay_cli() {
    (cd "$work/src" && cargo build --release --locked --features server \
        --bin triplelight --example embedded_bench)
    cp "$CARGO_TARGET_DIR/release/triplelight" "$work/$1"
}

build_replay_cli codeimport
git diff ac4c6a8d^ ac4c6a8d | git -C "$work/src" apply --index -
test "$(git -C "$work/src" write-tree)" = 838443840ea14f0f43dfb77037c28f39bc258602
build_replay_cli ordinal
git diff 210de791^ 210de791 | git -C "$work/src" apply --index -
test "$(git -C "$work/src" write-tree)" = 241f4c73e759065a5b7bd4226990786d7315f2b1
build_replay_cli stagedbytes

python3 -B bench/vldb/workload.py "$work/input"
python3 -B bench/vldb/build_ordered.py "$work/input/unique.nt" --pattern unique
for base in ordinal codeimport; do
    python3 -B bench/vldb/storage.py "$work/$base" "$work/stagedbytes" \
        "$work/input/unique.nt" "$work/$base-unique.json" \
        --six-orders --low-memory 65 --sample-space-ms 100
done
for input in bsbm lubm watdiv; do
    python3 -B bench/vldb/storage.py "$work/ordinal" "$work/stagedbytes" \
        "$work/input/$input.nt" "$work/ordinal-$input.json" \
        --six-orders --low-memory 128 --sample-space-ms 100
done
```
