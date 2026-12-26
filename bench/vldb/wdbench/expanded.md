# Expanded P worker on WDBench

Use a new registration for the 30-query gate and 2,658-query full schedule.
The original W1 registrations, run.py and gap_pack stay unchanged. Each
run measures exactly one interface on the original P worker revision
83eafe4243f60b9a3620b5d4ee3261bd68a6db89. Budgets and worker hashes are
fixed in [expanded_run.py](expanded_run.py). Each optional switch records its
own value or an explicit absence. A policy receipt records a request. It
does not prove that an individual query exercised an optimization.

~~~text
W1       delegated.sh           -> run.py                 -> worker
Expanded expanded_full.sh      -> delegated.sh expanded  -> expanded_run.py -> worker
           | cache observations                               | receipts and ledgers
           +--------------------------------------------------+-> expanded_pack.py
                                                                     | V3 answers
                                                                     | Linux import
                                                                     + archive
~~~

## Preparation

On the reviewed checkout record the collector digest, checkout revision,
design, arm order, cache policy and planned repetitions before collection.
The digest covers the named collector sources and cache probe. It must also
match the Linux copy and the checkout used for replay. Never replace a pin
with a value taken from a run under examination. Keep the replay source
revision separately.

~~~bash
W=bench/vldb/wdbench
PIN=cc91d7340ccad7c86b2ac8728429a996798c97cde4f3b1208e57b659ae22b7e1
test "$(python3 -B "$W/expanded_run.py" --collector-digest)" = "$PIN"
PYTHONPATH="$W:bench/vldb:." python3 -B -m unittest -v bench.vldb.wdbench.test_expanded
~~~

The initial PIN covers the worker-facing source files listed in
[SOURCES](expanded_run.py). Stage those files with their relative paths.
Keep the complete reviewed checkout for offline audit, including the
[Linux import](../../results/wd-linux-import-01/README.md) and V3 evidence.

Reserve a dedicated Linux cgroup v2 host and persistent bare store. Prepare
the immutable mapped 1,253,567,798-triple snapshot and V3 isolated reference
using existing WDBench procedures. Verify store and binary checksums before
cache preparation. Keep the same boot, CPU and host load controls across
each block. Run the gate on both interfaces first, then a separately
registered full block. The 11 reference-limit examples were selected after
observing a baseline and cannot estimate general treatment performance.

## Cold-start control and treatment

Use a fresh control sweep even on the original P binaries. The control P
requests paid pivots, product anchors, automatic SIP, frontier handoff and
meeting. X also requests bit-parallel support and bridge, closed-path
components, bound selection, both unary path factorizations and **one**
disjoint guard. Value 1 selects a disconnected star. The loop-guards
setting selects a diagonal with companions. These are alternate treatments.
The block runs P-ids, X-ids, X-http, P-http serially under identical budgets.

~~~bash
bash "$W/expanded_full.sh" gate "$SOURCE" "$STORE" "$P_BIN_DIR" "$V3" "$GATE" "$PIN" --disjoint 1
# Review and archive the gate first. Use a new directory for each block.
bash "$W/expanded_full.sh" full "$SOURCE" "$STORE" "$P_BIN_DIR" "$V3" "$FULL" "$PIN" --disjoint 1
~~~

P_BIN_DIR must contain the W1 wdbench-ids and triplelight binaries.
A nonzero status requires review of the logs and available assignments.
Record all failures. To study the other guard, register a separate block
with --disjoint loop-guards, including its own gate and control.

## One isolated ablation or prewarmed sweep

Set PIN from the registered collector digest. Set SOURCE, STORE, V3, IDS,
HTTP and TMPDIR to the corresponding checkout, store, reference, pinned
worker binaries and dedicated scratch directory. OUT is a fresh path under
an existing results directory. Run this Bash fragment once per planned arm
with the chosen suite, interface and extras. Leave the five base switches
in place. An empty extra array repeats P. Vary each optional axis
independently, including omission and both disjoint policies.

~~~bash
set -euo pipefail
set -C
W=bench/vldb/wdbench
export TMPDIR RAYON_NUM_THREADS=4
suite=gate
worker=(--ids "$IDS")       # Separately use (--http "$HTTP")
base=(--chain paid-pivots --product anchors --sip auto --anchor frontier --crj meeting)
extra=(--support bits --bridge bits --closed components --crj-select bound --path-factor both --disjoint 1)
test ! -e "$OUT"
test ! -e "$OUT.status"
test ! -e "$OUT.after.json"
python3 -B "$W/residency.py" "$STORE" "$OUT.before.json" --cold
rc=0
bash "$W/delegated.sh" expanded "$SOURCE" "$STORE" "$OUT" --collector-sha256 "$PIN" \
    --suite "$suite" --reference "$V3" "${worker[@]}" "${base[@]}" "${extra[@]}" || rc=$?
printf '%s\n' "$rc" > "$OUT.status"
python3 -B "$W/residency.py" "$STORE" "$OUT.after.json"
~~~

Use --disjoint loop-guards for the alternate policy. For a prewarmed block,
run a separate recorded primer and omit --cold on the before observation.
Check observed pages at the start and end. Absence of an eviction request
does not establish residency. A cold start applies to the sweep, never
every query. Keep all failed directories, sidecars, logs and their order.
Never append to, overwrite or repair an interrupted attempt.

## Offline audit

For each slot, set OUT to the run directory (for example, "$GATE/X-ids").
Set EVIDENCE to the [gap_provenance directory](gap_pack.md) containing the importer and P
worker revisions, importer and P worker binary checksums, six store hashes,
HDT hash, MANIFEST, build.log and verify.log. Use a new ARCHIVE path.
Register the emitted archive hash independently, including failed runs.

~~~bash
export PYTHONPATH=bench/vldb/wdbench:bench/vldb:.
python3 -B -m bench.vldb.wdbench.expanded_pack "$OUT" "$ARCHIVE" \
    --collector-sha256 "$PIN" --evidence "$EVIDENCE"
python3 -B -m bench.vldb.wdbench.expanded_pack --check "$ARCHIVE" \
    --collector-sha256 "$PIN" --sha256 "$ARCHIVE_SHA256"
~~~

The replay reconstructs the V3 reference from public evidence, checks the
exact ranked assignment prefix, worker lifetimes, typed labels, worker
clock, coverage and cache observations. Exit 1 indicates audit findings.
Malformed evidence fails closed, including a torn final row or incomplete
sidecar set. Preserve rejected evidence separately. Missing all cache
sidecars is a flagged audit issue. Neither a clean replay nor a zero
collector exit certifies every answer. Report all attempted, unattempted,
invalid, incorrect, unverified, capped and timed-out assignments.

The collector checks store MANIFEST and graph cardinality. Replay binds
both worker hashes and the original importer's identity, six file hashes,
file sizes and build and verification logs to independent evidence. The
two boot commitments encode the Linux UUID with and without its procfile
newline. Only the original collector can check their common preimage.
Archive commitments detect changes after registration. They cannot prove
the provenance of an untrusted collector or that private source files stayed
immutable. This is a single-run audit. Before comparisons, verify identical
store inventories, import identity, boot and cache policy, nonoverlapping
observation windows and fixed arm order across runs. Compare answer bags
by ID across interfaces. Keep embedded and HTTP timings separate and show
their shared verified denominators. Never submit these archives as W1.
