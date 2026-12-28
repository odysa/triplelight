# Reproduction and evidence boundaries

## Offline

Use Python 3.12, its standard library and a SHA-256 utility. Verify the detached digest of SHA256SUMS before executing any code.

~~~sh
PYTHON=python3.12 bash check.sh
python3.12 -IBS -Werror replay.py --output reproduced
~~~

The second command requires a new directory. Its report.json includes all recorded costs, per-block durations, position splits, adverse movements, omissions and the registered pass/fail decision. The full chronological [assignment](acquire/ASSIGNMENT.md) and [registration](acquire/registration.json) predate the acquisition. Earlier budget estimates in the assignment are historical planning figures. The original calculation uses the captured [merger](acquire/pso_merge.py). A second calculation uses exact rational products before taking roots for the tables.

* The 216 lines of timed.jsonl follow schedule.json. Each includes the arm assignment label, lifecycle, limits, resource counters, eight call records and eight answer proofs. Production process numbers and the per-slot filename checks become booleans. The replay reconstructs canonical slot names and supplies an inert positive number and the common platform label to the merger. The observation digest changes. The grade, coverage and analysis must agree.
* qualification.json contains commitments for four services, 48 snapshot components and 24 ARQ files, along with the 36 setup worker outcomes, 144 answer proofs and 72 EXPLAIN outcomes. For the latter, the original verifier required one merge with 8,192 input rows and 40,960 output rows. Only F emitted filter counters. The public check recomputes expected counters independently.
* receipt.json binds both ledgers, registration, controller and a digest of the recorded schema, gate and complete analysis. The merger signatures for raw inputs are excluded from this last digest. Integers are exact. Floating fields use nine significant digits to tolerate last-bit differences between math libraries. Canonical JSON uses sorted keys, compact ASCII and a final newline. The release check compared the original grade with the unredacted merger result before projection.
* Both projected variables must be bound fixture IRIs. To compare bags the acquisition sorts subject/object pairs with all repetitions preserved and joins each pair with a tab and each row with LF. The serialized native responses happen to follow anchor rank order, with no final LF. Every retained call and proof hash equals one of the four regenerated 3,891,252-byte body hashes. This extra byte check is specific to this acquisition. An equally correct rerun can reorder bindings or serialize them differently.
* check_graphs.py streams all 1,363,968 triples from the six generated graphs. It compares graph digests and evaluates each pattern directly against the rank-based oracle. No Java or native worker runs in the offline check. It does not independently re-execute ARQ or read the six private snapshots.

A post hoc hypothesis in [geometry.py](geometry.py) requires an already materialized, sorted driver with a known last key. Locate both ends of the inclusive fence span and decline as soon as more than half of its distinct block positions have been marked. Additional keys cannot remove marks. On alternate the model stops at mark 301 after 4,096 of 8,192 keys. The other placements consume every key. Tests include 15,625 tiny sorted inputs, duplicates and equal fences. Even identical key counts, extrema and fence-hit counts can imply different decisions. This work bound does not price the extra directory search or per-mark counter. The measured engine used the original rule. A new study should freeze the change, include held-out layouts around 50% coverage and hold selection fixed while varying fragmentation and encoded bytes.

## Fresh acquisition

The pinned [driver](acquire/study.py) and helpers are the historical sources. Its local operational records, including continuity checks, stay private. No compiled software is included. Use separate clean control and trial sources, the control at ff111150f650718953599a82632e45ea6893259e and the PSO implementation from PR #761. Release rebuilds may differ in bytes, including when tests or paths differ. The historical overlay and service identities are in the registration. A rebuild is a new experiment.

On Linux or macOS allow space for both builds, at least 21 GB free after building and a quiet run. Use a populated dependency cache, Rust 1.100.0, Java 21, Python 3.12 and the Jena ARQ 4.3.2 jar set listed in [jars.sha256](acquire/jars.sha256). Set CONTROL_SRC, TRIAL_SRC and JENA_LIB to absolute directories. From this packet directory use Bash.

~~~bash
set -euo pipefail
umask 077
tools="$PWD"
root=$(mktemp -d)
root=$(cd "$root" && pwd -P)
echo "$root"
export CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0
unset RUSTFLAGS RUSTC_WRAPPER CARGO_ENCODED_RUSTFLAGS
for role in main fence
do
  src="$CONTROL_SRC"
  if [[ "$role" == fence ]]; then src="$TRIAL_SRC"; fi
  (
    cd "$src"
    export CARGO_TARGET_DIR="$root/$role"
    cargo +1.100.0 build --locked --release --bin triplelight --features server
    cargo +1.100.0 build --locked --release \
      --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
  )
done
python3.12 -IBS rebind.py "$root/main/release" "$root/fence/release" "$root/kit"
python3.12 -IBS "$root/kit/study.py" check
~~~

Save the new registration, source revisions, dependency list, toolchain versions and four service hashes separately. The rebinding step verifies the historical inputs, writes a fresh registration pinned to four distinct executables, and changes only the registration constant in a new controller copy. It does not establish that the executables came from the stated sources. The qualification and answer rules stay fixed. To regenerate just the six graphs and four queries, use the following in a different empty destination.

~~~bash
python3.12 -IBS acquire/crossover_pso.py generate "$root/fixtures"
cmp "$root/fixtures/expected.json" acquire/expected-inputs.json
~~~

Continue in the same shell for a full acquisition. The historical run used the listed jar order. Keep a record of the PLAN, READY and END checksums outside the working directory. The setup creates six fresh disk images and runs the ARQ adapter, then the worker and EXPLAIN qualifications. Keep every attempt. The guard checks the time and free-space reserve before each new worker. Any failure invalidates complete-panel estimates.

~~~bash
cp_arg=$(python3.12 -IBS - "$JENA_LIB" "$tools/acquire/jars.sha256" <<'PY'
from pathlib import Path
from hashlib import sha256
import sys, os
lib = Path(sys.argv[1]).resolve()
jars = []
for line in Path(sys.argv[2]).read_text().splitlines():
    expected, filename = line.split()
    jar = lib / filename
    if sha256(jar.read_bytes()).hexdigest() != expected:
        raise SystemExit("JAR digest mismatch")
    jars.append(str(jar))
print(os.pathsep.join(jars))
PY
)
mkdir "$root/work"
cd "$root/work"
run_crossover_study() { python3.12 -IBS -Werror "$root/kit/study.py" "$@"; }
run_crossover_study stage "$root/main/release" "$root/fence/release" "$cp_arg" \
  2>&1 | tee "$root/stage.log"
run_crossover_study setup 2>&1 | tee "$root/setup.log"
plan=$(awk '$1=="PLAN" {print $2}' "$root/setup.log")
ready=$(awk '$1=="READY" {print $2}' "$root/setup.log")
run_crossover_study run "$plan" "$ready" 2>&1 | tee "$root/run.log"
end=$(awk '$1=="END" {print $2}' "$root/run.log")
run_crossover_study decode "$plan" "$ready" "$end" 2>&1 | tee "$root/decode.log"
~~~

Retain the new grade, faults, raw data and logs. Confirm all 216 sessions and 1,728 calls passed and no unissued assignments remain. Never merge fresh observations into this packet.
