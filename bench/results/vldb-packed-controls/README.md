# V5 boundary reuse, directory search and physical read grouping

These local diagnostics test how much work each opt-in mechanism changes.
All three releases read the existing V5 permutations. The primary is
`198e542090339656f5ed3cd02a8e35851b1cff90`. Every candidate also has its
own disabled control. The [proofs and architecture](../../vldb/packed_multi.md)
specify the logical and physical cost models.

| Ledger | Candidate checkout | Measured change |
| --- | --- | --- |
| `carry/` | `182fd21cefd1851c83f61faf29b987594c285eb0` | Filter fence or multi-list feedback versus one retained boundary per target |
| `search/` | `5e5db455fad460d5d11fc8a08a53acb37c792679` | Repeat carry versus no carry, then hold carry fixed and change search |
| `fetch/` | `b73a53ec92651c9a3860f02acddf24757768426b` | Hold carry and galloping fixed and change the physical read policy |

These revisions are cumulative. Every controlled comparison uses the
same executable on both sides. The forced controls intentionally expose
unfavorable cases. The earlier [candidate screen](../vldb-packed-v5/README.md)
uses the more conservative hybrid planner on 184 eligible queries.

## Evidence and checks

The `filter-*` and `multi-*` JSON files are compact, lossless serializations
of the synthetic benchmark output, including warmups, sample timings,
answer digests, separate HTTP traces and original build fingerprints. The
replay command regenerates all synthetic answers and query digests, checks
the process schedule, recomputes original raw file hashes, and marks every
query whose warm median exceeded the fresh primary in both passes. It
checks both sets of no-carry controls independently. The result retains
every timing, including low latency samples sensitive to scheduling noise.

The `wd-*` files are portable WDBench ledgers. The independent V5 proof
covers all 61 single-variable cases in this diagnostic. Each run used a
separate HTTP and embedded Rust IDs session with the disabled, stream and
full controls. The worker settings match the [primary study](../vldb-packed-v5/README.md).
The replay validates every completed typed digest and compares each outcome
with the primary, including failures. No incomplete case contributes to a
matched work comparison. The same private query set and built graph are
required to measure again. The public replay reads neither.

```sh
r=bench/results/vldb-packed-controls
v5=bench/results/vldb-packed-v5
python3 bench/vldb/packed_controls.py "$r" "$v5/reference.json" "$OUT/replay.json"
cmp "$r/checked.json" "$OUT/replay.json"
```

Work counts for synthetic data come from a separate HTTP trace with two
warmups and one further query execution. WDBench counters are per live
session and use one attempt per case. No comparison treats different
interfaces or repeated policies as independent query samples. This host had
uncontrolled operating-system page residency and concurrent unrelated
work. The two-pass timing screen is for finding regressions to investigate.
It provides no defensible latency or throughput ranking. These results
cannot establish cold-cache behavior, production readiness or speed on the
remaining WDBench corpus.

## Reading the ablations

The synthetic graph has 262,144 possible subjects and 1,402,467 triples.
The 20 ledgers cover 600 process suites, each with two warmups and two
measured repetitions per query. All 5,400 per-query records agree with
the arithmetic oracle. The seven two-list and eleven multi-list cases
are deterministic stress probes. They should not be weighted as a
representative production distribution.

The first table uses streamed projections. For each row the target read
count before carry minus the count with carry exactly equals the number
of replayed boundaries. The latter counts are identical under all three
search methods. Comparisons refer to upper-fence tuples. The separate
synthetic runs with the earlier binary and the later search binary agreed
on the boundary counts.

| Input | Checked before | Checked after | Replayed | Restart | Resume | Gallop |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Two lists, synthetic | 9,105 | 9,078 | 27 | 113,007 | 112,710 | 72,384 |
| Multi-list, synthetic | 22,587 | 22,440 | 147 | 501,663 | 499,980 | 373,713 |
| WDBench, completed active cases per interface | 41,940 | 41,809 | 131 | 853,629 | 851,727 | 438,094 |

Every enabled WDBench search arm had 33 complete active cases, out of
51 complete and 61 attempted. All 33 required fewer comparisons under
galloping. Resumed binary search reduced comparisons on 18 and left 15
unchanged. All three methods examined the same 150,179 nonempty candidate
words on these cases. Strictly fewer tuple comparisons do not imply lower
CPU cost. In particular the carried frame saves very few checks here.

The grouping table covers only eligible disjoint target windows. It
reports calls to the positional reader and total bytes requested by those
calls, including gaps. It excludes qualifying prefixes with just a single
window. Every row holds the search policy fixed at gallop and uses the
same target masks. Increasing the byte allowance can trade substantial
extra traffic for fewer reads.

| Input | Exact calls | Bytes | 2× calls | Bytes | 4× calls | Bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Two lists, synthetic | 2,301 | 705,843 | 777 | 1,185,903 | 12 | 1,832,841 |
| Multi-list, synthetic | 5,943 | 2,212,911 | 4,110 | 2,804,322 | 1,959 | 4,495,572 |
| WDBench, completed grouped cases per interface | 17,231 | 19,015,226 | 10,165 | 23,125,775 | 5,614 | 29,630,632 |

In each enabled WDBench arm, 30 of the 33 active completed cases used
disjoint read groups. Those groups contained 41,518 of the
41,809 checked target frames. The 2× policy reduced calls in
29 cases. The 4× policy reduced them in
30. Exact, 2× and 4× read the same requested frame
payload. The wider policies also read intervening bytes. These counts
match across both interfaces and both enabled projection arms.

