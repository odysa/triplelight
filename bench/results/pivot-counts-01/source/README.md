# Reproducing the exact two-edge Gram experiment

The historical treatment added eleven Rust files under `examples/pivot_stats/`. It left the planner, executor, on-disk indexes and defaults unchanged. This packet recovers that example at its measured revision. Replaying the source and checking the timings are separate tasks.

## What the example computes

For a shared variable `x` and two distinct free leaf variables, each incident edge gives a choice of leaf. A feature specifies a predicate and whether the edge enters or leaves `x`. With degree `d_i(x)` in feature `i`, the exact number of solutions is

$$G_{ij}=\sum_x d_i(x)d_j(x).$$

The input is a set of triples. The two leaf values may coincide. Identical features contribute the square of the degree, including repeated choices of one edge. The formula excludes bound leaves, repeated leaf variables, filters, projection deduplication and longer joins. Agreement of counts does not verify complete answer tables.

~~~text
Verified immutable snapshot
  PSO predicate census + SPO/OSP co-group by pivot
    ├─ original summary mode → moments and intervals
    └─ exact mode → diagonal squares
                  + strict triangle for materialized pivots
                  + compressed feature columns for deferred pivots
                                ↓
                        detached TLGRAM01
~~~

The exact builder takes no query list. It requires a complete census of at most 16,384 predicates. A missing predicate contributes zero. Every pivot pays all diagonal products immediately. E also computes all distinct-feature products at build time. T and H defer those products for pivots with strictly more than 64 and 16 nonzero directional features respectively. The cutoff concerns support width, so repeated neighbors on one feature do not widen it.

The explicit triangle uses lazy 64-by-64 tiles. The product of two feature totals bounds the sum of their pointwise products. Maximum totals within each tile therefore determine a safe cell width. Deferred postings carry a pivot ordinal gap and degree with a short form for degree one. For distinct features the query adds the explicit cell to the dot product at common deferred ordinals. These pivot sets are disjoint and exhaustive. Diagonal lookups need no postings.

## Recover the source

From this directory with CPython 3.12 or 3.14 and its standard library, run

~~~sh
sh verify.sh python3.12
sh verify.sh python3.14
~~~

The shallow check uses no Git history. It reconstructs 11 source files, the measured patch and the 643-entry source manifest from 632 base commitments. The [lineage ledger](lineage.json) records SHA-256 pins. [The archive](lineage.xz) contains three NUL-separated project diffs in order, starting with the six-file moment example, then exact products and finally a six-line change to `main.rs`. That last change adds a comment and the traced answer-flush boundary before final validation and destruction. The measured cumulative patch has SHA-256 `acee97d00673b7d2c645be2a9b761b9f5b1c9b21420c9a61694709e6e261469c`.

Use a full local clone containing `c70db09a0247c7dffbc7c144d10b157cda04bc6e` for the stronger check. Supply a new output directory.

~~~sh
KIT="$PWD"
WORK="$(mktemp -d)"
sh verify.sh --history "$CLONE" --out "$WORK/source"
(cd "$WORK/source/tree" && shasum -a 256 -c ../source.sha)
~~~

The verifier reads Git objects without changing a checkout. It checks every selected path, mode and blob against the base inventory, then writes the complete build inputs under `tree/`. The export also includes `gram.patch`, `stock.sha`, `patch.sha` and `source.sha`. Omit `--history` for just these four files, or omit `--out` to avoid writing any source. The historical source archive digest in the ledger identifies the original tar container. The full check compares the selected contents independently of tar formatting.

The archived release records show Rust and Cargo 1.100.0, successful build and lint exits, and 16 passing example tests. The build emitted Cargo manifest warnings. The recorded example digest matches the program assigned to the study. An authorized custodian can compare the retained executable with `sh verify.sh --binary "$EXE"`. This checks bytes without execution. The ledger does not attest the compiler invocation or promise byte-identical fresh builds.

## Optional fresh synthetic run

With Rust 1.100.0 installed and both the toolchain and dependencies cached, build in the exported tree. These commands assume the variables above.

~~~sh
export RUSTUP_TOOLCHAIN=1.100.0
export CARGO_TARGET_DIR="$WORK/target"
(
    cd "$WORK/source/tree" &&
    cargo test --offline --release --locked --example pivot_stats &&
    cargo build --offline --release --locked --example pivot_stats --bin triplelight
) || exit 1
BIN="$WORK/target/release"
SYN="$KIT/synthetic"
python3.12 -IBS -Werror "$SYN/native.py" "$SYN" "$SYN" "$WORK/run" \
    --acquire "$BIN/triplelight" "$BIN/examples/pivot_stats"
~~~

Retain the printed `proof_sha` externally. To replay a completed synthetic capture without invoking either binary, use

~~~sh
python3.12 -IBS -Werror "$SYN/native.py" "$SYN" "$SYN" "$WORK/run" --replay "$PROOF_SHA"
~~~

The [generated fixtures](synthetic/fixtures.py) and [independent model](synthetic/reference.py) compare the complete sidecar bytes, selected build counters and every returned pair. The synthetic harness has 52 successful configurations, 8,140 requests and 11 expected refusals. Its cutoffs are 0, 1, 4 and 64 with a 16 MiB example budget. The public helpers tighten JSON type checks. The offline tests also compare the model with direct enumeration for all 256 two-vertex two-predicate graphs and test both study cutoff boundaries. The model assumes the historical external builder's term ordering.

## Study interface and limits

With fresh paths and a separately verified immutable snapshot, the two operations were

~~~sh
export RAYON_NUM_THREADS=1 BENCH_CACHE_MIB=64 PIVOT_TRACE=1
"$BIN/examples/pivot_stats" gram-build "$SNAP" "$NEW_FILE" "$CUTOFF" 1600
"$BIN/examples/pivot_stats" gram-query "$SNAP" "$NEW_FILE" "$PAIRS"
~~~

A request line has four tab-separated fields, each direction (`in` or `out`) followed by its bare predicate IRI. The two answer endpoints must coincide. Discard all output if the process fails, even after the traced flush. Keep logs private because the program emits dictionary identifiers.

The 18 builds used all six permutations of E, T and H in ledger order. Query services followed reverse acquisition order, with a cold process and a fresh reopen process per file. The 1,600 MiB core budget bounds selected allocations. It excludes snapshot metadata, process overhead and cache occupancy. The registered services used a separate 12 GiB memory limit. A direct CLI run does not recreate the service controls, cache checks, private graph or request panel. Statistics construction scans an existing snapshot. Its rate cannot be interpreted as RDF ingestion or endpoint throughput.
