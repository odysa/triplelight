# Wave 16 · Reusing predicate columns across joins and small updates

The useful unit of reuse in this experiment is a predicate and its
subject runs. A second query can change its filter, projection or grouping
aggregate while reusing the same encoded edges. This helps when many
subjects have holes, several values, or a few edits that would otherwise
invalidate an entire column.

Two limits matter. On a generated university graph, a ten-request sequence
took **564.68 → 610.63 ms** over HTTP. Constructing two large columns on the
second request outweighed the subsequent savings. A 100-request sequence
that alternated two joins after priming took **5074.98 → 3221.72 ms**, at
a different cache setting and with higher peak resident memory. The two
sequences are distinct experiments. Neither result is a claim about the
standard LUBM query suite.

## Data structure and invariants

```mermaid
flowchart TB
  subgraph Before
    P[Probe two predicates] --> F{Both dense and functional?}
    F -->|yes| D[Aligned integer lanes]
    F -->|no or edited| G[General scans and joins]
  end
  subgraph After
    I[PSO predicate scans] --> C[Bounded per-snapshot directory]
    C -->|admit after reuse| E[Encode local object IDs]
    E --> A[Direct column or sparse and multi-valued pages]
    A --> U[Merge changed subject runs for this reader]
    U --> Z[Intersect subjects and fold runs into group lanes]
    C -->|miss, pinned or over budget| G
  end
```

* [Encoding](../crates/triplelight-core/src/column/encode.rs) starts flat
  and converts the prefix into pages on the first failed layout check.
  Each object code maps back to a full term ID. A block of 128 slots
  carries the full block address. Aliases go to an exact map. The temporary
  directory has at most 65,536 slots and 8,192 allocated blocks. Zero is a
  hole. One projection admits at most 262,144 distinct objects.
* [Pages](../crates/triplelight-core/src/column/pages.rs) cover 4,096
  subject IDs. They store codes in subject order and use 16-bit offsets
  for sparse and multi-valued runs. Very large pages or too many pages
  cause ordinary execution to take over. A gap in subject IDs costs no
  pages for the skipped intervals.
* For each shared subject let K be its key run and V its value run.
  Each key gets the count and sum of the eligible V entries. Distributing
  that one partial aggregate to each K entry preserves the multiplicity
  of the K × V join. AVG uses the final sum and count. With a weighted
  subtree the contribution is the sum of its weights. The [executor](../crates/triplelight-exec/src/agg/columns.rs)
  partitions subjects between workers, bounds private accumulators and
  retains the general path when it cannot prove eligibility.
* [Admission](../crates/triplelight-storage/src/disk_snapshot/columns.rs)
  uses the pre-existing PSO cache share. There are at most 256 resident
  payloads and 512 directory entries. A counter saturates at 15 and
  halves at shared 64-probe boundaries. Two recent touches can fill free
  space. Displacing an unpinned entry needs at least three touches and
  strictly higher recent demand. Eligible victims are oldest first.
  Only one caller stages a replacement at a time. A held reference keeps
  its column alive. Staging, encoder scratch, the query and process
  overhead are additional to resident payload bytes.
* The [overlay](../crates/triplelight-core/src/column/patch.rs) replaces
  only affected subject runs in a request-local view. A deletion can
  leave an explicitly empty run. New terms receive local codes. The old
  reader keeps its original objects and rows. A 256 KiB edit directory
  and 1 MiB code allowance bound the patch, with fallback on overflow.

