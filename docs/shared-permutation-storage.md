# Reusing OSP to build and serve POS

**Experimental, disabled by default.** We tested whether two logical
orders can use the same encoded rows without exposing a new query API.
On three development graphs, sharing cut total storage by 5.0–19.5%.
It also increased cold query cost on two graphs. The build lost a little
throughput on each graph. The first version does not meet a simultaneous
storage, ingestion and query improvement criterion.

## One stable scatter

```mermaid
flowchart TB
 subgraph Before
  A[Translated triples] --> S[Sort SPO, PSO and OSP]
  A --> U[Separate full POS sort and frames]
 end
 subgraph After
  T[Translated triples] --> V[Sort SPO, PSO and OSP]
  V --> P[PSO predicate ranges]
  V --> O[Sequential OSP scan]
  O --> B[Rank within predicate]
  P --> B
  B --> D[Logical POS block]
  D -->|local| F[Encoded payload]
  D -->|contiguous OSP interval| R[Checked source descriptor]
  R --> L[Logical POS reader]
  F --> L
  L --> Q[Existing scans, seeks and cache]
  T -->|insufficient staging budget| H[Existing POS sort]
 end
```

Within a fixed predicate, OSP in lexicographic order is already ordered
by object and subject. PSO gives the exact starting rank and length of
each predicate range. Increment the next free rank on every OSP arrival.
This maps each source row bijectively to its correct POS rank. A sorted
PSO block whose last predicate equals the previous one cannot contain a
transition, so only boundary blocks need decoding to recover the ranges.
The builder rejects missing or surplus rows and partial outputs.

Every 256-row block is written when full. The physical directory stores
a logical block number because blocks finish out of order. A single
predicate can leave at most its initial straddling block and its current
block open. If a routing allowance of 16 KiB per predicate exceeds the
advisory build budget, the builder falls back before creating POS. This
does not cap process memory. In particular, index directories grow with
the number of blocks and POS uses 36 bytes per directory entry.

Only a source interval that arrives consecutively and fills its output
block from the first position can be shared. It touches at most two OSP
frames. The 22-byte reference holds the physical offset, starting row,
last frame row count, encoded lengths and CRC-32C checksums. The reader
checks the complete source frames, slices them, then rotates OSP to POS.
There are no reference chains. The POS directory and checksums also
cover locally encoded blocks. A new magic value, `RDFPOS01`, keeps
incompatible readers from treating these bytes as a conventional index.
Keep the whole store together. An older reader needs a conventional
rebuild. Default builds retain their original format.

Set `TL_SHARED_POS=transpose` for stable scatter with local frames or
`TL_SHARED_POS=share` to allow references. Both apply to external builds
of the default graph. Graph-first quad orders retain their own builder.
An early version wrongly removed the GPOS job when named graphs were
present. The timed fixtures contain triples only. The integrated code
restricts this optimization to triples and tests dataset verification
under the opt-in setting. A corruption fixture writes a separate local
POS first so that corrupting OSP still tests permutation consistency.
A second test independently damages a referenced frame.

## Measured costs

One GCP n2-highmem-4 boot, four Rayon threads and four build workers,
256 MiB advisory build budget, 6,144 MiB cache and 2,048 MiB query budget.
The order was main, control, transpose, shared, packing and its reverse
for builds and separately for each query mode. Main was frozen before
the unrelated in-memory distinct-count change. Control uses the sharing
binary with the feature off. Packing is an independent byte-compatible
codec experiment. Its implementation is excluded from this rollout.

Every cold observation uses a fresh process, after synchronizing six
store files and requesting page eviction. Linux `mincore` showed no
resident store pages before any of the 140 starts. Startup can read
pages before the query begins. The kernel, executable, hardware and
device caches are uncontrolled. Each cold request is followed by five
repetitions in that worker. All 840 typed answers matched across arms
and modes. This verifies equivalence to main on these fixtures. It does
not independently establish the correctness of main.

B/t counts all six files. M/s divides rows by median build seconds in
millions. RSS and scratch are maxima across two starts, in MiB. Scratch
samples allocated blocks every 25 ms, excluding final files. It can miss
short peaks. The four times sum per-query medians in ms for Rust raw
IDs and HTTP, excluding startup. The last two columns sum cold process
read counters in MiB over both starts, including startup. They measure
kernel block reads, which can include read-ahead. See the
[complete ledgers and per-case summaries](../bench/results/shared-layout-v1/)
for throughput, nearest-rank percentiles, worker high-water memory,
verification time, physical read deltas and file digests.

