# Fresh weighted projection campaign

Start in the parent `source` directory. Complete the [graph export and independent Jena check](../README.md) in the same Bash session. The commands below assume `work` is an absolute, private directory containing `data` and `jena`. Build and load before reserving the machine. Fresh acquisition requires macOS or Linux, CPython 3.12 and local loopback. The historical build used Rust and Cargo 1.100.0 on macOS ARM64. Treat changes of host, toolchain or store as separate experiments.

## Treatments

The two APIs use the same binary pair and the following settings. Only the diagnostic gate enables traces. Each process has its own store copy, one caller, one requested Rayon thread, a 128 MiB cache setting, `TL_BRIDGE=bits-few` and `TL_ORDERED_PROJECT=1`.

| Arm | TL_GROUP_PROJECT | Action |
|---|---|---|
| F | 1 | Visit each product and pack consecutive equal keys |
| T | weighted | Append one counted tuple when both bags have constant complete keys |
| X | observed | Stream on admission and use ordinary fallback on decline |
| Z | guarded | Stream on admission and repack retained hits on an eligible decline |
| S | 1 | Repeat F in an independent process |

S and F have identical selector values. Their numeric directories, ports and positions can differ. The analyst sees the assignments. Keep both controls. For the singletons T cannot remove tuple pushes. The 129-occurrence case tests capacity separately from order.

## Prepare the source and binary pair

Use a full local clone containing #784 and an offline Rust toolchain with all locked dependencies available. The [patch](../weighted.patch.gz) expands to 67,088 bytes, SHA-256 `0a251f76d906c093344a575e3f0725141977ccacab80c4f2cc5a499dbbc5f62e`. These commands apply it only to an isolated clone. Keep the original benchmark framing files unchanged. A source fingerprint and [revision ledger](../history/revision.tsv) separate the measured release from the failed structure check.

```bash
set -euo pipefail
umask 077
py=(python3.12 -IBS -Werror)
repo=$(git rev-parse --show-toplevel)
tree="$work/tree"
release="$work/target/release"
export WEIGHT_TREE="$tree" WEIGHT_TARGET="$work/target"

capture_weighted_order() {
    local stem=$1 rc=0
    shift
    test ! -e "$stem.out" && test ! -e "$stem.err" && test ! -e "$stem.rc" || return 1
    "$@" > "$stem.out" 2> "$stem.err" || rc=$?
    printf '%s\n' "$rc" > "$stem.rc"
    return "$rc"
}

git clone --local --no-checkout "$repo" "$tree"
git -C "$tree" checkout --detach 4e5f3b3b7d0338440f83c8d9bd400ecc7e965207
gzip -dc weighted.patch.gz > "$work/weighted.patch"
git -C "$tree" apply --index "$work/weighted.patch"
test "$(git -C "$tree" write-tree)" = 9c1ae16f4be014991492659d9481fbaf7c0956f4
capture_weighted_order "$work/before" "${py[@]}" driver/driver.py fingerprint "$tree"
WEIGHT_SOURCE=$(cat "$work/before.out")
export WEIGHT_SOURCE
cat > "$work/build.sh" <<'BUILD'
set -euo pipefail
cd "$WEIGHT_TREE"
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTC_WRAPPER
CARGO_TARGET_DIR="$WEIGHT_TARGET" CARGO_BUILD_JOBS=3 CARGO_NET_OFFLINE=true \
CARGO_INCREMENTAL=0 RUST_TEST_THREADS=2 RAYON_NUM_THREADS=1 \
CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0 \
cargo +1.100.0 build --release --locked --features server \
    --bin triplelight --example embedded_bench
BUILD
WEIGHT_BUILD=$(cat "$work/build.sh")
export WEIGHT_BUILD
capture_weighted_order "$work/rust" rustc +1.100.0 -Vv
capture_weighted_order "$work/cargo" cargo +1.100.0 -V
capture_weighted_order "$work/build" bash "$work/build.sh"
capture_weighted_order "$work/after" "${py[@]}" driver/driver.py fingerprint "$tree"
cmp "$work/before.out" "$work/after.out"
```

The fingerprint `d50d6dbe60138a683aa094c9d18c912db45c33bc0508e15cb09034f69f550da7` covers 612 files including the lockfile, manifests, source, vendor dependencies, examples and timing helper. Registration verifies that fingerprint again. Rebuilt executable bytes can vary. Record the local hashes, compiler versions and build log. A fingerprint cannot prove that a binary came from that source.

## Load once

```bash
capture_weighted_order "$work/load" env -i PATH=/usr/bin:/bin LANG=C RAYON_NUM_THREADS=1 \
    "$release/triplelight" build-disk "$work/data/graph.nt" "$work/store" \
    --orders=4 --build-external --parallel-load=1
capture_weighted_order "$work/verify" env -i PATH=/usr/bin:/bin LANG=C RAYON_NUM_THREADS=1 \
    "$release/triplelight" verify "$work/store"
```

