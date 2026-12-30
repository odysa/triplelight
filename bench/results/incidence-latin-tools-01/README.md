# Reproduce the four-arm weighted page experiment

Use this kit to reconstruct the collector, rebuild the worker inputs and run a new Linux experiment. The [companion evidence](../incidence-latin-01/README.md) verifies the original measurements from compact public tables. This kit contains source and commitments only. It does not include a graph, private answers, executable files from the trial or raw logs.

The question is whether a weighted join can avoid expanding skipped rows independently of changing the storage layout. One release provides the three interfaces. Each interface uses its same executable for the four arms.

| Arm | Read-only store | `TL_FACTOR_PAGE` | Additional switch |
|---|---|---|---|
| `suffix` | Four-index V5 | `suffix` | None |
| `weighted` | Four-index V5 | `weighted` | `TL_V5_WEIGHTED=1` |
| `inc_suffix` | SEG1 | `suffix` | `TL_SEGMENT_STORE=1` |
| `inc_weighted` | SEG1 | `weighted` | `TL_SEGMENT_STORE=1` |

```mermaid
flowchart LR
    V[V5 fixed graph] --> O[Independent storage reader]
    O --> P[Ordered pages and bag hashes]
    V --> A[V5 suffix and weighted]
    S[SEG1 fixed graph] --> B[SEG suffix and weighted]
    A --> W[Four rotations per case and interface]
    B --> W
    W --> R[Captured responses and diagnostics]
    P --> C[Check all calls and plan witnesses]
    R --> C
    C --> T[Matched effects and failures]
```

## Verify without running an engine

Use a local TripleLight repository with full Git objects, Python 3.12 or 3.14 on Unix, and `sha256sum` or `shasum`. The runner uses only Python standard library modules. Set `REPO` to the physical repository root.

```sh
set -eu
umask 077
export PYTHON=python3.12
RESULTS="$REPO/bench/results"
TOOLS="$RESULTS/incidence-latin-tools-01"
sh "$TOOLS/verify.sh" --history "$RESULTS"
sh "$TOOLS/worker/verify.sh" --repo "$REPO"
```

The first command checks both manifests, reconstructs the 17 collector files and the executable inputs to the reference calculation, exercises seven reference parser tests, then verifies the exact schedule and the position and predecessor balance of all 39 case/interface combinations. The second checks every restored worker source against its historical digest. Without `--history`, the first command checks local commitments only. Neither check needs Cargo, a live server or data.

To replay the historical arithmetic, run `"$PYTHON" -IBS -Werror "$RESULTS/incidence-latin-01/verify.py"`. The companion's `--source` mode is for holders of the original capture. New runs have different plans and receipts. Audit them with their own collector.

## Inputs and scope

The [13 fixed cases](../factor-pages-cross-01/results/cases.csv) use WDBench `multiple_bgps/155` (P106 with itself) and `158` (P106 with P279), both sharing an object. Each source gets five offsets with `LIMIT 127` at the head, midpoint, two tail locations and beyond the end. Three additional interior offsets cross group boundaries. The unsliced cardinalities are 3,798,059,560,441 and 368,869,491. These queries have no `ORDER BY`. Requiring this particular physical order and bag is a regression check specific to these workers. A different legal SPARQL order can produce a different page.