| Synthetic | Arm | B/t | M/s | RSS | Scratch | IDs cold | IDs warm | HTTP cold | HTTP warm | Read IDs | Read HTTP |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| WatDiv-like | main | 12.060 | 1.545 | 315.7 | 211.9 | 109.43 | 58.99 | 187.61 | 131.02 | 26.4 | 26.4 |
| WatDiv-like | control | 12.060 | 1.554 | 337.9 | 211.9 | 122.69 | 59.65 | 188.38 | 127.45 | 26.4 | 26.4 |
| WatDiv-like | transpose | 12.060 | 1.505 | 298.3 | 211.9 | 105.28 | 61.95 | 196.92 | 128.29 | 26.4 | 26.4 |
| WatDiv-like | shared | 9.706 | 1.533 | 292.1 | 211.9 | 105.01 | 59.97 | 191.80 | 127.49 | 26.4 | 26.4 |
| WatDiv-like | packing | 12.060 | 1.563 | 336.5 | 211.9 | 104.63 | 58.93 | 188.93 | 132.17 | 26.4 | 26.4 |
| BSBM-like | main | 13.353 | 1.580 | 313.8 | 526.8 | 473.18 | 178.95 | 460.70 | 183.51 | 81.6 | 81.3 |
| BSBM-like | control | 13.353 | 1.572 | 311.5 | 526.8 | 469.28 | 175.97 | 465.12 | 183.07 | 80.9 | 81.5 |
| BSBM-like | transpose | 13.353 | 1.538 | 316.9 | 421.5 | 519.26 | 176.79 | 519.97 | 184.18 | 94.6 | 94.6 |
| BSBM-like | shared | 11.810 | 1.569 | 299.4 | 421.5 | 499.54 | 174.79 | 538.35 | 189.52 | 96.6 | 96.7 |
| BSBM-like | packing | 13.353 | 1.616 | 306.5 | 526.8 | 456.49 | 174.74 | 464.24 | 183.21 | 81.1 | 81.3 |
| LUBM-like | main | 14.714 | 1.224 | 445.5 | 556.2 | 384.08 | 225.99 | 838.57 | 618.99 | 106.6 | 106.3 |
| LUBM-like | control | 14.714 | 1.226 | 460.3 | 556.2 | 373.28 | 223.11 | 885.84 | 635.90 | 106.7 | 116.4 |
| LUBM-like | transpose | 14.714 | 1.215 | 423.8 | 527.9 | 384.80 | 224.28 | 898.20 | 633.69 | 109.5 | 109.8 |
| LUBM-like | shared | 13.979 | 1.218 | 450.8 | 527.9 | 424.09 | 223.28 | 907.56 | 621.30 | 115.4 | 115.4 |
| LUBM-like | packing | 14.714 | 1.253 | 456.9 | 556.2 | 368.06 | 222.92 | 858.62 | 618.46 | 106.6 | 106.9 |

The BSBM-like case reduced sampled scratch from 526.8 to 421.5 MiB,
while HTTP cold reads rose from 81.3 to 96.7 MiB. The local-transpose
control already read 94.6 MiB. This points to the out-of-order physical
layout as a possible cost independent of donor decoding. The single
WatDiv-like query did not discriminate between layouts on cold bytes.
Two starts per arm provide little statistical precision. No result here
is a measurement of official benchmark coverage or billion-scale gains.

The [first attempt](../bench/results/shared-layout-v1/partial/) stopped
after ten builds because the guest lacked `fincore`. Its results remain
separate. The replacement uses `mincore` and restarted the entire design.

## Reproduction

The measured builds used Rust 1.100.0. The following commits are pinned.

| Role | Revision |
|---|---|
| Main | `8627e703a1f897a7360f9139994cb28000a8c15a` |
| Share and transpose, triples only | `3d293a2ff97dcf3383597e0a9706b10187a2147a` |
| Packing with sharing off | `1fb884bb709521cc4bdd12cb40428a369ab34c5d` |
| Trial driver | `7aa175b3fd7cb96ec84b6292c744e1767dab1632` |

In each software checkout export a distinct absolute `CARGO_TARGET_DIR`.
Use both commands with the same directory. Point A, B and C below at
their respective release directories. The input generator must start
with an empty directory.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
(cd bench/vldb/wdbench && cargo build --release --locked --features spool --bins)
```

On an isolated Linux host, from the driver checkout, run

```sh
export RAYON_NUM_THREADS=4
python3 -B bench/vldb/workload.py fixtures
for suite in watdiv bsbm lubm; do
  case "$suite" in
    watdiv) rows=4291667 ;;
    bsbm) rows=9207080 ;;
    lubm) rows=9720000 ;;
  esac
  python3 -B bench/vldb/layout_trials.py "fixtures/$suite.nt" "synthetic:$suite" "$rows" "result-$suite" \
    --main "$A" --share "$B" --fast "$C" --arms main control transpose shared packing \
    --blocks 1 --query-blocks 1 --runs 5
done
```

To check the committed results from the current repository root run

```sh
for suite in watdiv bsbm lubm; do
  root="bench/results/shared-layout-v1/$suite"
  python3 -B bench/vldb/layout_report.py "$root" > report.json
  cmp "$root/summary.json" report.json
done
```
