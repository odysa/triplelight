# Repeating the tied-key experiments

Use this driver for **new measurements**. To check the recorded measurements
without building TripleLight, use the [archived evidence](../README.md).
The [answer kit](../answers/README.md) independently verifies both graphs
and all 54 ordered results.

## What changes

Each study uses one build and four settings of `TL_GROUP_PROJECT`. Each
campaign is a complete comparison. The second campaign repeats the first
on the same requests. Keep the four reports separate.

| Arm | Setting | Treatment |
| --- | --- | --- |
| W | unset | Expand the matches and sort packed keys |
| F | `1` | Encode groups before sorting packed keys |
| M | `mask` | Stream a tied prefix when the full outer keys and masks agree |
| U | `counts` | Count a mixed run by inner position when full outer keys agree |
| V | `visible` | Also admit hidden outer differences when every affected inner block projects to one value |

| Campaigns | Arms | Primary comparison on the large graph |
| --- | --- | --- |
| [count-a and count-b](count.json) | W F M U | U/M on the four grouped synthetic cases with mixed masks |
| [visible-a and visible-b](visible.json) | V F M U | V/U on all eight blocked synthetic cases |

The grouped and blocked forms of each request return the same ordered
bytes. Inserting a hidden outer field after the inner key makes M and U
decline the blocked form. V can pass this guard on the panel. A third,
resolved form places that field earlier and preserves the projected bag.
Changing the sort key can itself change the work. Compare the grouped and
blocked ratios in the direction specified for each study.

The V study targets requests already observed with W, F, M and U. Report
**V/F** on the primary cases, the full synthetic panel and the Cargo control
even if V loses. F is the simpler packed alternative. The two builds
provide no direct V/W comparison. These runs alone cannot justify a
default change.

## Schedule and clocks

- Each campaign starts with 16 diagnostic workers and 864 requests. Check
  both complete graph exports, independent ordered answers, row counts,
  transport receipts, marker sequences, declines and producer agreement.
  Compare each V trace with U on its matched support. For the blocked
  forms this is the grouped request with identical output. A trace
  establishes a route only on the traced call.
- Timing uses 128 new workers and 6,912 requests over eight blocks.
  Each worker runs 24 synthetic requests and three trailing Cargo controls
  and then repeats the same order. Both scales include the same Cargo
  subgraph. Hold request order and leading API fixed within each pair of
  blocks, then rotate the synthetic requests by six and Cargo by one.
- The starting ID rows for the four pairs are WFUM, FMWU, MUFW and UWMF.
  The V protocol retains the original template letter W. Its executable
  schedule uses VFUM, FMVU, MUFV and UVMF. Reverse each row in the second
  block of its pair. HTTP reverses the ID order in every timed block.
  Every arm occupies each position twice per scale and API, once for each
  leading API. The same balance holds for every directed neighbor pair.
- Use one caller, a fresh store copy per worker, one requested Rayon
  thread, a 128 MiB cache setting, `TL_BRIDGE=bits-few` and
  `TL_ORDERED_PROJECT=1`. Only diagnostic workers enable bridge and
  ordering traces. The two passes share a process. There is no OS cache
  flush, so earlier calls can warm later ones.

Rust times `query_ids` through complete traversal. File export follows
and destruction has its own clock. The supervisor checks the exports
after exit. HTTP starts before each new loopback connection for a
pre-encoded POST and stops when the body has been read. Validation follows.
Worker wall time covers launch, readiness, both passes and exit. It
excludes store copying and native receipt processing. HTTP wall time
includes client work between calls. Peak RSS from `wait4` covers both
passes. Darwin reports bytes. On Linux the driver converts KiB to bytes.

## Offline driver check

Run from this directory beside the other published files. Python 3.12 and
the standard library suffice. The test checks the file digests, compares
the schedule and worker settings with the archive checker, rebuilds both
panels, simulates all four campaigns and rejects altered evidence. It
forbids child processes and sockets. Its clocks and markers are synthetic.