Use the [derived WDBench graph](../../vldb/hdt/README.md#reproduce-the-derived-wdbench-base) with [the 55 substitutions](../../vldb/wdbench/variant.json) and exactly 1,253,567,798 triples. Set `V5` and `SEG` to canonical absolute paths to separate immutable directories.

* V5 must contain just `MANIFEST`, `dictionary.unified`, `spo`, `pso`, `pos` and `osp` matching the [six-file inventory](../factor-pages-linux-01/evidence/inventory.json).
* SEG must contain only `graph.seg` (8,004,449,712 bytes, SHA-256 `4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8`) and a separate copy of `dictionary.unified` (3,086,177,252 bytes, SHA-256 `6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b`). See the [V5 conversion](../incidence-billion-01/README.md) and [direct HDT build](../incidence-direct-01/README.md).
* No symlinks, shared inodes, extra files or concurrent users. Enrollment and closure each hash 37,542,225,058 store bytes. Keep the file identities, executable paths, Python executable and host boot fixed for the entire trial.

Use a dedicated 64-bit GNU/Linux host with at least four visible CPUs, working loopback HTTP, `prlimit`, advisory file locking and permission to evict and inspect file pages. Keep at least 4 GiB free after allowing for build products, scratch and all receipts. Acquisition is serial with one Rayon thread, a 12 GiB per-process address-space cap, 1,024 MiB cache setting, 1,024 MiB query memory setting, 30-second query timeout, 4-second grace and 140-second startup timeout. These are separate controls. The address-space cap is neither a bound on combined process memory nor an RSS measurement.

## Prepare a fresh run

Set `WORK` to an existing empty private directory outside the repository, kit and stores. Use only canonical absolute paths. See the [standalone worker bundle](worker/README.md) for the exact 655 registered build inputs, seven additional auxiliary files and the limits of the historical tree label. Use rustup with Rust 1.100.0, x86-64 GNU/Linux, a C compiler, and the offline Cargo caches for the worker and reference lockfiles.

```sh
STAGED="$WORK/staged"
SOURCE="$WORK/source"
BUILD="$WORK/build"
REF="$WORK/reference"
TRIAL="$WORK/trial"
mkdir "$TRIAL"
"$PYTHON" -IBS -Werror "$TOOLS/stage.py" prepare "$RESULTS" "$STAGED"
sh "$TOOLS/worker/build.sh" "$REPO" "$SOURCE" "$BUILD"
sh "$TOOLS/oracle.sh" "$REPO" "$RESULTS" "$STAGED" "$V5" "$REF"
```

The collector reuses the [driver](../factor-pages-mac-01/measure/driver/), inventory and cases at their original hashes. Staging restores two trailing line feeds to `collector/real.py.in`. The [collector manifest](collector/historical.sha256) then matches byte for byte. The [oracle manifest](oracle/historical.sha256) records the original distribution including its README. Staging omits that README, reuses [graph.json](../incidence-billion-01/feed/graph.json) and checks every executable input against the original manifest.

`oracle.sh` restores the [base source version](../factor-pages-source-01/README.md) from public commit `37569c4438a9cfeb98b6551814b034a64def9c1c`, builds a separate storage-only executable, compares the [nine original build witnesses](oracle/inputs.sha256), hashes V5 and requests both orientations with `--wraps`. The reference reads both complete predicate slices in POS and PSO, reconciles each subject in each object group, obtains cardinality from a degree dot product and verifies emitted edge addresses, degrees and dictionary terms. It bypasses the candidate planner and join code but shares the V5 data and a TripleLight storage reader.

Keep the printed reference executable and receipt digests externally. The helper replays its transcript and checks the exact historical page digest, all 2,354 projected rows across both orientations, and each registered orientation's order and bag commitments. To verify a prior capture instead of regenerating it, point `REF` at its parent directory and set `RECEIPT` to its externally saved receipt digest.

```sh
"$PYTHON" -IBS -Werror "$STAGED/oracle/replay.py" "$REF/check" "$RECEIPT"
"$PYTHON" -IBS -Werror "$TOOLS/stage.py" pages "$STAGED/kit" "$REF/check/pages.json"
```

## Enroll the new binaries

```sh
KIT="$STAGED/kit"
RUNNER=ee917606f470e060452a6dee128022b05a2a3c74c9e451f4f9d36aac60924b2c
TREE=b0c7652b516b9849fc7a10ed20bdb91364f18807
BATCH=89c9fedb967625ff96b88eba68730ded2c28d618098aa84ac40727843a413884
DEPLOY="$TRIAL/deployment.json"
RELEASE="$BUILD/target/release"
ROUND="$TRIAL/round"
"$PYTHON" -IBS -Werror "$TOOLS/stage.py" verify "$RESULTS" "$STAGED"
"$PYTHON" -IBS -Werror "$KIT/panel.py" --kit "$RUNNER" design > "$TRIAL/design.log"
PIN=$("$PYTHON" -IBS -Werror "$KIT/panel.py" --kit "$RUNNER" seal \
  "$SOURCE" "$TREE" "$RELEASE" "$BUILD/build.log" "$DEPLOY")
test "$PIN" = "$("$PYTHON" -IBS -Werror "$TOOLS/worker/restore.py" check-run "$DEPLOY")"
"$PYTHON" -IBS -Werror "$KIT/panel.py" --kit "$RUNNER" freeze \
  "$ROUND" "$PIN" "$DEPLOY" latin "$RELEASE" "$V5" "$SEG" "$REF/check/pages.json" \
  > "$TRIAL/freeze.log" 2> "$TRIAL/freeze.err"
PLAN=$(awk -v b="$BATCH" '$1=="plan" && $3=="batch" && $4==b && $5=="slots" && $6==780 {print $2}' "$TRIAL/freeze.log")
test "$(printf '%s' "$PLAN" | wc -c)" -eq 64
printf 'collector %s\ndeployment %s\nplan %s\nbatch %s\n' "$RUNNER" "$PIN" "$PLAN" "$BATCH"
```

Record the printed commitments outside the trial before running. `TREE` identifies the historical input projection. `PIN` binds the new executable and log hashes. Use only the Latin batch for the matched experiment. The other built-in designs have different denominators.

## Execute and audit

```sh
rc=0
prlimit --as=12884901888:12884901888 -- \
  "$PYTHON" -IBS -Werror "$KIT/panel.py" --kit "$RUNNER" run \
  "$ROUND" "$PIN" "$PLAN" > "$TRIAL/run.log" 2> "$TRIAL/run.err" || rc=$?
printf '%s\n' "$rc" > "$TRIAL/run.rc"
tail -n 1 "$TRIAL/run.log"
```

Record the printed closure externally as `FINAL`. A closed trial with status 2 still requires an audit. Without a closure there is no complete paired result. Preserve every attempted slot, failure and log. Only a sealed prefix with no next worker directory permits `run "$ROUND" "$PIN" "$PLAN" --resume` on the same boot. Keep resume logs separate. Start a fresh trial after an unsealed interruption.

```sh
rc=0
"$PYTHON" -IBS -Werror "$KIT/panel.py" --kit "$RUNNER" audit \
  "$ROUND" "$PIN" "$PLAN" "$FINAL" "$TRIAL/review" \
  > "$TRIAL/audit.log" 2> "$TRIAL/audit.err" || rc=$?
printf '%s\n' "$rc" > "$TRIAL/audit.rc"
cat "$TRIAL/audit.log"
test "$rc" -eq 0
```

Retain the review manifest digest, raw receipts and commitments privately. The audit regrades answers and traces, checks the ledger and reports assigned, blocked, invalid and accepted calls. It separates complete-case coverage from matched weighted work. Audit status 2 indicates a failed gate. Inspect `summary.json`, `workers.jsonl` and `anchors.json` before interpreting any contrast. Do not pool incomplete panels with the published evidence.

## What the schedule controls

Each of 13 cases crosses three interfaces (embedded IDs, owned terms, HTTP) with four arms. A single traced diagnostic call per cell runs at natural file residency. The five interior cases require actual weighted address windows. The audit compares windows, slots, outer work, skipped rows, output and orientation, requires twice as much V5 scratch as SEG scratch, and permits at least as many V5 groups. The suffix route is recorded even when it takes another path.

Four timed blocks give every arm each position once per case/interface and each ordered pair of distinct adjacent arms once across the four rotations. This yields 156 diagnostic workers and 624 timed workers with four measured calls each, totaling 780 workers and 2,652 calls. There is no extra query warmup. Before every timed launch the collector advises eviction of all eight files and checks zero file pages resident with `mincore` in at most three passes. Readiness can load pages before the first measured call. Three repeats reuse that same worker. No control over device or CPU caches follows from these checks.

The native API clock ends before response export. HTTP includes the loopback exchange. Keep the first API call, three repeats, startup and worker lifetime separate. The observed calls are serial bounded pages. They do not measure concurrent service capacity, full-result enumeration, the entire WDBench corpus or ingestion.

## Immutable reference commitments

| Input | SHA-256 |
|---|---|
| Collector `SHA256SUMS` | `ee917606f470e060452a6dee128022b05a2a3c74c9e451f4f9d36aac60924b2c` |
| Latin schedule | `89c9fedb967625ff96b88eba68730ded2c28d618098aa84ac40727843a413884` |
| Historical deployment | `7f99aebb4ad2fb57e8e6a7f3e5b2f3efb3886f58a16c05e701364791986ff8d7` |
| Reference distribution | `1934a6673db782709d6980f98a7917fda4a9de4ae6e1743aa88175f4c3e7c307` |
| Historical reference receipt | `938d567b2b4db155a057bfb89dd2ca0bce64126a1754d47c75a55ceca8cc96bf` |
| Ordered pages JSON | `52c1315bac2e1d923e3838b2a53eba557ae19ce1f1739b8633b0875d2de5ac00` |

The historical plan and closure depend on host-specific enrollment. They cannot authorize a fresh run. The [evidence replay](../incidence-latin-01/README.md) binds them independently.
