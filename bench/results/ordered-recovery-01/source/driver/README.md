# Acquiring a separate ordered recovery run

This driver expects macOS, local loopback, CPython 3.12 or 3.14 and an offline Rust 1.100.0 toolchain with the dependencies in the lockfile. It reserves one caller, one requested Rayon thread and 128 MiB of cache per worker. The HTTP server retains its default pool size. A new registration has its own machine, binary, input and timing records.

## Inputs

Follow the [guarded source instructions](../../../ordered-groups-05/guarded/source/README.md) through graph generation and the strict ARQ check, using a fresh private directory. Keep that directory as the absolute Bash variable `work`. It should contain `data`, `jena` and the zero exit file `arq.exit`. The [guarded driver](../../../ordered-groups-05/guarded/source/driver/README.md) explains how to recreate the four-order store. Its acquisition phase is unnecessary. Use the original store or recreate it once before running this driver. The six file digests must agree. Keep any divergent load as a separate result.

The following commands start in this experiment's `source` directory. Set `repo` to a local Git repository containing the base revision if this is a standalone copy. The fresh grade below writes the machine-readable result of the **ARQ answer check**. Keep any Java standard output separately.

```bash
set -euo pipefail
umask 077
kit=$(pwd -P)
repo=$(git rev-parse --show-toplevel)
export PG339_PYTHON=python3.12
py=("$PG339_PYTHON" -IBS -Werror)
PG339_GUARDED=$(cd ../../ordered-groups-05/guarded/source && pwd -P)
export PG339_GUARDED
export PG339_PRIOR="$work"
"${py[@]}" verify.py --repository "$repo" --guarded "$PG339_GUARDED"
test ! -e "$work/arq-grade.json"
"${py[@]}" "$PG339_GUARDED/grade.py" --data "$work/data" --jena "$work/jena" > "$work/arq-grade.json"
```

The [input adapter](reference.py) preserves the ordered-page calculations, both RDF enumerators and their helper pins. It validates all input digests and the fresh twelve-answer grade against [historical provenance](../history/provenance.json). The original plan digest labels the lineage. The original private plan is unnecessary. The [panel module](panel.py) reads the external locations from the environment. [Direct page ARQ](arq.py) also has a self-contained input and grade path. Its [instructions](../README.md) require no earlier snapshot. A page check does not replace the full-answer and store checks for a new timing registration.

The [historical kit digests](../history/receipt.json) differ from this [portable kit](SHA256SUMS) for README, panel, reference and ARQ Python only, plus the resulting inventory hash. Registration, timing, scoring, both shell launchers, synthetic tests and the treatment intent retain their original file hashes.

## Isolated build

Use a new private build directory outside the kit. Apply the cumulative measured patch just once. The recorded command assumes the Bash variable `R` names a writable output directory. Keep its logs, both source fingerprints and the toolchain versions.

```bash
R=$(mktemp -d)
R=$(cd "$R" && pwd -P)
export R
export PG339_TREE="$R/tree"
git clone --local --no-checkout "$repo" "$PG339_TREE"
git -C "$PG339_TREE" checkout --detach a32935266b2dd45a19705d61f82cba5309238ea2
gzip -dc recovery.patch.gz > "$R/change.patch"
git -C "$PG339_TREE" apply --index "$R/change.patch"
test "$(git -C "$PG339_TREE" write-tree)" = 2a458a7a232414eb62ddea3db292ab7d81fa30ab
"${py[@]}" driver/trial.py fingerprint > "$R/before"
PG339_SOURCE=$(cat "$R/before")
export PG339_SOURCE
cmp "$R/before" history/source01.pin
PG339_BUILD=$(cat history/build01.cmd)
export PG339_BUILD
rc=0
(
    cd "$PG339_TREE" || exit 1
    unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTC_WRAPPER
    rustc +1.100.0 -Vv && cargo +1.100.0 -V && bash "$kit/history/build01.cmd"
) > "$R/build.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$R/build.rc"
test "$rc" = 0
"${py[@]}" driver/trial.py fingerprint > "$R/after"
cmp "$R/before" "$R/after"
"${py[@]}" driver/tests.py
```

The driver self-test uses the regenerated inputs, fake workers and synthetic clocks. It blocks socket creation and subprocess launches. Run it before reserving the machine. Leave the kit writable for its temporary directory and the acquisition lock.

## Diagnostic and timed jobs

Reserve an uninterrupted interval on a single boot and more than 1.5 billion free bytes. The lock covers only acquisitions using this copy of the driver. Keep Java correctness runs, builds and other experiments outside the timing window. The absolute deadline is 550 seconds from the start of registration. Leave additional time for preparation and reporting. Process and graph caps are 90 seconds each or the remaining allowance. HTTP readiness and socket timeouts are 20 seconds. The 1 MiB body limit covers every page in this workload. No arbitrary queries belong in this experiment.

```bash
rc=0
bash driver/run.sh "$R/run" "$R/target/release" "$R/build.log" \
    > "$R/campaign.out" 2> "$R/campaign.err" || rc=$?
printf '%s\n' "$rc" > "$R/campaign.rc"
test "$rc" = 0
cat "$R/run/report/summary.json"
```

The controller exports all triples and checks them against the graph. It requires 1,088 diagnostic calls before the 9,216 untraced calls. A mirrored block reverses both arm and query order. The lead API alternates by block pair. Both sweeps of a worker use the same 48 timed requests. The four pages of a given shape appear twelve calls apart. Every acquisition is separate from the [historical measurement check](../README.md).

Save the phase pins outside the recording. Keep the complete recording private. Failure of any phase disqualifies a performance conclusion. Preserve partial answers, dispatch records, missing slots, logs and errors. The controller writes a failure census after registration errors. To review a partial acquisition without relaunching workers, run the following command.

```bash
"${py[@]}" driver/grade.py failures "$R/run"
```
