# Replaying the paired compressed-read study

The [primary protocol](packed-payload-protocol.md) and
[transfer](packed-payload-transfer.md) define the prospective controls.
The [paired measurements](packed-payload-evaluation.md) report every
route and the two failed call predictions.
The [model-only census](packed-payload-census.md) is a separate calculation.
The worker diagnostics run strictly serially. Every pair begins after
startup in a clean process, with an immediate second request and no
other query. Warm claims are conditional on that lifecycle.

## Rebuild

Use fresh checkouts and Darwin for the process meter. The checked-in
replay below works with standard-library Python on other hosts. The
instrumentation revision lives on `codex/vldb-edges-worker`. It contains
the production control diffs and a test-only overlay for the prior
OPTIONAL source and serial pool log. The caller uses the earlier
`codex/vldb-lease-preflight` fixture and process supervisor unchanged.

```sh
set -eu
repo=$PWD
root=$(mktemp -d)
loader=$root/loader
worker=$root/worker
source_dir=$root/fixture
git worktree add --detach "$root/load-src" 6970eab1b94a4c56be38da709698a2d6f0930c3f
git worktree add --detach "$source_dir" cf750de224ce0d6e8a247a8ba2ee5eea54ba96da
git worktree add --detach "$root/instrumented" d6920b4dbf7aa929c262112a81eac01c50e86b69
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RAYON_NUM_THREADS=1
export CARGO_TARGET_DIR=$root/target
mkdir "$loader" "$worker"
(
    cd "$root/load-src"
    cargo +1.100.0 build --locked --release --features server --bin triplelight
    cp "$CARGO_TARGET_DIR/release/triplelight" "$loader/"
    git rev-parse HEAD > "$loader/revision"
    cd "$loader"
    shasum -a 256 revision triplelight > checksums
)
(
    cd "$root/instrumented"
    cargo +1.100.0 build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml \
        --bin wdbench-ids --features runtime-probe
    cp "$CARGO_TARGET_DIR/release/wdbench-ids" "$worker/"
    git rev-parse HEAD > "$worker/revision"
    cd "$worker"
    shasum -a 256 revision wdbench-ids > checksums
)
p=$repo/bench/vldb/packed_study
for phase in primary transfer
do
    python3 -B "$p/role_payload_collect.py" "$phase" "$source_dir" "$loader" "$worker" "$root/$phase"
    python3 -B "$p/role_payload_archive.py" "$root/$phase" "$root/$phase.json.gz" "$root/$phase-host.json.gz"
    python3 -B "$p/role_payload_release.py" "$root/$phase.json.gz" \
        --host "$root/$phase-host.json.gz" > "$root/$phase-summary.json"
done
```

## Inspect the checked-in evidence

```sh
p=bench/vldb/packed_study
z=bench/results/vldb-packed-payload
for phase in primary transfer
do
    python3 -B "$p/role_payload_release.py" "$z/$phase.json.gz" --host "$z/$phase-host.json.gz" \
        > "$phase-summary.json"
    shasum -a 256 "$phase-summary.json"
done
python3 -B -m unittest discover -s "$p" -p 'test_role*.py'
```

Each first archive preserves the registered schedule, exact six-file
fingerprints, executable digests, effective flags and both requests of
every pair. Public fields include nine physical slots, planner decisions,
per-order reservation transitions, reused boundaries, masks, decoded rows,
typed answers and query accounting. Paths, configuration secrets, query
text and absolute host identifiers are excluded. Failure statuses survive
even if there is no answer. The separate host file binds to the primary
record by schedule and canonical logical digest. It retains the raw
supervised process endpoints and samples.

`role_payload_release.py` rechecks identity, query hashes and answer bags,
then rebuilds per-order balances from independent dense span sizes and
role extents. The checker follows each posting across requests and
compares the vector of balances at each emitted root. It tests
every compatible assignment of reused first and last blocks against
anonymous physical extents. It flags mismatches against the frozen
forecasts separately from integrity or answer failures. Signed per-case
changes are always relative to the same-cache, same-repetition cursor.

## Boundaries of the counters

* Physical reads and bytes are deltas around `query_with`, including
  planning and excluding result serialization. Partial system reads can
  increase call counts. Warm-up opens the snapshot and checks its
  cardinality before measuring. No result is a hardware or device-byte
  benchmark.
* The process meter brackets the whole pipe exchange and includes result
  serialization, tracing and supervision effects on the worker. It reports
  CPU, disk and page-in deltas separately. RSS and footprint samples at
  exchange endpoints and during active polling bound sampled values only.
  Host activity and startup effects prevent timing claims.
* Peak shared balances and the query memory reservation are different
  ledgers. Their sum with all active pool directories is a conservative
  accounting envelope. It excludes the decoded cache, general allocator
  overhead, unrelated process state and stack usage. A sum of callback
  observations counts retained credit repeatedly. It has no implication
  for allocation traffic.
* This diagnostic observes embedded ID execution only. It adds neither
  HTTP measurements nor a billion-row generalization. Clean probes,
  correct answers and gate-specific improvements do not authorize
  changing defaults.
