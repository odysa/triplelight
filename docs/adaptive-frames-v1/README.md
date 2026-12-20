# Adaptive triple frames, local pilot

The [format and reproduction guide](../../bench/vldb/adaptive_frames.md)
describes the encoder, decoding argument, ablations and checks. These are
development measurements on an Apple M1 Max running macOS 27.0, Rust 1.100.0,
release profile. The host was shared. Use these data for correctness,
storage and hypothesis selection. End-to-end latency and throughput claims
require isolated paired runs. The adaptive writer remains opt-in.

Run the following from the repository root with Python 3.11 or later. It
checks the original observations, replayed byte identities and controls
before printing the [machine-readable summary](summary.json).

```sh
python3 bench/vldb/adaptive_report.py docs/adaptive-frames-v1 | cmp docs/adaptive-frames-v1/summary.json -
```

## Stratified frame experiment

[Source identities](sources.json) cover LUBM-100 (13,409,395 triples),
BSBM (100,000,748) and WDBench (1,253,567,798). The executable sampled
1,024 full frames per permutation on each store, seeded at 44. No partial
last block was sampled. Each arm decoded the same 1,048,576 ordered rows
per store across the four indexes and checked them against the originals.
These are **sampled index bytes per triple**, including the 36-byte directory
entry per block. The term dictionary, manifest and fixed file envelope are
excluded. To reproduce the table, sum one round's four byte totals and
divide by 262,144. Across all eight rounds the sizes were deterministic.

| Store | V5 | Gap | Dictionary | Both | Reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| LUBM-100 | 13.3405 | 10.7080 | 10.2908 | 7.8234 | 41.36% |
| BSBM | 15.1542 | 12.4620 | 11.8483 | 9.5222 | 37.16% |
| WDBench | 18.7139 | 16.6271 | 16.7552 | 15.1073 | 19.27% |

[Raw timings](frames.csv) contain all 384 observations. The table below
uses the median of the eight per-round sums across the four permutations,
divided by 4,096 frames. Each cell gives **encoding / decoding ns per frame**.
This initial development binary included the grouped packer and bounded
window extraction. Later changes to the adaptive writer and unpacking
make these clocks historical. They remain here to document costs observed
before those changes.
The adaptive policy costs more CPU than this control on all three datasets.
Both comparisons matter because reduced I/O may offset that cost on a cold
scan while a memory-resident query may see the CPU penalty directly.

| Store | V5 | Gap | Dictionary | Both |
| --- | ---: | ---: | ---: | ---: |
| LUBM-100 | 1007 / 572 | 1186 / 686 | 1272 / 678 | 1715 / 745 |
| BSBM | 1026 / 559 | 1246 / 662 | 1072 / 637 | 1562 / 682 |
| WDBench | 1069 / 603 | 1248 / 705 | 1232 / 695 | 1689 / 765 |

## Original and revised V5 codecs

