# Measure typed value IDs in HTTP and embedded Rust

The driver collects build, verification, startup and query costs for the
[eight fixed workloads](SOURCES.md). The local [campaign and failure
ledger](../../results/value-ids-local-01/README.md) replays offline.
These workloads exercise specific query shapes. They do not estimate a
production request mix.

## Reproduce the source-order comparison

Use Python 3.12+ on macOS or Linux, Bash, and Rust 1.100.0. Prepare all
eight graphs and Jena answers in the same absolute `DATA` directory as
described in [SOURCES.md](SOURCES.md). Keep `WORK` private and outside the
repository. It needs room for release builds, the largest store, its
temporary copy and result files. Pick a new directory for each attempt.
Do not run other builds or data processing on the measured host.

From the repository root, set `HEAD_REV` to the full candidate revision to
measure. For the opt-in comparison, select a revision containing the
source-order implementation in [#693](https://github.com/odysa/triplelight/pull/693).
The archived campaign records the actual development revisions and binary
hashes. An experiment on a different revision needs its own label.

```bash
set -euo pipefail
umask 077
: "${WORK:?}" "${DATA:?}" "${HEAD_REV:?}"
base=e7110ab72614d89283e0318f4a3519232be670b6
head=$(git rev-parse --verify "$HEAD_REV^{commit}")
mkdir "$WORK/run"
out="$WORK/run"
for rev in "$base" "$head"; do
  git worktree add --detach "$out/src-$rev" "$rev"
  (
    cd "$out/src-$rev"
    CARGO_TARGET_DIR="$out/$rev" cargo +1.100.0 build --release --locked \
      --features server --bin triplelight --example embedded_bench
  )
done
study=bench/vldb/value_study
receipts=()
for suite in bsbm bi11 bsbm-pc28500 bsbm100m lubm100 watdiv-sf100 watdiv lubm; do
  arms=(main)
  case "$suite" in
    bsbm) arms+=(plain) ;;
    bi11) arms+=(stratified-inline) ;;
  esac
  arms+=(stratified-source)
  python3 -B "$study/run.py" "$suite" "$out/$suite" --data "$DATA" \
    --base "$base" --main "$out/$base/release" \
    --head "$head" --candidate "$out/$head/release" --arms "${arms[@]}"
  python3 -B "$study/audit.py" "$out/$suite" --pack "$out/$suite.json.gz"
  receipts+=("$out/$suite.json.gz")
done
python3 -B "$study/register.py" "$out/tables" rerun timing \
  --control main --eight "${receipts[@]}"
python3 -B "$study/report.py" "$out/tables" --eight rerun
```

A valid receipt can include wrong answers, timeouts and other failures.
Inspect the outcome totals. The audit rejects contradictory evidence,
including a success label on a different RDF signature. It cannot prove
which executable produced a private answer. Keep the original directories
and commit hashes. A new generator variant, Jena version or query text
needs a separate registration.

## What each measurement includes

* Only `main` runs the control binary. `plain` uses the candidate with both
  experiments off. `stratified-inline` requests `TL_VALUE_IDS=1` and
  `TL_ADAPTIVE=stratified`. `stratified-source` requests the same layout
  with `TL_VALUE_IDS=source`, including a directory of first-use positions
  for IRIs. A switch authorizes an encoding. Some blocks may keep
  the previous representation.
* Each arm performs a new external build, four orders, four threads and a
  4,096 MiB build setting. The next trial reverses the arm order. Verification
  precedes query execution. The immutable base includes all index files,
  dictionary, manifest and any value directory. The table also reports
  base plus observed side files. Use distinct triples for store density
  and triples/s. Input lines/s counts duplicates. Build RSS is the maximum
  child high-water mark. Scratch is a lower bound from 50 ms polling of
  visible files with a dot-prefixed component under the build directory.
* The HTTP timer starts before a local request and stops when the response
  body has been read. It includes transport and server serialization.
  For each Rust interface a new process opens a private copy of the base.
  The [embedded client](../../../examples/embedded_bench.rs) times a query
  and visits every result row, with either owned terms or IDs. Result
  serialization, checking and destruction are outside that timer.
  HTTP RSS samples and native process high-water marks are different
  measurements. The 6,144 MiB cache setting is not a process memory cap.
* The timing schedule uses two passes in a fixed query order, with three
  consecutive calls per query in each pass. Each pass reuses the process.
  The first call for each query may benefit from earlier queries and
  previous file access. No OS cache eviction takes place. The second call
  is warmup. All six calls count for correctness. Calls three to six are
  the warm phase. Fast repeated calls can be sensitive to process state.
* Each typed comparison retains duplicate rows. An ordered reference also
  requires row order. A datatyped literal must match in spelling and type.
  The optional [binary32 diagnostic](float_audit.py) checks a generated
  arithmetic sequence separately. It cannot turn a strict failure into a
  pass. A hash disagreement requires inspection of the private answers.
* The service rate is the number of verified calls divided by their
  summed time. It is a serial rate with verification and driver overhead
  outside the interval. It is not a concurrent throughput test. Run
  admission failures remain in the scheduled denominator. Percentiles use
  nearest rank over passing requests. The paired table drops a query
  from both sides of a phase on any missing or wrong call in that phase.
  Never compare independently filtered rates to infer a speedup.
