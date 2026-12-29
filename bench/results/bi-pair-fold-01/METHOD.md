# Protocol and reproduction

## Replay without data or binaries

Run in this directory with stock CPython 3.12 or 3.14. The scripts use the standard library. Pick a new working directory outside the packet. Disable bytecode writes, including during any subsequent use of the frozen driver. It inventories every file.

```sh
set -eu
umask 077
D=$(mktemp -d)
python3.12 -IBS -Werror verify.py --tests --extract "$D/source"
python3.12 -IBS -Werror "$D/source/driver/tests.py"
python3.12 -IBS -Werror "$D/source/driver/oracle.py"
python3.12 -IBS -Werror verify.py --render "$D/derived"
for f in calls.tsv workers.tsv effects.tsv RESULTS.md scale.svg
do
  cmp "$f" "$D/derived/$f"
done
```

Default replay verifies the complete [packet inventory](SHA256SUMS) and derived files. The separate `--render` command writes derived files to a new directory and skips the outer inventory check. The independently sealed acquisition kit is verified in both modes. The extraction reconstructs byte-exact requests and Jena bodies from [escaped text](source/fixtures-text.json), retaining trailing whitespace, alongside the [driver files](source/driver). Run the **extracted** driver. Its original README and `study.py` default describe an earlier proposed patch. Always supply the measured hash below when freezing a fresh study.

* [Design](evidence/design.json) is the original calibration, including the exact schedule, settings, references and six-file snapshot identities per scale. [Commitments](evidence/commitments.json) record the original registration, stage, preflight, final report, build inventory, binary and source digests. The two original reports produced by CPython 3.12 and 3.14 matched byte for byte, as did the two preflights. All four report commands returned 1. That code denotes the predeclared historical miss.
* Each line of [sessions.jsonl](evidence/sessions.jsonl) contains one worker's assignment, selected environment settings, process record, startup, request ticks, all query traces and an ordered list of SHA-256 response identities. The 12 [distinct wire bodies](evidence/bodies) are stored once. Names of original answer files follow `step-1` and `turn`, both starting at zero. Each capture commitment hashes canonical JSON mapping file names to SHA-256. The public replay reconstructs these commitments from the answer sequence and retained original file digests.
* Export checked launch commands and original exit data, matched the registered schedule, rebuilt each capture commitment, replayed all answer identities and matched the original parsed slots. The public files omit local paths, PIDs, ports, boot identity and HTTP startup banners. Process and HTTP timestamps share one offset from the diagnostic stage entry. Matching sidecar inode and modification-time pairs are replaced by common labels. Absolute paths, raw launch and exit files, private build logs and unsanitized streams cannot be recovered from these commitments. Public verification checks the sanitized evidence and internal consistency. It cannot independently authenticate the original host or rebuild the entire private report byte stream.
* [verify.py](verify.py) recomputes reference answers, response hashes and statuses, stage order, clock envelopes, sidecar continuity, diagnostic routes and uninstrumented timing. It uses the original [slot grader and paired metrics](source/driver/audit.py). Each individual response must have its expected status, including all 80 known failures. Rejection probes cover drift in selector, assignments, traces, clocks, memory, response sequence and historical failure. Floating-point geometric means can vary at the last bit across math libraries. The original unrounded effects digest is informational across platforms. The portable tables retain raw values and round the reported ratios to eight decimal places.
* [calls.tsv](calls.tsv) uses zero-based ordinal and turn, one-based step and a dash for unavailable fields. [workers.tsv](workers.tsv) includes both diagnostic and timed starts. A normal server stop is SIGTERM with return code −15. [effects.tsv](effects.tsv) retains the control and treatment values in each matched block and reports treatment losses whenever control divided by treatment is below one, before rounding. A dash means no loss. Median times can end in half a nanosecond. No scale-11 Q4, combined-workload, process duration or RSS ratio is computed. Raw absolute measurements remain available.

## Registration and resource controls