[Pham and Boncz](https://ir.cwi.nl/pub/25056/pham2016.pdf) describe RDF
property columns, implicit subjects and exceptions.
[Idreos et al.](https://www.vldb.org/pvldb/vol4/p586-idreos.pdf) study
workload-driven construction of indexes.
[Papailiou et al.](https://www.cslab.ece.ntua.gr/~dtsouma/index_files/RDFcache_sigmod15.pdf)
study reuse of SPARQL subquery results. Here each retained projection
belongs to one immutable base, stores all edges for its predicate and can
serve different joins. The experiment tests the combination of lazy
construction, multiplicity-preserving aggregation and subject-local
repairs. It does not establish priority for the component techniques.

## Method

A is `6df6f7a7`, B is `404c4ec8`. Wave numbers reflect development order.
Both ran on one GCP `n2-highmem-4` boot with four vCPUs, Ubuntu 24.04,
50 GB pd-ssd, Rust 1.100.0, release builds and four Rayon threads.
[Raw reports](../bench/results/vldb-wave16/) are lossless gzip JSON.
Each contains binary and graph identifiers, timings and answer digests.
The [HTTP driver](../bench/vldb/admission/README.md) measures loopback
POST through the last byte. Each sequence includes its first request.
Statistics are ready before timing. Filesystem pages may already be
resident. The driver checks every response against an independent typed
bag and replays the requests separately for plan traces. The [generated
graph oracle](../bench/vldb/generated_columns/README.md) uses SQLite over
the input N-Triples. No answer check or trace replay is timed.

## Reuse and displacement over HTTP

Each row reports the mean total across four fresh processes per binary
in paired AB, BA, AB, BA order and the highest process peak including
statistics. A crossing is the first request from which cumulative saved
time stayed strictly positive through the last request. A dash means
there was no such crossing. A crossing near the end of a noisy series
need not indicate useful reuse.

| Report | Requests per start | Total ms | Peak RSS MiB | Crossing in each pair |
|---|---:|---:|---:|---|
| `eligibility` | 96 | 382.19 → 222.89 | 144.5 → 138.9 | 27, 27, 27, 26 |
| `pressure-1` | 60 | 274.13 → 273.65 | 68.5 → 68.8 | –, 47, –, 4 |
| `pressure-90` | 60 | 162.00 → 168.83 | 94.5 → 90.9 | –, 20, –, – |
| `pressure-128` | 60 | 130.85 → 130.97 | 90.5 → 86.9 | –, 1, –, – |
| `shift-90` | 48 | 139.13 → 105.41 | 78.6 → 89.0 | 26, 13, 26, 26 |
| `lubm-1` | 10 | 1484.85 → 1483.08 | 151.2 → 149.2 | 1, 7, –, 2 |
| `lubm-6144` | 10 | 564.68 → 610.63 | 316.8 → 458.8 | –, –, –, – |
| `lubm-1400-1` | 100 | 5074.98 → 3221.72 | 330.3 → 447.8 | 5, 5, 6, 5 |
| `lubm-1400-20` | 100 | 2980.58 → 2382.57 | 331.8 → 463.1 | 5, 5, 5, 5 |

The eligibility graph varies density and multiplicity on 200,000 subjects.
The pressure graph uses 100,000 subjects. Three frequently accessed pairs,
a burst of eight one- or two-use pairs and a return to the first three
expose a 4.2% regression at 90 MiB. With the same budget a sustained switch
to two new pairs improved by 24.2%. At 1 MiB the projections were declined.
The 128 MiB case was nearly flat.

The generated UBA100 graph has 13,879,970 input lines and 2,007 department
keys. The enrollment join has 2,894,749 course edges. Advising has 411,501
edges and misses 637,031 subjects on the link side. The ten-query tests
use 1 or 6,144 MiB. The 1,400 MiB schedules prime with 16 enrollment
requests and then interleave 84 requests with one or twenty advising
requests per enrollment revisit. They repeat a small set of query texts.
The measured speedup is specific to these reuse patterns.

The next table breaks out means per request by position within each
phase in `eligibility` and `lubm-6144`. The last column averages all
later requests within that phase. Weighted and unweighted queries
alternate on the university graph, so individual positions have different
work even in A. Enrollment request two alone costs 114 ms more on B.

| Phase | Requests | First ms | Second ms | Later ms |
|---|---:|---:|---:|---:|
| dense | 12 | 9.92 → 10.84 | 5.70 → 6.29 | 1.35 → 1.32 |
| density81 | 12 | 9.18 → 9.19 | 4.84 → 6.24 | 1.26 → 1.24 |
| density79 | 12 | 9.68 → 8.89 | 8.67 → 7.39 | 4.93 → 1.27 |
| far | 12 | 5.95 → 6.60 | 6.98 → 5.49 | 3.98 → 1.17 |
| extra | 12 | 8.20 → 8.54 | 8.77 → 7.56 | 5.12 → 1.34 |
| mixed | 12 | 9.85 → 10.64 | 5.90 → 9.40 | 5.31 → 2.24 |
| patchy | 12 | 6.90 → 7.73 | 7.10 → 5.81 | 4.00 → 1.19 |
| revisit | 12 | 1.33 → 1.26 | 1.25 → 1.30 | 1.23 → 1.19 |
| enrollment | 4 | 234.76 → 232.44 | 71.80 → 185.97 | 72.79 → 37.79 |
| advising | 6 | 17.02 → 18.88 | 28.66 → 40.87 | 16.71 → 14.22 |

## Embedded reads after a durable edit

The [embedded driver](../bench/vldb/admission/updates.md) holds an
earlier read snapshot of 400,000 subjects, warms the pair, then replaces
one or 64 consecutive values in each selected page. One atomic update
deletes and inserts each changed value. The report gives medians across
four fresh processes per binary. Each query sequence is eight calls
through owned Rust results. The combined column takes the median of
the per-trial sums. All requests, including the held snapshot after
the edits and the latest read, matched the independent oracle.

| Pages | Changed subjects | Update ms | Eight reads ms | Update + reads ms |
|---:|---:|---:|---:|---:|
| 0 | 0 | 0.00 → 0.00 | 6.23 → 6.30 | 6.23 → 6.30 |
| 1 | 1 | 4.43 → 4.15 | 316.15 → 7.44 | 320.56 → 11.66 |
| 1 | 64 | 5.41 → 5.44 | 603.29 → 7.56 | 608.66 → 13.00 |
| 8 | 8 | 4.42 → 4.32 | 479.80 → 7.52 | 484.29 → 11.84 |
| 8 | 512 | 13.52 → 13.07 | 771.13 → 8.13 | 784.50 → 21.18 |
| 32 | 32 | 5.95 → 6.24 | 581.99 → 7.66 | 587.94 → 13.89 |
| 32 | 2048 | 42.03 → 42.53 | 875.66 → 9.06 | 917.69 → 51.64 |
| 64 | 64 | 7.94 → 7.86 | 632.90 → 7.68 | 640.84 → 15.59 |
| 64 | 4096 | 82.44 → 83.07 | 936.51 → 10.23 | 1018.44 → 93.49 |

A falls back to the general path as soon as the predicate changes.
B shares the unmodified runs and replays the delta on each request.
The gain is in repeated reads. Updating 4,096 subjects itself took
82.44 → 83.07 ms. At that scale the update dominates the combined
latency of B. The zero-edit control is nearly flat. This test covers
single-writer batches with a held reader. It cannot establish throughput
with competing writers, compaction behavior or crash recovery.

## Existing synthetic controls

Each control uses ABBA process order, two warm-ups and nine full drains
per start. Entries are the means of the two within-process medians.
Small changes in either direction are visible.

| Query | Answer rows | HTTP ms |
|---|---:|---:|
| bi_q1_factorized_tree | 10 | 5.75 → 5.85 |
| bi_q3_shared_ranges | 10 | 7.83 → 7.33 |
| bi_q4_expr_not_exists | 10 | 4.85 → 4.73 |
| tree_CA | 10 | 5.13 → 5.44 |
| range_overlap | 10 | 7.81 → 7.21 |
| anti_type31 | 10 | 3.13 → 3.15 |
| lubm_agg_dept_score | 10 | 2.78 → 2.85 |

## Reproduction

Check out each SHA in a fresh tree. Copy `examples/overlay_bench.rs`
from B to A. In both trees run
`cargo build --locked --release --features server --bin triplelight --example overlay_bench`.
Set `A` and `B` to the release directories and run from B. Set `NT` and
`STORE` to the [UBA100 input and verified four-order store](perf-vldb-wave22.md).
Set `SYNTH` to the parent directory of four-order
[synthetic stores](perf-vldb-wave12.md) named bsbm, lubm and watdiv.

```bash
set -eu
export RAYON_NUM_THREADS=4
v=bench/vldb
bins=(--binary "$A/triplelight" --candidate "$B/triplelight" --trials 4)
python3 "$v/admission/run.py" eligibility.json "${bins[@]}" --subjects 200000 --requests 12
for spec in pressure-90 shift-90 pressure-128 pressure-1; do
  python3 "$v/admission/run.py" "$spec.json" "${bins[@]}" "--${spec%%-*}" \
    --subjects 100000 --cache-mib "${spec#*-}" --requests 8
done
python3 "$v/admission/updates.py" "$A/examples/overlay_bench" \
  "$B/examples/overlay_bench" updates.json --trace --rounds 2
python3 "$v/paired.py" "$A/triplelight" "$B/triplelight" "$SYNTH/{suite}" \
  controls.json --small --stats --runs 9
for spec in 6144 1 1400-1 1400-20; do
  case "$spec" in
    6144) flags=(--require-pair) ;;
    1) flags=(--require-no-pair) ;;
    *) flags=(--interleave "${spec#*-}") ;;
  esac
  python3 "$v/generated_columns/measure.py" lubm "$NT" "lubm-$spec.json" \
    "${bins[@]}" --store "$STORE" --cache-mib "${spec%-*}" "${flags[@]}"
done
python3 -B -m unittest discover -s "$v/admission" -p '*test*.py'
python3 -B -m unittest discover -s "$v/generated_columns"
```