```sh
python3.12 -IBS -Werror test_driver.py
```

## Prepare the two builds

Use Bash on one dedicated machine and one boot. The original acquisition
used macOS. The driver also supports Linux with a different host receipt.
Keep one shell for the following commands, starting at the root of the
checkout containing these scripts. Use a private temporary directory
outside the checkout. Keep the complete captures and build paths private.

Install Python 3.12, Rust 1.100.0, JDK 21 and Jena 5.4.0 first. Set
`JAVA_HOME`, `LIB` and `CP` using the [verified Jena classpath](../answers/README.md#jena-classpath).
Both historical commits and their locked Cargo dependencies must be
available locally. Each gzip file contains the complete diff against its
own base, with no timestamp or filename in the header. Apply each patch
once in its own clean source tree.

| Patch | SHA-256 of decompressed diff |
| --- | --- |
| [counts.patch.gz](counts.patch.gz) | `ab146241a100978a618fced036f99f8311f4f4660d5bb76da482e92f2f7d7fa8` |
| [visible.patch.gz](visible.patch.gz) | `66b7ddb9e35be25bfc40dbb1f6e74d36e90382cc409210e86ee424f3430e9f5a` |

```bash
set -euo pipefail
set -C
umask 077
driver="$PWD/bench/results/ordered-groups-04/driver"
answers="$driver/../answers"
controller=(python3.12 -IBS -Werror "$driver/driver.py")
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
printf 'Keep the complete folder %s\n' "$work"

capture_trial_log() {
    local file=$1 rc=0
    shift
    "$@" > "$file.out" 2> "$file.err" || rc=$?
    printf '%s\n' "$rc" > "$file.rc"
    return "$rc"
}

cat > "$work/build.sh" <<'BUILD'
set -euo pipefail
cd "$SRC"
unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTC_WRAPPER
CARGO_TARGET_DIR="$TARGET" CARGO_BUILD_JOBS=3 CARGO_NET_OFFLINE=true \
CARGO_INCREMENTAL=0 RUST_TEST_THREADS=2 RAYON_NUM_THREADS=1 \
CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0 \
cargo +1.100.0 build --release --locked --features server \
    --bin triplelight --example embedded_bench
BUILD
CT302_BUILD=$(cat "$work/build.sh")
export CT302_BUILD
for study in count visible; do
    case "$study" in
        count)
            commit=76f65594c748b46f2fdf55487949f77fc8361a87
            patch=counts.patch.gz
            ;;
        visible)
            commit=91c502c8e2642c21c49e9d14afc89ba291ed8dae
            patch=visible.patch.gz
            ;;
    esac
    build="$work/$study"
    export SRC="$build/src" TARGET="$build/target"
    mkdir "$build" "$SRC"
    git archive "$commit" | tar -x -C "$SRC"
    gzip -dc "$driver/$patch" > "$build/change.diff"
    (cd "$SRC" && capture_trial_log "$build/apply" git apply "$build/change.diff")
    capture_trial_log "$build/before" "${controller[@]}" "${study}-a" fingerprint "$SRC"
    capture_trial_log "$build/compile" bash "$work/build.sh"
    cat "$build/compile.out" "$build/compile.err" > "$build/build.log"
done
```

The driver checks the [source fingerprints](protocol.py) over 612 inputs
per study, including both measurement helpers. Registration repeats the
check, archives the selected inputs and build log, copies the binaries and
records their hashes. Keep compiler provenance separately. File hashes
alone cannot prove how the compiler was invoked.

## Build and verify the shared stores

Prepare the data, Jena responses and immutable snapshots once. All four
campaigns receive copies of these same inputs.

```bash
mkdir "$work/panel"
release="$work/count/target/release"
for scale in small large; do
    base="$work/panel/$scale"
    mkdir "$base"
    capture_trial_log "$base/generate" python3.12 -IBS -Werror "$answers/generate.py" \
        --scale "$scale" --lock "$work/count/src/Cargo.lock" --out "$base/data"
    capture_trial_log "$base/arq" "$JAVA_HOME/bin/java" -XX:ActiveProcessorCount=1 \
        -Xmx512m -cp "$CP" "$answers/CountReplay.java" "$base/data" "$base/jena"
    capture_trial_log "$base/load" env -i PATH=/usr/bin:/bin LANG=C RAYON_NUM_THREADS=1 \
        "$release/triplelight" build-disk "$base/data/graph.nt" "$base/store" \
        --orders=4 --build-external --parallel-load=1
    capture_trial_log "$base/verify" env -i PATH=/usr/bin:/bin LANG=C RAYON_NUM_THREADS=1 \
        "$release/triplelight" verify "$base/store"
done
```

## Register and run

Reserve an exclusive interval. The example allocates at most 15 minutes
per campaign. `CT302_UNTIL` is an absolute Unix timestamp in seconds.
The file lock serializes use of this driver copy only. Keep other work
off the machine. The collector checks boot and host at each dispatch,
requires 1,500,000,000 bytes free, and caps workers at 90 seconds or the
time remaining. HTTP has 20-second readiness and socket timeouts. Use
loopback on a private host.

```bash
for campaign in count-a count-b visible-a visible-b; do
    build="$work/${campaign%-*}"
    run="$work/$campaign"
    mkdir "$run"
    cp -R "$work/panel/small" "$work/panel/large" "$run/"
    CT302_SOURCE=$(cat "$build/before.out")
    export CT302_SOURCE CT302_UNTIL=$(( $(date +%s) + 900 ))
    capture_trial_log "$run/register" "${controller[@]}" "$campaign" register \
        "$run" "$build/src" "$build/target/release" "$build/build.log"
    CT302_PLAN=$(cat "$run/register.out")
    export CT302_PLAN
    capture_trial_log "$run/diagnostic" "${controller[@]}" "$campaign" diagnostic "$run"
    CT302_GATE=$(cat "$run/diagnostic.out")
    export CT302_GATE
    capture_trial_log "$run/check" "${controller[@]}" "$campaign" check "$run"
    capture_trial_log "$run/timed" "${controller[@]}" "$campaign" timed "$run"
    CT302_TIMED=$(cat "$run/timed.out")
    export CT302_TIMED
    capture_trial_log "$run/grading" "${controller[@]}" "$campaign" grade "$run" "$run/report"
    cat "$run/report/summary.json"
done
```

Record the three exported phase hashes independently for each campaign.
They bind the registration, diagnostics and timing. Compare
`plan/binding.json` across campaigns. Check identical host and input
inventories across all four and identical binaries within each study.
To grade again, restore the campaign name, run path and three hashes.
Use `python3.12 -IBS -Werror driver.py "$campaign" grade "$run" "$new_report"`
from this directory with an unused output path. Grading needs neither
an engine launch nor an active deadline.

## Reading a report

`summary.json` separates the primary comparison by API and pass.
A ratio below one favors the numerator. Each cell is a geometric mean
of eight paired block-total ratios. Treat mirror pairs as correlated.
The [shared reducer](../scores.py) reports six contrasts, per-request
ratios, order sensitivities, every loss, interactions and nearest-rank
percentiles. With fewer than 100 observations the 99th percentile is
the maximum. Serial query throughput uses only primary query time.
Worker throughput uses the longer wall interval. The APIs have
different response boundaries.

Retain each worker's `meta.json`, raw streams, `wait.json` and 54 call
receipts in `samples.jsonl`. Successful responses are represented by
their sizes and hashes. The driver removes completed native exports
after checking them. It retains a complete diagnostic graph export per
scale. It never reuses output folders.

**Any failed phase invalidates the speed comparison.** Keep all logs,
partial exports, rejected bodies, phase `errors.json` files and interrupted
records. A hard interruption can leave an unsealed prefix. Do not
substitute a worker or remove a failed assignment. To count receipts,
including absent workers, run the following command from this directory.
The inventory does not certify any phase.

```bash
python3.12 -IBS -Werror driver.py "$campaign" failures "$run"
```