Across the eight WDBench ledgers there were 2,928 attempts and 2,448
independently verified completions. All 48 mode and policy combinations
matched the same 51 complete typed answers on the primary. The remaining
480 attempts consist of 432 row caps and 48 byte caps. All ten distinct
capped cases have independent over-cap proofs. No change in status or
answer was hidden. The original Wave 75 Jena pack separately agreed on
all 51 mutually completed queries in every arm.


### Caution from the negative cases

At the 2× allowance the streamed IDs arm flagged five of seven two-list
cases and seven of eleven multi-list cases as slower than the fresh primary
in both passes. Even at 4×, all four of `20-scattered`, `22-half`,
`23-reverse` and `24-misses` retained that flag. These short, sparse
probes can make the cost of uncached reads, partitioning and checking whole
frames visible against a warm baseline. The counters do not isolate these
costs. This is a reason to retain the conservative planner control in any
future same-boot trial. No experimental policy is enabled by default.

The [full report](checked.json) keeps the matched activation counts, each
unmatched status, per-query work and both-pass regression flags separately
for HTTP, embedded IDs and owned terms. Every raw synthetic report can also
be summarized relative to its own disabled arm or the fresh primary.

```sh
python3 bench/vldb/packed_report.py "$r/fetch/filter-quad.json" \
  "$OUT/filter-vs-off.json" --control off
python3 bench/vldb/packed_report.py "$r/fetch/filter-quad.json" \
  "$OUT/filter-vs-main.json" --control main
```

## Reproducing the trials

Build the four checkouts separately with Rust 1.100.0. From each checkout
use the following commands, keeping every release directory distinct.
Copy `wdbench-ids` from the standalone manifest's target into the
corresponding release directory if the targets differ.

```sh
cargo +1.100.0 build --locked --release --features server \
  --bin triplelight --example embedded_bench
cargo +1.100.0 build --locked --release \
  --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
```

Use this checkout's harness for every method. Set `A`, `C`, `S`, and `F`
to the primary, carry, search and fetch release directories respectively.
Use a fresh private directory for `OUT`. The generated input SHA-256 is
`4778d7f3f59367abd58ac399135bc89b9bbdaf2f40b20c791a50254c2ea58aff`.
A fresh primary rebuild reproduced the input, dictionary, four index
files and manifest byte for byte. The candidate verified the snapshot.
Run the trials serially. The optional diagnostics and timing passes have
different purposes. Always keep them separate.

```sh
export RAYON_NUM_THREADS=2
unset TL_PACKED_SOURCE TL_SHARED_POS TL_ADAPTIVE TRIPLELIGHT_TRACE_BLOCK_CACHE
h=bench/vldb/packed_tail.py
mkdir "$OUT"/carry "$OUT"/search "$OUT"/fetch
python3 "$h" prepare "$OUT/input" --items 262144 --needles
"$A/triplelight" build-disk "$OUT/input/input.nt" "$OUT/base" --build-external
"$F/triplelight" verify "$OUT/base" --cache-mb=1024

run_probes() {
  stage=$1
  release=$2
  trial=$3
  policy=$4
  search=$5
  fetch=$6
  shift 6
  python3 "$h" bench "$OUT/input" "$OUT/base" "$OUT/$stage/$kind-$trial.json" \
    --release "$release" --baseline "$A" --modes http ids owned \
    --arms off decoded stream full --layouts adaptive --runs 2 --passes 2 \
    --diagnostics --"$kind" "$policy" --search "$search" --fetch "$fetch" "$@"
}
for kind in multi filter
do
  control=feedback
  set --
  if [ "$kind" = filter ]
  then
    control=fence
    set -- --only 13-sparse 14-skew 20-scattered 21-clustered 22-half 23-reverse 24-misses
  fi
  run_probes carry "$C" "$control" "$control" restart off "$@"
  run_probes carry "$C" carry carry restart off "$@"
  for method in restart resume gallop
  do
    run_probes search "$S" "$method" carry "$method" off "$@"
  done
  run_probes search "$S" control "$control" restart off "$@"
  for method in off exact twice quad
  do
    run_probes fetch "$F" "$method" carry gallop "$method" "$@"
  done
done
```

For WDBench set `SOURCE`, `STORE` and `JENA` to the pinned pattern directory,
derived V5 base and Wave 75 original Jena pack. The overlap check is
cross-variant. Its scope and restrictions are the same as in the primary
study. Use the [WDBench preparation guide](../../vldb/wdbench/README.md)
for the private inputs and graph provenance.

```sh
w=bench/vldb/wdbench
run_real() {
  stage=$1
  release=$2
  trial=$3
  shift 3
  receipt="$OUT/$stage/private-$trial"
  python3 "$w/packed_dispatch.py" "$SOURCE" "$STORE" "$receipt" \
    --http "$release/triplelight" --ids "$release/wdbench-ids" \
    --cohort single --order off --arms off stream full "$@"
  python3 "$w/packed_compare.py" "$SOURCE" "$receipt" "$JENA" \
    "$receipt/overlap.json" --export "$OUT/$stage/wd-$trial.json"
}
for method in restart resume gallop
do
  run_real search "$S" "$method" --filter carry --multi carry --search "$method"
done
run_real search "$S" control --filter fence --multi feedback --search restart
for method in off exact twice quad
do
  run_real fetch "$F" "$method" --filter carry --multi carry --search gallop --fetch "$method"
done
python3 bench/vldb/packed_controls.py "$OUT" "$v5/reference.json" "$OUT/checked.json"
```

The two commands using `$v5` expect the primary evidence directory set
in the public replay example. Raw worker logs, the pattern files and
generated queries stay private. Rebuilt binaries, timestamps and timings
will change the report hashes on a new run.
