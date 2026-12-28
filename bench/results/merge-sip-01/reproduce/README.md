# Reproduce the matched PSO study

Start at the repository root in a clean checkout of the commit that introduced
this protocol. Later engine changes may trip the qualification gate. The original
and rerun used the same executables. Rebuilds generally have different hashes.
Keep each new result separate.

Use bash on Linux or macOS with Git, Rust 1.100.0, Python 3.12, a Java 21 JDK
and Apache Jena ARQ 4.3.2. Set `JENA_LIB` to the absolute path of the directory
containing the reference [jars](jars.sha256). The protocol uses loopback and
unprivileged process statistics. Allow enough space for two release builds
plus at least 18 GB free before measurement. A run retained about 3.4 GiB of
data. Use a quiet machine and keep the work directory, stdout and stderr,
including any failures.

## Build both arms

The original builds also used Cargo offline with a populated dependency cache.

```bash
set -euo pipefail
umask 077
control=ff111150f650718953599a82632e45ea6893259e
trial=$(git log --diff-filter=A -1 --format=%H -- bench/results/merge-sip-01/README.md)
test -n "$trial"
root=$(mktemp -d)
root=$(cd "$root" && pwd -P)
echo "$root"
tools="$PWD/bench/results/merge-sip-01/reproduce"
: "${JENA_LIB:?Set JENA_LIB to the absolute directory containing the Jena jars}"
export CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0
unset RUSTFLAGS RUSTC_WRAPPER CARGO_ENCODED_RUSTFLAGS
for revision in "$control" "$trial"
do
  src="$root/$revision"
  mkdir "$src"
  git archive "$revision" README.md LICENSE Cargo.toml Cargo.lock src \
    bench/vldb/wdbench vendor crates rust-toolchain.toml | tar -xf - -C "$src"
  (
    cd "$src"
    export CARGO_TARGET_DIR="$src/target"
    cargo +1.100.0 build --locked --release --bin triplelight --features server
    cargo +1.100.0 build --locked --release \
      --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
  )
done
```

## Qualify and run

Continue in the same shell and boot. Save the printed PLAN, READY and END
digests outside the run directory. The decoder checks the live boot as well
as the recorded identifiers, so complete decoding before restarting. Published
ledgers replay offline without this requirement.

```bash
mkdir "$root/work"
cd "$root/work"
study() { python3.12 -IBS -Werror "$tools/study.py" "$@"; }
study stage "$root/$control/target/release" "$root/$trial/target/release" \
  "$JENA_LIB/*" 2>&1 | tee "$root/stage.log"
python3.12 -IBS -Werror "$tools/check_answers.py"
study setup | tee "$root/setup.log"
plan=$(awk '$1=="PLAN" {print $2}' "$root/setup.log")
ready=$(awk '$1=="READY" {print $2}' "$root/setup.log")
study run "$plan" "$ready" | tee "$root/run.log"
end=$(awk '$1=="END" {print $2}' "$root/run.log")
python3.12 -IBS - <<'PY'
import json
from pathlib import Path
def ids(file, name):
    return [r["id"] for r in json.loads(Path(file).read_bytes())[name]]
scheduled = ids("panel/plan.json", "study")
if len(scheduled) != 108 or ids("panel/end.json", "starts") != scheduled:
    raise SystemExit("unexpected worker sequence")
PY
study decode "$plan" "$ready" "$end" | tee "$root/decode.log"
```

Setup requires all 18 reference workers and exactly the expected result of
each of 36 EXPLAIN probes. The extra sequence check above rejects surplus
starts before the captured decoder pairs its inputs. Each published run had
exactly 108 starts in order. Run guards include a 40-minute elapsed-time
check before each new session and 11 GB remaining space. Workers request
one Rayon thread, a 256 MiB cache, a 1,024 MiB query budget, 60 seconds per
query, a 30-second startup deadline and a 32 MiB body cap. The ID worker
also enforces a 100,000-row cap.

Inspect `panel/grade.json`, `panel/faults.json` and the original outputs.
Retain failed attempts. Use a new directory for another run.
The grade should show 108 clean sessions and 864 verified calls.
Clock and resource definitions are in the [results](../README.md).

## Historical commitments

The rerun used this exact `study.py`. The original acquisition used an
earlier controller. The ledger field `pins.worker` is the SHA-256 of the
acquisition controller, distinct from the transport helper `pso_session.py`
and the four compiled executables. The original controller digest starts
with `5217939b` and the rerun with `123f13ab`. Each snapshot commitment
includes its relative filenames. The original used `images01/`, the rerun
`images/`. [compare.py](../compare.py) checks the same 24 component digests
after normalizing this prefix and verifies that both sets of worker hashes
and schedules match.

The build receipt's overlay hash covers the measured source patch including
its tests. Additional test cases in this checkout change that patch digest.
The non-test Rust sources for the trial match the measured ones. The receipt
does not guarantee byte-identical release binaries from a fresh toolchain or
a different working directory. The published hashes permit consistency checks
and cannot independently attest the original machine, responses or process.
