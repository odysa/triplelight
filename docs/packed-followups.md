# When does a compressed join pay for its own postings?

Five follow-ups to the [initial study](packed-joint-gcp.md) separate
compressed projection, reuse, probe order and target residency. These
are **historical prototypes**, each compared on one boot against its
own disabled arm. Selected panels also include the mainline release at
that freeze. The current V5-only reader has a different scope. In
particular the historical direct gap and OSP readers are absent from
the V5 release. These data establish no default, new binary, competitor
or billion-triple speed claim.

```mermaid
flowchart LR
  subgraph Before
    A[Original 19-query fixture] --> B[Warm whole-list joins]
  end
  subgraph Followups
    C[Regenerate RDF] --> D[Intersect actual predicate sets]
    D --> E[Enumerate leaf witnesses and slices]
    C --> F[Build and verify each physical layout]
    F --> G[Whole postings, seed or bounded target probes]
    G --> H[HTTP, owned Rust and Rust IDs]
    E --> I[Typed bag and ordered answer checks]
    H --> I
    I --> J[Paired timings, first calls and regressions]
  end
```

## A repeated suite can hide expensive construction

The confirmation panel below uses a 700,997-triple graph, 19 queries,
two mirrored passes and seven timed calls after two warmups per query.
The total is the sum of per-query medians across the two pass medians,
in milliseconds. Each p50, p95 and p99 is a nearest rank over 266 warm
calls in one arm and interface. Serial queries per second divide calls
by time on that interface's measured clock. HTTP drains the complete
response. Embedded timers cover result production and consumption,
excluding output serialization used for checking typed terms. They do
not measure concurrent server capacity.

| Interface | Arm | Total ms | p50 ms | p95 ms | p99 ms | Serial queries/s |
|---|---|---:|---:|---:|---:|---:|
| HTTP | Frozen main | 55.550 | 2.055 | 7.183 | 7.903 | 340 |
| HTTP | Off | 52.098 | 1.959 | 6.825 | 7.154 | 363 |
| HTTP | Full | 21.414 | 0.512 | 3.935 | 4.149 | 868 |
| Owned Rust | Frozen main | 40.150 | 1.306 | 5.855 | 6.132 | 471 |
| Owned Rust | Off | 37.822 | 1.174 | 5.632 | 6.006 | 499 |
| Owned Rust | Full | 10.328 | 0.048 | 2.780 | 3.069 | 1,821 |
| Rust IDs | Frozen main | 35.356 | 1.278 | 4.445 | 4.651 | 534 |
| Rust IDs | Off | 33.425 | 1.165 | 4.231 | 4.639 | 565 |
| Rust IDs | Full | 6.275 | 0.051 | 1.244 | 1.477 | 2,994 |

Within the same ID panel, projecting from checked decoded blocks took
22.492 ms, streaming compressed lanes 12.167 ms, and reusing complete
postings 6.219 ms. Letting ordinary probes exploit residents as well
cost 6.275 ms. The small final increase argues against attributing all
of Full's improvement to the extra resident-probe path.

The separate ten-query BGP seed panel took 24.721 ms with optimization
off, 22.909 ms with a plain seed, 20.222 ms streaming and 18.484 ms in
Full on the ID clock. Full lost two of ten queries versus off.
HTTP changed from 38.577 to 31.231 ms with two losses. On the nine
skew cases in the later adaptive-filter panel, ID time regressed from
4.485 to 7.538 ms with decoded projection. Stream and Full took
1.553 and 0.393 ms. HTTP changed from 10.422 to 4.313 ms in Full,
including one loss. A different isolated four-query skew panel had
one loss on each interface. Its first request per fresh process summed
to 3.611 ms off and 2.342 ms in Full on the ID clock. OS pages were
uncontrolled throughout.

## A faster eleven-query total hid seven losses

The multi-input fixture has 1,402,467 triples. It adds scattered and
clustered targets, repeated predicates, late emptiness, mixed directions,
an eight-input count and a binding projection. Each cell below sums the
eleven target-query medians. Losses count ratios above one using the
median of matched per-turn latency ratios against that panel's disabled
arm. No failed measurement is replaced by a latency.

| ID policy | Off ms | Full ms | Losses | Additional seven-query prologue, off / Full ms |
|---|---:|---:|---:|---:|
| Multi disabled | 8.604 | 7.878 | 0 | — |
| Fixed windows | 7.875 | 6.762 | 7 | — |
| Feedback | 8.640 | 6.801 | 7 | — |
| Adaptive | 8.290 | 6.531 | 7 | — |
| Multi disabled after prologue | 7.957 | 1.180 | 0 | 12.684 / 0.431 |
| Feedback after prologue | 9.554 | 6.740 | 7 | 13.020 / 0.345 |
| Adaptive after prologue | 9.796 | 1.036 | 0 | 13.048 / 0.358 |

In the adaptive panel without the prologue, the scattered probe was
5.01 times slower and the early-empty shape 6.10 times slower. The
other losses were cluster, parity, reverse, heavy and eight. HTTP
moved from 17.650 to 12.358 ms and lost five cases. Owned execution
moved from 8.937 to 7.102 ms and lost seven. Decoded projection with
adaptive multi filtering took 24.040 ms on IDs.

