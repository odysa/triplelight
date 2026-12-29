# Repeating the band comparison

Use Bash from the parent `source` directory in a full local clone. The historical campaign ran on macOS ARM64 with CPython 3.12 and Rust 1.100.0. Fresh acquisition supports macOS and Linux with CPython 3.12, loopback networking and all locked Rust dependencies already available offline. Preserve environment differences in any report. Keep the working directory outside the source tree.

## Prepare the exact shared inputs

Provide `JAVA_HOME` for JDK 21 and `LIB` for the [39 pinned jars](../../../ordered-groups-05/guarded/source/arq-classpath.sha256) in one directory or the documented Maven layout. The guarded fixture supplies the strict ARQ 5.4.0 replay. The study reused that exact graph, answer and snapshot inventory. Registration checks the combined hash `9eb6b37d0c5b4d2186213bcd5b518b2b84371191044dd53543be2fce210655b9`. A graph-equivalent store with different bytes requires a separately identified experiment.

```bash
set -euo pipefail
umask 077
py=(python3.12 -IBS -Werror)
repo=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
printf 'Private campaign directory %s\n' "$work"
guard=$(cd ../../ordered-groups-05/guarded/source && pwd -P)
export BAND_GUARDED="$guard"
capture_band_order() {
    local stem=$1 rc=0
    shift
    test ! -e "$stem.out" && test ! -e "$stem.err" && test ! -e "$stem.rc" || return 1
    "$@" > "$stem.out" 2> "$stem.err" || rc=$?
    printf '%s\n' "$rc" > "$stem.rc"
    return "$rc"
}

capture_band_order "$work/source" "${py[@]}" verify.py --repository "$repo" --out "$work/data"
cp_arq=$("${py[@]}" "$guard/verify.py" --classpath "$LIB")
capture_band_order "$work/jena-replay" "$JAVA_HOME/bin/java" -XX:ActiveProcessorCount=1 -Xmx1g \
    -cp "$cp_arq" "$guard/WeightedReplay.java" "$work/data" "$work/jena"
capture_band_order "$work/jena-check" "${py[@]}" "$guard/grade.py" --data "$work/data" --jena "$work/jena"
```

## Build exactly one revision

```bash
tree="$work/tree"
release="$work/target/release"
export BAND_TREE="$tree" BAND_TARGET="$work/target"
git clone --local --no-checkout "$repo" "$tree"
git -C "$tree" checkout --detach f81b2a0388d8c4965bda80ebb66141f4fbb8d17a
gzip -dc bands.patch.gz > "$work/bands.patch"
git -C "$tree" apply --index "$work/bands.patch"
test "$(git -C "$tree" write-tree)" = 5fd19d11f55a9dfdaaf3664d939852829b8bbb7e
capture_band_order "$work/before" "${py[@]}" driver/driver.py fingerprint "$tree"
BAND_SOURCE=$(cat "$work/before.out")
export BAND_SOURCE
cat > "$work/build.sh" <<'BUILD'
set -euo pipefail
cd "$BAND_TREE"
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTC_WRAPPER
CARGO_TARGET_DIR="$BAND_TARGET" CARGO_BUILD_JOBS=3 CARGO_NET_OFFLINE=true \
CARGO_INCREMENTAL=0 RUST_TEST_THREADS=2 RAYON_NUM_THREADS=1 \
CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0 \
cargo +1.100.0 build --release --locked --features server \
    --bin triplelight --example embedded_bench
BUILD
BAND_BUILD=$(cat "$work/build.sh")
export BAND_BUILD
capture_band_order "$work/rust" rustc +1.100.0 -Vv
capture_band_order "$work/cargo" cargo +1.100.0 -V
capture_band_order "$work/build" bash "$work/build.sh"
capture_band_order "$work/after" "${py[@]}" driver/driver.py fingerprint "$tree"
cmp "$work/before.out" "$work/after.out"
```

The fingerprint `820985381ec4b28083853dfeb2c59b39c21542928d1bdb21955c075c3b27426f` covers 612 files including the lockfile, manifests, source, vendor dependencies, examples and timing helper. Registration verifies that fingerprint again. Rebuilt executable bytes can vary. Record the local hashes, compiler versions and build log. A fingerprint cannot prove that a binary came from that source.

## Load once

```bash
capture_band_order "$work/load" env -i PATH=/usr/bin:/bin LANG=C RAYON_NUM_THREADS=1 \
    "$release/triplelight" build-disk "$work/data/graph.nt" "$work/store" \
    --orders=4 --build-external --parallel-load=1
capture_band_order "$work/verify" env -i PATH=/usr/bin:/bin LANG=C RAYON_NUM_THREADS=1 \
    "$release/triplelight" verify "$work/store"
```

