# Fresh observed-order measurements

Start in the parent `source` directory after the [graph export and strict Jena check](../README.md). Reuse `work`, `work/data` and `work/jena`. Run the shell blocks below in one Bash session. Separate the build, load and tests from the exclusive measurement interval. The reference used macOS on ARM64, CPython 3.12, Rust 1.100.0 and Cargo 1.100.0. The portable driver also handles Linux. Different hosts, compilers, stores and builds require separate interpretation.

## Treatments

Each worker uses one fresh process, a disposable store copy, the same release binaries, `TL_BRIDGE=bits-few`, `TL_ORDERED_PROJECT=1`, one requested Rayon thread, a 128 MiB cache setting and one caller.

| Arm | TL_GROUP_PROJECT | Role |
|---|---|---|
| F | 1 | Direct grouped producer with packed sorting |
| V | visible | Admit hidden differences when the relevant visible inner terms agree |
| X | observed | Also test the order on actual hits in the alternating layout |
| S | visible | Repeat V as a sham to quantify same-code variation |

S and V have identical engine environments, requests and command forms within an API and block. Their paths, ports and launch positions vary. The analyst can see the assignments. Preserve both controls. A declined grouped route discards its speculative work and proceeds through the ordinary join and ordering machinery. A speedup over V can reflect avoided fallback. X/F compares X with the direct packed alternative.

## Prepare the source and binary pair

The [exact patch](../observed.patch.gz) decompresses to 41,069 bytes. Its SHA-256 is `2dee0fdde2709886577cd6477e305b4e758c5dc3994dc7f8e29d4b2ce9d33f0c`. The two unchanged native framing files come from #783. Use a full clone with the published base and a provisioned Rust 1.100.0 toolchain with the locked dependencies available offline. The script creates an isolated source checkout under `work`. Set `work` to an absolute path.

```bash
set -euo pipefail
umask 077
py=(python3.12 -IBS -Werror)
repo=$(git rev-parse --show-toplevel)
tree="$work/tree"
release="$work/target/release"
export OBS_TREE="$tree" OBS_TARGET="$work/target"

capture_observed_order() {
    local stem=$1 rc=0
    shift
    test ! -e "$stem.out" && test ! -e "$stem.err" && test ! -e "$stem.rc" || return 1
    "$@" > "$stem.out" 2> "$stem.err" || rc=$?
    printf '%s\n' "$rc" > "$stem.rc"
    return "$rc"
}

git clone --local --no-checkout "$repo" "$tree"
git -C "$tree" checkout --detach 799baa1f914c002aadba277f1fc5f6147225a443
gzip -dc observed.patch.gz > "$work/observed.patch"
git -C "$tree" apply --index "$work/observed.patch"
test "$(git -C "$tree" write-tree)" = cf2f94d056bd111822b0c6dad4ea3d58b6d22c81
capture_observed_order "$work/before" "${py[@]}" driver/driver.py fingerprint "$tree"
OBS_SOURCE=$(cat "$work/before.out")
export OBS_SOURCE
cat > "$work/build.sh" <<'BUILD'
set -euo pipefail
cd "$OBS_TREE"
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTC_WRAPPER
CARGO_TARGET_DIR="$OBS_TARGET" CARGO_BUILD_JOBS=3 CARGO_NET_OFFLINE=true \
CARGO_INCREMENTAL=0 RUST_TEST_THREADS=2 RAYON_NUM_THREADS=1 \
CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0 \
cargo +1.100.0 build --release --locked --features server \
    --bin triplelight --example embedded_bench
BUILD
OBS_BUILD=$(cat "$work/build.sh")
export OBS_BUILD
capture_observed_order "$work/rust" rustc +1.100.0 -Vv
capture_observed_order "$work/cargo" cargo +1.100.0 -V
capture_observed_order "$work/build" bash "$work/build.sh"
capture_observed_order "$work/after" "${py[@]}" driver/driver.py fingerprint "$tree"
cmp "$work/before.out" "$work/after.out"
```

The fingerprint covers the lockfile and manifests, `src`, `crates`, `vendor`, `examples`, the benchmark timing source and present project configuration files. The recorded digest is `60542cf870fb2df9d37ded814d52d1f1dc507691899dab1941345edcbb778e3d`. Registration verifies it again and archives the input files. Executable bytes can vary by toolchain. The historical SHA-256 values are `8e16fdaa7ae94d39e7906c8bd6ed6d11e9c6ef654871afcb18a3b89bdc6ce26c` for the CLI and `75065875ee3e9f93ed3913b2142f7390aac409ec4ea6a2e796587e055eb649d1` for the embedded example.

## Load once

