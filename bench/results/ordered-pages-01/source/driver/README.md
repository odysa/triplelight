# Acquiring a separate rank-page run

This driver expects macOS, local loopback, CPython 3.12 or 3.14 and an offline Rust 1.100.0 toolchain with the dependencies in the lockfile. It reserves one caller, one requested Rayon thread and 128 MiB of cache per worker. The HTTP server retains its default pool size. A new registration has its own machine, binary, input and timing records.

## Inputs

Follow the [guarded source instructions](../../../ordered-groups-05/guarded/source/README.md) through graph generation and the strict ARQ check, using a fresh private directory. Keep that directory as the absolute Bash variable `work`. It should contain `data`, `jena` and the zero exit file `arq.exit`. The [guarded driver](../../../ordered-groups-05/guarded/source/driver/README.md) explains how to recreate the four-order store. Its acquisition phase is unnecessary. Use the original store or recreate it once before running this driver. The six file digests must agree. Keep any divergent load as a separate result.

The following commands start in this experiment's `source` directory. Set `repo` to a local Git repository containing the base revision if this is a standalone copy. The fresh grade below writes the machine-readable result of the **ARQ answer check**. Keep any Java standard output separately.

```bash
set -euo pipefail
umask 077
kit=$(pwd -P)
repo=$(git rev-parse --show-toplevel)
export PG338_PYTHON=python3.12
py=("$PG338_PYTHON" -IBS -Werror)
PG338_GUARDED=$(cd ../../ordered-groups-05/guarded/source && pwd -P)
export PG338_GUARDED
export PG338_PRIOR="$work"
"${py[@]}" verify.py --repository "$repo" --guarded "$PG338_GUARDED"
test ! -e "$work/arq-grade.json"
"${py[@]}" "$PG338_GUARDED/grade.py" --data "$work/data" --jena "$work/jena" > "$work/arq-grade.json"
```

The [public input adapter](reference.py) verifies all graph, Jena and store bytes against the earlier [commitments](../history/provenance.json), including the original ARQ verification result. It reuses the earlier plan digest only as a provenance label. It does not require the original private plan. The two helper modules are checked before import. The order, graph factor expansion and page slicing calculations are unchanged. [Panel locations](panel.py) and [synthetic helper lookup](tests.py) also use portable paths. The registration, worker code, scorer, comparisons, Bash controller and intent are byte-identical to the measured versions. The [historical driver hashes](../history/receipt.json) differ from [this version's hashes](SHA256SUMS) where noted.

## Isolated build

Use a new private build directory outside the kit. Apply the cumulative measured patch just once. The recorded command assumes the Bash variable `R` names a writable output directory. Keep its logs, both source fingerprints and the toolchain versions.

```bash
R=$(mktemp -d)
R=$(cd "$R" && pwd -P)
export R
export PG338_TREE="$R/tree"
git clone --local --no-checkout "$repo" "$PG338_TREE"
git -C "$PG338_TREE" checkout --detach a32935266b2dd45a19705d61f82cba5309238ea2
gzip -dc rank-pages.patch.gz > "$R/change.patch"
git -C "$PG338_TREE" apply --index "$R/change.patch"
test "$(git -C "$PG338_TREE" write-tree)" = b4b269f9409fd2d58715c234fe8b7dea38f7fe9d
"${py[@]}" driver/trial.py fingerprint > "$R/before"
PG338_SOURCE=$(cat "$R/before")
export PG338_SOURCE
cmp "$R/before" history/source03.pin
PG338_BUILD=$(cat history/build03.cmd)
export PG338_BUILD
rc=0
(
    cd "$PG338_TREE" || exit 1
    unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS RUSTC_WRAPPER
    rustc +1.100.0 -Vv && cargo +1.100.0 -V && bash "$kit/history/build03.cmd"
) > "$R/build.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$R/build.rc"
test "$rc" = 0
"${py[@]}" driver/trial.py fingerprint > "$R/after"
cmp "$R/before" "$R/after"
"${py[@]}" driver/tests.py
```

The driver self-test uses the regenerated inputs, fake workers and synthetic clocks. It blocks socket creation and subprocess launches. Run it before reserving the machine. Leave the kit writable for its temporary directory and the acquisition lock.

## Diagnostic and timed jobs

Reserve an uninterrupted interval on a single boot and more than 1.5 billion free bytes. The lock covers only acquisitions using this copy of the driver. The absolute deadline is 550 seconds from the start of registration. Leave additional time for preparation and reporting. Process and graph caps are 90 seconds each or the remaining allowance. HTTP readiness and socket timeouts are 20 seconds. The 1 MiB body limit covers every page in this workload. No arbitrary queries belong in this experiment.

```bash
rc=0
bash driver/run.sh "$R/run" "$R/target/release" "$R/build.log" \
    > "$R/campaign.out" 2> "$R/campaign.err" || rc=$?
printf '%s\n' "$rc" > "$R/campaign.rc"
test "$rc" = 0
cat "$R/run/report/summary.json"
```

The controller exports all triples to check the copied graph. It requires 432 diagnostic calls before the 3,456 untraced calls. A mirrored block reverses both arm and query order. Both sweeps of a worker use the same 24 timed requests. The two pages of a given shape appear twelve calls apart. Every acquisition is separate from the [historical measurement check](../README.md).

Save the phase pins outside the recording. Keep the complete recording private. Failure of any phase disqualifies a performance conclusion. Preserve partial answers, dispatch records, missing slots, logs and errors. The controller writes a failure census after registration errors. To review a partial acquisition without relaunching workers, run the following command.

```bash
"${py[@]}" driver/grade.py failures "$R/run"
```