S and the three patched arms ran on one Apple M1 Max boot, 10 CPUs and 64 GiB, arm64 macOS 27.0, using Python 3.12.12. The builds and both capture stages recorded matching boot digests. Timing ran serially, with one worker at a time. Host load averages before and after timing were 7.35/7.48/8.97 and 8.66/8.88/9.08. File-system and window services were active at both boundaries. No core pinning, cache flushing, contention correction or blocked-time subtraction was applied.

The diagnostic stage ran fresh replicas for each arm, API and scale. Each primary process ran Q3 six times, Q1 and Q4 once each, then repeated that sequence. The eight additional guard processes at scale 1 each ran two passes through eight requests. The preflight left 1,024 future slots pending. Uniform recurrence of the predeclared Q4 miss with every other check passing allowed the separate timing stage. Both stages failed strict correctness.

| Timed block within scale | Embedded IDs | HTTP | Process and image |
|---|---|---|---|
| 1 | S O P J | J P O S | Fresh |
| 2 | O J S P | P S J O | Reopen block 1 |
| 3 | J P O S | S O P J | Independent fresh |
| 4 | P S J O | O J S P | Reopen block 3 |

Scale 1 preceded 11. Embedded preceded HTTP for blocks 1 and 2. The order reversed for 3 and 4. Each API saw each arm in every position once. Each ordered pair of neighbors occurred once within its four rows. Every cell launched a new process with four Rayon threads, a 6,144 MiB snapshot cache, no explicit query memory budget and statistics ready before requests. The server retained its usual worker pool. Controller limits were 450 s per session, 300 s startup and 90 s per HTTP socket operation.

The embedded benchmark reports execution through full ID consumption with JSON export and drop outside the query clock. The drop tick is separate. The HTTP clock starts before a fresh loopback POST and ends after receiving the entire response. Each connection closes. Embedded startup measures opening and statistics. HTTP readiness includes launching and waiting for the statistics-ready marker with 25 ms polling. Peak RSS comes from the individual process wait record and covers its full lifetime. These clocks have different boundaries.

Fresh embedded metadata has no statistics sidecar. Reopen requires the unchanged checked sidecar from the matching prior start. The benchmark does not report internal statistics origin. Read-only HTTP rebuilds statistics on each start, including reopen. The base files share pages within a detached clone. Earlier checks can warm OS pages. The terms fresh and reopen refer to metadata and process state.

## Source trees

Use a local repository containing #795. Its squash commit `e2bd37c96d01721388d3878f0d349fba43295bdf` and the driver’s recorded PR head `266f6f927afbfea2b918d85f82c35abbbf8e372b` share tree `6ba4520e290aed681c2b696625ed3139e69e8577`. S includes one independent additional example, `ordered_decode.rs`, with no change to measured engine sources. The patched tree starts from #795 independently. [The original rejection](source/rejected-deslop.txt) identified a directory field leak. The measured patch moved pair admission and publication into the cache directory and [passed the structural check](source/pair-deslop.txt). The rejected delta is for inspection only. Focused core, reader, fold, aggregation and order checks recorded 4, 12, 1, 5 and 6 passing tests respectively. This does not certify an entire release.

The following reconstruction uses independent disposable clones and the previously extracted files. Substitute the absolute repository location for `REPO`. It requires Rust 1.100.0 and the locked dependencies. Cargo offline mode assumes they are already cached.

```sh
BASE=e2bd37c96d01721388d3878f0d349fba43295bdf
export RUSTUP_TOOLCHAIN=1.100.0 CARGO_INCREMENTAL=0 CARGO_BUILD_JOBS=2 CARGO_NET_OFFLINE=true
for arm in stock pair
do
  git clone --quiet --no-checkout --no-hardlinks "$REPO" "$D/$arm"
  (
    cd "$D/$arm"
    git checkout --quiet --detach "$BASE"
    test "$(git rev-parse HEAD^{tree})" = 6ba4520e290aed681c2b696625ed3139e69e8577
    git apply --index "$D/source/$arm.patch"
    if test "$arm" = stock
    then
      test "$(git write-tree)" = efe6326c15f76e8a45bd59ea1eea30cc59f6c2ab
      set -- --example ordered_decode
    else
      test "$(git write-tree)" = 8d3ad47cf68b1b96247741e9aa480ae8730a325b
      set --
    fi
    export CARGO_TARGET_DIR="$PWD/target"
    cargo build --release --locked --features server --bin triplelight --example embedded_bench "$@"
  )
done
```

