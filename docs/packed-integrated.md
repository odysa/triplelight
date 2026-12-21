# Controlled comparison of packed joins and physical layouts

This protocol separates a fresh mainline build from runtime ablations of
one candidate. It uses the 1,402,467-triple deterministic skew fixture
and fixed query panels. It measures a local HTTP connection or an embedded
Rust ID query in a dedicated process. It leaves the engine defaults intact.

```mermaid
flowchart LR
  subgraph Before
    Q[Per-suite process] --> U[Uncontrolled page residency] --> W[Warm calls]
  end
  subgraph Controlled
    S[Same graph and boot] --> L[Mirrored build order]
    L --> F[Independent frame samples]
    L --> E[Evict only six disposable store files]
    E --> R[Read residency with mincore]
    R --> P[Fresh process and startup verification]
    P --> C[First single query]
    C --> H[Seven repeats in that process]
    C & H --> V[Typed validation]
    T[Separate embedded diagnostics] --> V
  end
```

## Experimental units and controls

* Build main V5, candidate V5, shared POS, adaptive frames and their
  combination, then reverse the full order. The graph, dictionary and
  expected input cardinality are fixed. The build command uses four
  workers, external sorting and a 256 MiB budget. Wall time, CPU time,
  maximum RSS, output file sizes, checksums and an allocation sample
  every 10 ms are recorded. Scratch is the observed high water of file
  blocks outside final store names. It can miss short peaks. Writes to
  a final file count as output even during construction. The source
  graph was just generated and hashed, so ingestion sees a warm input.
* Check all snapshots with the engine verifier. Require identical
  repeated files and byte-identical main and candidate V5 outputs.
  Rehash each queried base after use. Outside timing an independent
  decoder compares two adjacent frames at each of 64 stratified ranks
  in each of four orders against main. These samples complement whole
  file hashes and query checks. They do not prove global equivalence.
* For every panel, query and interface, rotate the starting arm then
  run the order and its reverse. Each of 476 fresh workers starts after
  Linux file-level eviction and measurement of page residency with
  `mincore`. The cold bucket includes only first requests with zero
  observed resident store pages **before worker startup**. Startup
  opens the base and checks cardinality, which can warm pages. The
  first request excludes startup. Preserve the remaining first requests
  as a separate residual bucket. CPU caches, the volume cache and
  executable pages are uncontrolled. No machine-wide cache is flushed.
* Run seven immediate repetitions in the same worker. Record every
  call, status, elapsed time, typed digest, response size, process RSS
  high water and cumulative physical reads. A failure, missing request,
  wrong answer or changed base prevents the completion seal. A failed
  job keeps the preceding rows and the work directory. The validator
  accepts complete runs only. No ratios replace missing data.
* Verify 3,808 timed calls and 80 independent embedded probes against
  both the generator's arithmetic and enumeration of typed graph
  bindings. Enumeration includes multiplicities and the ordered slice.
  A separate trace pass checks grouped-read byte limits, repeated-frame
  accounting and the bound on galloping search comparisons whenever
  those paths dispatch. It makes no assertion that an HTTP worker
  necessarily takes the same path as an instrumented embedded call.

The [fixed plan](../bench/vldb/packed_study/plan.py) contains the exact
switches and rosters. The joint panel crosses each candidate layout with
disabled and integrated execution. Integrated selects adaptive posting
layout, complete posting reuse, resident probes, adaptive BGP seeding,
pair order, hybrid filtering, adaptive multi filtering, scratch loans,
galloping search and grouped reads capped at twice requested bytes.
The V5 direct path is unavailable on V6 and externally referenced POS
frames. A layout interaction can therefore include fallback costs.

The posting panel separates decoded projection, direct streaming, reuse
and resident probes. The seed panel separates ordinary seeds, posting
reuse, adaptive seeds and pair order. In the seek panel a fixed stream
control precedes fence or feedback filtering, boundary carry, two cursor
policies and three byte budgets. Compare adjacent arms for incremental
effects. No single factor explains a joint-panel difference.

## Interpretation

HTTP latency includes transfer to the local client and draining all
response bytes. Embedded ID latency stops after consuming numeric
results. Both paths also retain client wall time including IPC and
output generation. Nearest-rank p50, p95 and p99 pool calls only within
an interface, panel, phase and arm. Serial rates divide calls by the
sum of measured intervals and exclude time between requests. They
cannot predict concurrent throughput. Quantiles have very few
independent observations, especially in the first-request bucket.

Each per-query ratio uses the median of the two pass medians divided
by the corresponding control statistic. A first-request comparison
requires both passes and both arms in the same residency bucket.
Within-worker repeats share a cache. No pass is an independent host
replicate. The figures apply to these selected shapes on a generated
graph. Billion-scale studies and comparisons against independent
systems need separate controls.

## Running the experiment

Use clean, different Linux checkouts in `BASE` and `CANDIDATE`, isolated
Cargo targets, Rust 1.100.0 and Python 3.11 or later. Use this revision's
driver from an otherwise idle host. Choose a fresh disposable path for
each run. Preserve failed output before retrying.

```sh
set -e
for tree in "$BASE" "$CANDIDATE"
do
  (
    cd "$tree"
    export CARGO_TARGET_DIR="$PWD/target"
    cargo build --locked --release --features server --bin triplelight --example embedded_bench
    cargo build --manifest-path bench/vldb/wdbench/Cargo.toml --locked --release --features spool --bins
  )
done
p=bench/vldb/packed_study
RAYON_NUM_THREADS=4 python3 -B "$p/compare.py" \
    "$BASE/target/release" "$CANDIDATE/target/release" work results \
    "$(git -C "$BASE" rev-parse HEAD)" "$(git -C "$CANDIDATE" rev-parse HEAD)"
python3 -B "$p/check_comparison.py" results > integrated.json
python3 -B -m unittest discover -s "$p"
```