The prologue consists of seven ordinary queries that can populate target
postings. A separate instrumented HTTP pass observed 22,587 target
visits without that prologue and zero with it, with 105 resident target
occurrences in the latter case. These are diagnostics over repeated
probes. They do not establish the exact dispatch of a timed Rust call.
The prologue table includes its warm medians. The raw warmups retain
first construction costs. The seven queries, warmups and resulting
resident state differ from a workload that only asks the eleven joins.
The contrast motivates testing bounded admission from actual prior
demand rather than assuming targets are always free.

## Interaction with sharing

The confirmation campaign built each layout once. Its V5 store occupied
5,881,236 bytes or 8.390 bytes per triple. The adaptive shared-POS store
occupied 2,660,617 bytes or 3.795 bytes per triple. Their builds took
0.44 and 0.37 s at 152,496 and 138,232 KiB peak RSS. The corresponding
rates were 1.59 and 1.89 million triples/s. The revisions differ and
the timers have coarse resolution. These single builds cannot establish
a causal improvement in ingestion. GNU time's output-block counters
do not measure peak scratch space.

On that smaller store six queries had a clear streaming penalty when
the reader only supported ordinary frames or added OSP references.
The ID totals were 4.898 → 7.125 ms and 4.825 → 6.356 ms respectively.
Reading gap frames lowered the total from 4.924 to 3.620 ms. Reading
both kinds lowered it from 4.973 to 3.180 ms. Full reached 0.220 ms
in the last panel. These results distinguish the first cost of
constructing postings from the cheap reuse observed on repeated calls.

## Reproduction

The [raw ledgers](../bench/results/vldb-packed-followups/) contain the
complete timers, diagnostic events, resource summaries, status manifests,
executable digests and store identities. The [report](../bench/results/vldb-packed-followups/report.json)
keeps every per-query median, matched ratio and loss and separates
first requests in the isolated panels. The same boot used four Rayon
threads, 6,144 MiB cache and statistics enabled. Most panels reversed arm
order in the second pass. The two first-probe panels used four alternating
passes on IDs only. The replay checks 762 successful attempts, 8,292
query visits and 58,044 timed calls plus 16,584 warmups. A visit records
a stable answer digest checked by the original runner. Replay checks that
digest against arithmetic and independent enumeration of actual graph
memberships, multiplicities, filters and ordered slices. The comparison
of frame streams covered all four permutations of each non-V5 build.

| Checkout variable | Exact revision |
|---|---|
| `BASE1` | [2f8e0620](https://github.com/odysa/triplelight/commit/2f8e0620a5963af32b6bc75398c79f109cb85b83) |
| `BASE2` | [198e5420](https://github.com/odysa/triplelight/commit/198e542090339656f5ed3cd02a8e35851b1cff90) |
| `BGP` | [2d726055](https://github.com/odysa/triplelight/commit/2d726055f2c86ee89f23ba8e5781628d14de6945) |
| `PROBES` | [90682c80](https://github.com/odysa/triplelight/commit/90682c803ea0cfcd3ec861e669b8fb7ec416785e) |
| `CONFIRM` | [f200b698](https://github.com/odysa/triplelight/commit/f200b69885d244e72aa87154d5d598dcdc2937eb) |
| `MULTI` | [ec6e358a](https://github.com/odysa/triplelight/commit/ec6e358a0a13ca3be32e178268773f06316c2ff2) |

Run the first block in a current checkout with Python 3.11 or later.

```sh
p=bench/vldb/packed_study
r=bench/results/vldb-packed-followups
python3 -B -m unittest discover -s "$p"
python3 -B "$p/followups.py" "$r" | cmp - "$r/report.json"
```

For new measurements use GNU time on a dedicated Linux host with
Rust 1.100.0. Set the variables above to distinct checkout roots. Leave
the target directory local to each checkout and start from fresh paths.
The older binary in the multi study uses the newer workload driver.

```sh
set -e
for tree in "$BASE1" "$BASE2" "$BGP" "$PROBES" "$CONFIRM" "$MULTI"
do
  (cd "$tree" && cargo build --locked --release --features server --bin triplelight --example embedded_bench)
done
mkdir replay
measure_packed() {
  bash "$p/run.sh" "$1" "$2/target/release" "$3/target/release" "$3" "run-$1" "$CONFIRM/target/release"
  python3 -B "$p/capture.py" "run-$1/results" "run-$1/stores" "replay/$1.json.gz"
}
measure_packed bgp "$BASE1" "$BGP"
measure_packed probes "$BASE1" "$PROBES"
measure_packed skew "$BASE2" "$CONFIRM"
measure_packed confirm "$BASE2" "$CONFIRM"
measure_packed multi "$BASE2" "$MULTI"
python3 -B "$p/followups.py" replay > replay/report.json
```

Keep partial output on failure. Boot, executable and elapsed-time
identities are expected to differ across new experiments.