The [paired replay](v5-pairs.csv.gz) compares the unmodified V5 codec from
`a9fcc931` with the grouped path of the new codec. This path now requires
`TL_FAST_V5=1` on V5 files. Both re-encoded exactly
the same bytes and decoded the same rows as the independent reader on
12,288 distinct sampled frames, or 3,145,728 ordered rows. Use the
[standalone probe instructions](../../bench/vldb/adaptive_frames.md#isolating-the-unchanged-v5-format)
with the same three stores to regenerate the observations.

Each pair contains four orders, one process per order. The process order
was ABBA BAAB with A as the original codec. Pair the first A with the
first B, and so on, matching the eight rounds within each pair. For each
round divide the sum of four clocks by 4,096. The table gives medians
in nanoseconds per frame and the number of pairs with a lower clock.
The 32 pairs per dataset include repeated rounds in the same process.
Treat them as a diagnostic, without assuming independent observations.

| Store | Encode A → B | Lower | Decode A → B | Lower | Median process RSS A → B in bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| LUBM-100 | 1,858 → 1,499 | 28/32 | 1,159 → 778 | 30/32 | 9,224,192 → 9,281,536 |
| BSBM | 1,497 → 1,210 | 32/32 | 934 → 608 | 32/32 | 9,306,112 → 9,453,568 |
| WDBench | 2,277 → 1,571 | 30/32 | 1,556 → 840 | 31/32 | 9,822,208 → 9,936,896 |

Median RSS increased on every store. The standalone probes and the
earlier in-engine codec ablation have different binaries, call sites
and host loads. Only compare arms within one experiment.

## Whole-store parity pilot

The [32 build records](builds.jsonl) contain executable and source hashes,
all file hashes and byte counts, build and native verification times, peak
RSS, a 5 ms sample of peak temporary and total allocated file bytes and the
independent Python reader's comparison receipts. The first BSBM control was
unusually slow and remains in the data. The runs used a fixed order with a
single build per arm, which precludes a speedup inference. A 5 ms sample can
miss short disk peaks.

Each input has 65,537 distinct triples, including a one-row final frame.
The first two inputs are fixed prefixes of local **synthetic** benchmark
files, separate from the large stores above. Their exact SHA-256 digests
are in the records. The last two use the repository's deterministic
generator.

```sh
head -n 65537 "$SYNTHETIC/bsbm.nt" > bsbm.nt
head -n 65537 "$SYNTHETIC/lubm.nt" > lubm.nt
python3 bench/vldb/build_ordered.py grid.nt --pattern sparse-predicates --predicates 17 --rows 65537
python3 bench/vldb/build_ordered.py single.nt --pattern random --rows 65537
```

The original development run and the [release replay](rebuilds.jsonl.gz)
each used an external builder with `--parallel-load=1 --build-memory-mb=64`
and a four-order store. The original build records contain the reference
bytes and decoded row receipts. The archived replay predates the V5 opt-in switch. It used the grouped
V5 codec and the updated V6 codec, the same inputs and the writer switches recorded for each arm.
All 32 replayed stores matched every original file hash, including the
dictionary and manifest, as well as all four ordered row digests. Each
run checked 8,388,736 ordered rows. Run the following with the four
input files in the current directory and a fresh output path. The
[driver](../../bench/vldb/adaptive_builds.py) validates source digests,
records the native verification and compares each arm to its own V5
baseline with the independent Python reader.

```sh
export CARGO_TARGET_DIR="$WORK/fresh-target"
cargo build --release --locked -p triplelight --bin triplelight --features server \
  --message-format=json-render-diagnostics > "$WORK/cargo.jsonl"
RAYON_NUM_THREADS=2 python3 bench/vldb/adaptive_builds.py "$CARGO_TARGET_DIR/release" . \
  "$WORK/rebuilds" --cargo-log "$WORK/cargo.jsonl"
```

Use an empty Cargo target. Switching between worktrees in one target
can reuse a more recently built storage library from the other tree.
The driver checks that Cargo recompiled the storage crate and CLI in
this source tree, then verifies the executable hash, each physical header
and every file hash. Local compiler event paths remain outside the public
receipts. The [gated build](gated-build.json) and its
[44-store replay](gated-builds.jsonl.gz) include the original 32 arms
with `TL_FAST_V5=0`, plus all 12 V5 cases with `TL_FAST_V5=1`. These
rebuilds cover the original V5 accumulator, grouped packing, projected
POS and both adaptive encodings. All 44 matched every reference
file and all 11,534,512 ordered row positions.

The table gives complete store bytes per triple, including all file
envelopes and the dictionary.

| Arm | BSBM prefix | LUBM prefix | Sparse grid | Single predicate |
| --- | ---: | ---: | ---: | ---: |
| V5 | 9.929 | 18.007 | 21.082 | 5.785 |
| Gap | 7.430 | 13.132 | 19.102 | 2.192 |
| Dictionary | 9.553 | 16.027 | 18.613 | 5.785 |
| Both | 7.066 | 11.160 | 16.633 | 2.192 |
| Transpose | 9.929 | 18.007 | 21.082 | 5.785 |
| Share | 8.248 | 16.103 | 21.082 | 4.642 |
| Both + transpose | 7.066 | 11.160 | 16.633 | 2.192 |
| Both + share | 6.235 | 10.821 | 16.633 | 1.884 |

Transposing without borrowing
frames changes physical order and costs the same space as its corresponding
control. Sharing saved just five bytes over the entire sparse grid.
Local dictionaries alone brought no benefit on the single-predicate grid.
No one encoding wins on all columns.

## Failure found outside the pilot

A named-graph regression reproduced with `TL_SHARED_POS=share TL_ADAPTIVE=all`
during development. The storage test `dataset_base_matches_its_source_and_a_row_model`
failed while opening the manifest with `UnexpectedEof`. The triple projection
had removed the named-graph GPOS job too. The correction applies the
projection exclusion only to the default graph's triple jobs. It shipped in
[PR #458](https://github.com/odysa/triplelight/pull/458). The local
pilot stores above have no named graphs.


## Independent SPARQL replay

The [reader matrix](crossread/README.md) checks all 44 stores under both
V5 codec settings on both interfaces. Each fixture's 66 queries run
twice per worker. The 23,232 typed answer comparisons agree with a
separate input-derived evaluator, including duplicate-preserving joins
and aggregates. OS cache state and other workloads were uncontrolled.
The timings in this correctness panel are descriptive only.