The diagnostic gate exports all 73,976 triples and compares them with the generated graph. Registration requires the [six exact store hashes](../../../ordered-groups-05/guarded/source/store.sha256). Physical order may affect work. Keep a differing load as a failed replication.

## Register, diagnose, time and grade

Reserve one boot and an exclusive interval with more than 1.5 billion free bytes throughout. The lock serializes runs of this copy of the driver. Set `BAND_UNTIL` to the Unix deadline in seconds. The example allows thirty minutes. Each dispatch checks remaining time, disk space and boot identity. A worker alarm is bounded by 90 seconds and the remaining budget. The HTTP readiness and socket timeouts are each 20 seconds.

```bash
export BAND_UNTIL=$(( $(date +%s) + 1800 ))
capture_band_order "$work/register" "${py[@]}" driver/driver.py register \
    "$work" "$tree" "$release" "$work/build.err"
BAND_PLAN=$(cat "$work/register.out")
export BAND_PLAN
capture_band_order "$work/gate" "${py[@]}" driver/driver.py diagnostic "$work"
BAND_GATE=$(cat "$work/gate.out")
export BAND_GATE
capture_band_order "$work/check" "${py[@]}" driver/receipts.py check "$work"
capture_band_order "$work/timing" "${py[@]}" driver/driver.py timed "$work"
BAND_TIMED=$(cat "$work/timing.out")
export BAND_TIMED
capture_band_order "$work/results" "${py[@]}" driver/receipts.py grade "$work" "$work/report"
capture_band_order "$work/export" "${py[@]}" normalize.py "$work" "$work/normalized"
capture_band_order "$work/replay" "${py[@]}" verify.py --measurements "$work/normalized"
```

Keep `BAND_PLAN`, `BAND_GATE` and `BAND_TIMED` outside the capture. The driver retains errors, rejected bytes, missing assignments and partial files. Any failed phase disqualifies the run. Store unsuccessful attempts intact. A repeat uses a fresh directory and an explicit reason.

```bash
python3.12 -IBS -Werror driver/receipts.py failures "$work"
```

For a completed run, restore the three hashes and repeat `driver/receipts.py grade` into a new directory. The original capture contains sensitive machine and process information. The [normalizer](../normalize.py) exports five TSVs without it. Keep the historical admissions separate from fresh exports.

## Read the assignments before dispatch

All selectors use `TL_BRIDGE=bits-few`, `TL_ORDERED_PROJECT=1`, a 128 MiB cache setting, one caller, one requested Rayon thread and a private copy of one frozen store. Only the diagnostic gate enables tracing.

| Arm | TL_GROUP_PROJECT | Work |
| --- | --- | --- |
| T | weighted | Append counted complete keys on uniform hits |
| Z | guarded | Test order, stream or recover by weighted packing |
| B | banded | Comparison order the factors and stably partition tied prefixes |
| D | binned | Use stable dense scatter when eligible, otherwise comparison order |
| S | weighted | Repeat T in a separate process with the same settings |

Each API runs five gate workers and 300 timed workers. The gate requires 240 correct answers and route evidence. D must report 2,116 bins for stride and 1,849 for fringe, zero for seven comparison controls, and a packed recovery on the 129-position case. These account for 16 scatter, 28 comparison and four recovery calls. The two partition methods must agree on run and mixed counts. Timed workers must match every ordered body hash and length with no tracked trace markers.

Each of 60 blocks runs both APIs. Order reverses between APIs and within adjacent mirror pairs. Thirty pairs cross five arm shifts with six opposing query rows. The [balance checker](balance.py) verifies every arm-position and request-position combination once per API. Each worker executes all twelve requests twice. OS pages remain resident when available. First use can have warm pages.

The embedded Rust clock covers `query_ids` through traversal. Export occurs afterwards with a separate destruction clock. HTTP covers a fresh loopback connection per prepared POST through the body read. Validation follows. Worker time and peak RSS span both passes. Worker time includes launch, statistics, exports or inter-call work and exit. Copying the store and processing native receipts after exit fall outside this interval.

The [original scoring code](scores.py) computes B/T on the two nonuniform crossings and D/B on all four scatter requests. Include B/Z on the first slice, D/T on the second, S/T on both and all ten registered pair orientations. Keep both weighted denominators. The geometric mean uses paired block sums, exact products and ties-to-even rounding to six decimals. A ratio below one favors the numerator. Latency quantiles use nearest ranks. Keep API, sweep and cohort separate. The passes and mirrored blocks share conditions. Control spread is descriptive.

The public driver changes internal location labels and registration paths, adds Linux RSS conversion and shares record validation with the public replay. The [intent](intent.json) retains the original arms, gates, contrasts, schedules, clocks and failures. The [ledger](../history/receipts.json) identifies the original private driver files. The portable replay uses its own manifest.