The diagnostic gate exports all 73,976 triples and compares them with the generated graph. The report checks `same_store_bytes` against [all six snapshot files](../store.sha256). Byte changes may affect physical run order. Keep the snapshot fixed during one campaign.

## Register, diagnose, time and grade

Reserve one boot and an exclusive interval with more than 1.5 billion free bytes throughout. The lock serializes runs of this copy of the driver. Set `WEIGHT_UNTIL` to the Unix deadline in seconds. The example allows thirty minutes. Each dispatch checks remaining time, disk space and boot identity. A worker alarm is bounded by 90 seconds and the remaining budget. The HTTP readiness and socket timeouts are each 20 seconds.

```bash
export WEIGHT_UNTIL=$(( $(date +%s) + 1800 ))
capture_weighted_order "$work/register" "${py[@]}" driver/driver.py register \
    "$work" "$tree" "$release" "$work/build.err"
WEIGHT_PLAN=$(cat "$work/register.out")
export WEIGHT_PLAN
capture_weighted_order "$work/gate" "${py[@]}" driver/driver.py diagnostic "$work"
WEIGHT_GATE=$(cat "$work/gate.out")
export WEIGHT_GATE
capture_weighted_order "$work/check" "${py[@]}" driver/receipts.py check "$work"
capture_weighted_order "$work/timing" "${py[@]}" driver/driver.py timed "$work"
WEIGHT_TIMED=$(cat "$work/timing.out")
export WEIGHT_TIMED
capture_weighted_order "$work/results" "${py[@]}" driver/receipts.py grade "$work" "$work/report"
capture_weighted_order "$work/normalize" "${py[@]}" normalize.py "$work" "$work/normalized"
capture_weighted_order "$work/recheck" "${py[@]}" verify.py \
    --measurements "$work/normalized" --effects "$work/effects.tsv"
```

Each sealed phase prints its index SHA-256. Keep those values separately. The private capture contains identifiers, paths, binaries, logs and Jena responses. A local hash detects drift and does not independently authenticate a rewritten history.

Any failed phase disqualifies timing conclusions. Preserve rejected bodies, logs, partial files and missing slots. The following command lists every assignment, including unlaunched workers. Keep its output private. Inspect each phase’s `errors.json`. A repeat needs a new campaign directory and a documented reason.

```bash
python3.12 -IBS -Werror driver/receipts.py failures "$work"
```

To regrade a completed run, restore `WEIGHT_PLAN`, `WEIGHT_GATE` and `WEIGHT_TIMED` from the original receipts. Pass a fresh report directory to `driver/receipts.py grade`. [normalize.py](../normalize.py) independently rereads the private phases with the same admission checks and produces the five public TSV files. It recomputes all twelve summary table hashes. The historical admission record includes manually recorded boundary observations that a fresh export cannot reconstruct. Keep the original capture and its report, including all losses.

## Assignment and clocks

- Diagnostics run ten fresh workers and 240 calls. Every request must pass twice under every arm and API with the correct ordered body, transport or row count, and complete counter sequence. Z must match X’s direct counters or T’s weighted recovery counters. Runs and passes may depend on physical order. Only traced calls establish the observed routes.
- The timed phase runs 60 blocks of ten workers, 14,400 calls in total. Thirty adjacent mirror pairs cross five Williams arm shifts with six opposing request rows. Adjacent blocks reverse both orders and retain the same API lead. HTTP reverses the embedded arm order. Both APIs use the same request order per block. The two passes share one process. There is no OS cache flush.
- The Rust clock covers `query_ids` through complete traversal. Export follows, with destruction timed separately. HTTP covers a fresh loopback connection per pre-encoded POST through the full body read. Validation follows both clocks. Worker wall time includes launch, readiness, both passes, export or inter-call HTTP work and exit. It excludes store copying and post-exit native receipt processing. Child peak RSS spans both passes. Linux KiB are converted to bytes.
- The [intent](intent.json) separates cohort, API and pass. Compute one ratio of six-request query-time sums per block before taking the geometric mean of 60 paired ratios. Values below one favor the numerator. T/F tests weighting, Z/T tests the incremental guard and Z/X tests the change in recovery. Z/F and X/F put fallback costs in context. S/F measures variation between identical settings. Show T/S, T/X, X/S and Z/S as well.
- The [reducer](scores.py) retains all requests, ties, losses, launch-order and API-lead splits. It computes ratios with exact products and rounds geometric means to six places, ties to even. Latency tails use nearest ranks. Serial throughput uses query time. Worker throughput includes setup and teardown. Mirrored blocks and passes share conditions. Control spread is descriptive and sets no significance threshold.

The public intent replaces the internal study and source labels. The public driver binds the portable kit in place of local acquisition paths. The score rules, seven fixture dependencies, 610 assignments, original body commitments and registered comparisons were preserved.