The recorded lockfile digest is `a458d6b3515f7a5609b2824b2881637392b36939f8796003b29a35b3e7d83c5c`. These are equivalent build instructions. Different environments can produce different executable hashes. Record the resulting binary identities for each new trial.

## Inputs and a new acquisition

The experiment reused two immutable four-order snapshots constructed earlier. It measured no construction costs. The generator at #795 is `bench/vldb/workload.py`, SHA-256 `0972f4e694f7d30926985b69743c81d10f4d7c43a1e2388493d04fa2e638bbf8`. This candidate reconstruction uses external sorting and the streamed input convention of the larger fixture. It requires substantial space for the two source files, external sorting, builds, snapshots and captures. The original base images alone occupy 1,572,492,616 bytes. Neither the original native builds nor a fresh external sort is replayed by the packet checker.

```sh
python3.12 -IBS -Werror - "$D" <<'PY'
import hashlib
import json
from pathlib import Path
import sys
d = Path(sys.argv[1])
sys.path.insert(0, str(d / "stock/bench/vldb"))
import workload
for key, ref in json.loads((d / "source/driver/fixtures.json").read_bytes()).items():
    file = d / (key + ".nt")
    workload.gen_bsbm(str(file), scale=ref["scale"])
    with file.open("rb") as f:
        if (file.stat().st_size != ref["source_bytes"]
                or hashlib.file_digest(f, "sha256").hexdigest() != ref["source"]):
            raise ValueError(key + " source mismatch")
PY
for suite in bsbm bi11
do
  RAYON_NUM_THREADS=2 "$D/stock/target/release/triplelight" build-disk /dev/stdin "$D/$suite" \
    --orders=4 --build-external --build-memory-mb=1024 --parallel-load=2 < "$D/$suite.nt"
done
```

The original scale-11 build used decompression into a pipe. A byte-identical rebuild from a different binary and environment is unverified. The freeze step checks all [twelve image hashes](source/driver/inputs.json) and refuses differences. If the checks fail, retain the failure. A different physical image requires a separately registered study. The saved [Jena response pins](source/driver/fixtures.json) bind the query text and the generated data identity. The kit replays those saved responses offline.

```sh
pilot() { python3.12 -IBS -Werror "$D/source/driver/study.py" "$@"; }
W="$D/capture"
pilot calibrate > "$D/calibration"
cmp evidence/design.json "$D/calibration"
pilot freeze --work "$W" --stock "$D/stock/target/release" --trial "$D/pair/target/release" \
  --patch "$D/source/pair.patch" \
  --patch-sha 3090067b7d741b0b3467a2b8e0317ed6434a5d0c60a0e83929cc3e0005dc3092 \
  --history "$D/source/stock.patch" --history "$D/calibration" \
  --bsbm "$D/bsbm" --bi11 "$D/bi11" > "$D/seal"
PIN=$(cat "$D/seal")
pilot validate --work "$W" --seal "$PIN" > "$D/validation" || test "$?" = 1
V=$(cat "$D/validation")
pilot report --work "$W" --seal "$PIN" --validation "$V" > "$D/preflight" || test "$?" = 1
pilot run --work "$W" --seal "$PIN" --validation "$V" > "$D/receipt" || test "$?" = 1
T=$(cat "$D/receipt")
pilot report --work "$W" --seal "$PIN" --validation "$V" --receipt "$T" > "$D/report" || test "$?" = 1
```

A fresh run obtains new path-dependent seals. Retain calibration, build identities, validation, timing receipts and all captures, including failures. The driver returns 0 for strict success, 1 for the narrow historical Q4 exception and 2 for disqualification. Empty or missing seals and exceptions also invalidate the stage. An interruption can be inspected with `report` and the last available seal. Do not silently rerun individual cells.

## Source representation

The repository omits terminal blank lines from the Python driver files. Extraction restores the original trailing bytes before checking the registered source hashes. Run the extracted driver for a new study.