```bash
capture_observed_order "$work/load" env -i PATH=/usr/bin:/bin LANG=C RAYON_NUM_THREADS=1 \
    "$release/triplelight" build-disk "$work/data/graph.nt" "$work/store" \
    --orders=4 --build-external --parallel-load=1
capture_observed_order "$work/verify" env -i PATH=/usr/bin:/bin LANG=C RAYON_NUM_THREADS=1 \
    "$release/triplelight" verify "$work/store"
```

Registration binds all six snapshot files. The diagnostic phase compares a full unordered graph export with the generated graph before assigning any worker. The final summary reports `same_store_bytes` against [the historical hashes](../store.sha256). A different snapshot may change physical run counts even when all graph and answer checks pass. Keep store bytes fixed within a campaign.

## Register, diagnose, time and grade

Use an isolated machine on one boot with at least 1.5 billion free bytes throughout. The lock serializes this driver copy only. Set `OBS_UNTIL` to the absolute end of the reserved interval in Unix seconds. The example reserves fifteen minutes. Each dispatch checks the boot, deadline and disk space. A worker alarm is bounded by 90 seconds and the remaining budget. HTTP readiness and socket timeouts are 20 seconds.

```bash
export OBS_UNTIL=$(( $(date +%s) + 900 ))
capture_observed_order "$work/register" "${py[@]}" driver/driver.py register \
    "$work" "$tree" "$release" "$work/build.err"
OBS_PLAN=$(cat "$work/register.out")
export OBS_PLAN
capture_observed_order "$work/gate" "${py[@]}" driver/driver.py diagnostic "$work"
OBS_GATE=$(cat "$work/gate.out")
export OBS_GATE
capture_observed_order "$work/check" "${py[@]}" driver/receipts.py check "$work"
capture_observed_order "$work/timing" "${py[@]}" driver/driver.py timed "$work"
OBS_TIMED=$(cat "$work/timing.out")
export OBS_TIMED
capture_observed_order "$work/results" "${py[@]}" driver/receipts.py grade "$work" "$work/report"
```

Each phase prints the SHA-256 of its index. Retain these values separately along with the command exits and logs. The fresh run includes local source, paths, host receipts, binaries, build logs, identifiers and Jena responses. Keep the run private. Local hashes detect accidental drift. They cannot independently authenticate a rewritten run.

A failed gate or phase invalidates timing claims. Keep failed calls, mismatched bodies, log fragments, missing assignments and unlaunched workers. Inspect `errors.json` and use the command below on an incomplete run. Never restart inside an existing phase. Any repeat needs a fresh registration and a documented reason.

```bash
python3.12 -IBS -Werror driver/receipts.py failures "$work"
```

For repeat grading of an admitted run, restore the exported `OBS_PLAN`, `OBS_GATE` and `OBS_TIMED` digests from the original records. Call `driver/receipts.py grade` with the same run root and a new output directory.

## Schedule and interpretation

- Diagnostics use 16 workers. For each API and arm, one process runs the 29 unpaged requests twice. Another runs the seven pagination controls twice. All 576 ordered answers and marker chains must pass. Only these workers enable traces. Successful diagnostics do not establish the actual routes of timed calls.
- Timing uses 24 blocks of eight workers. Each worker runs six requests twice for 2,304 timed calls. Every combination of a four-arm Williams row and a six-request Williams row occurs once per API. Adjacent blocks reverse both rows. HTTP reverses the embedded arm order in each block and shares its request order. Each API leads half the blocks. The two passes share a process. There is no OS cache flush.
- The embedded clock covers Rust `query_ids` through complete traversal. File export follows. A separate timer covers destruction. HTTP starts before opening a fresh loopback connection for a pre-encoded POST and stops after reading the body. Worker wall time covers launch, readiness, both passes and exit. It excludes store copying and native receipt processing. HTTP client work between requests is included. Peak RSS from `wait4` spans both passes. The driver normalizes Darwin bytes and Linux KiB to bytes.
- The [registered analysis](intent.json) uses X/V over the three legal cases as primary. Show X/F, X/S and S/V alongside it. Sum query nanoseconds in each arm and block before dividing. Report the geometric mean of 24 paired ratios separately for each API and pass. Below one favors the numerator. The [score reducer](scores.py) retains every request, loss, block, profile interaction, mirrored pair, launch-order split and nearest-rank latency tail. A short series can have p99 equal to its maximum. Serial query throughput excludes orchestration. Worker throughput includes startup and teardown.
- The legal and late cases preserve projected bags and the number of distinct full keys, but the actual keys and F scatter work change. See [paired evidence](../PROOF.md). Reversals and passes are correlated. The six timed cases cannot estimate natural workload prevalence or support a default change.

The public intent replaces internal study and source labels. The original case bytes, schedule, API separation and scoring rules remain unchanged. The portable ledger records the public kit and checks the measured source digest. The offline test blocks child processes and sockets, uses synthetic clocks, verifies all 208 assignments and rejects altered answers, traces, timing receipts and phase pins.
