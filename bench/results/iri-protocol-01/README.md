# Replicating the repaired BI11 panels

This is an opt-in experiment on synthetic data. For **original observations**, see
[the repaired comparison](../iri-cross-01/) and [the earlier A/B study](../iri-times-01/).
A new registration produces separate, private evidence. Never append it to either series.

## Fast offline check

Run from this directory with CPython 3.12 or 3.14 and Bash.

```sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh --overlay
```

The optional flag also checks the installed [source overlay](../iri-lanes-01/second.diff).
Neither command launches workers, downloads data or requires a Git history.
The checks cover all schedules, controls, typed answers, mocked launches, receipt
mutations and substitutions including a rehashed driver. They do not exercise
compilation, store reconstruction or live acquisition.

## What gets registered

| Panel | Templates | Treatments | Workers |
|---|---|---|---:|
| A | types4, types3, feature7 | stock, inactive, ids, postings, ordered | 450 |
| B | types4, feature7, feature3 | ids with four cursor settings crossed with fence off/on | 720 |
| C | types4, feature7, feature3 | ids, fence, span, decode, gather | 450 |
| D | types4, types3, feature7 | ids, ordered, postings crossed with default, checked, gather | 810 |

Each panel rotates treatment order across the native ID worker, native owned-result
worker and loopback HTTP. Every cell has a guard before, eight timed blocks
and a guard after. A worker receives the same request twice, first and repeat.
The plan assigns 3,888 timed calls and 972 guard calls. Startup includes readiness
validation. The first request does not imply a cold OS cache. Keep the clocks for
each mode, the outer wall interval and startup separate. Preserve failures,
unissued requests and both guards. A guard failure before timing blocks the
timed sweep. The run budget is 1,800 seconds per panel.

[The contract](kit/contract.json) pins canonical JSON projections of the four
post-repair plans, including all jobs in order, policies, budgets, child environment
and Jena references. [The enrollment check](kit/enrolled.py) lists the exact fields.
The D-aware controller also reproduces the A–C projections. The template replaces
the original private enrollment and version and requires eight blocks.
The original controller manifest digests for A–C and D respectively were
`faa8804f1573c7b3b3b5bb612d2fdbfd7849ff716102f78ace24708e9208cdeb` and
`e4a5b03242dd1d2e88c6517808e1d2cb3ee21c97da5a54a5c224f0851c03fc85`.

All candidates use **second.diff alone** on `adb91d49fff6a42568c1b910b3c25a908b6ee5b0`.
The unchanged stock executable in A came from `e2bd37c96d01721388d3878f0d349fba43295bdf`.
Stock and inactive therefore differ in source history too. Use the inactive arm
for a within-build comparison. [The overlay history](../iri-lanes-01/) documents
the first variant's callback failure and the structural checks. Neither overlay
is a deployment recommendation. A successful audit validates answers and
launch settings. Actual route use still requires independent diagnostics.

## Explicit fresh experiment

Use an otherwise idle macOS host, a complete local clone containing both commits,
Rust 1.100.0 with Cargo dependencies already available offline, and a **new**
private scratch directory outside the packet and clone. Reserve space for two
local clones, release targets, 13,974,446,481 bytes of N-Triples, external sort,
the final snapshot and captures. Run in Bash from this directory. Set `REPO`
to the full clone's absolute path first.

```sh
set -eu
umask 077
PY=python3.12
run() { "$PY" -IBS -Werror "$@"; }
W=$(mktemp -d)
printf 'Private output in %s\n' "$W"
run prepare.py "$W" build stock "$REPO"
run prepare.py "$W" build candidate "$REPO"
run prepare.py "$W" generate
CLI="$W/stock/target/release/triplelight"
RAYON_NUM_THREADS=2 "$CLI" build-disk /dev/stdin "$W/base" \
    --orders=4 --build-external --build-memory-mb=1024 --parallel-load=2 < "$W/bi11.nt"
"$CLI" verify "$W/base"
run prepare.py "$W" bind
PIN=$(run fresh.py "$W" freeze)
printf 'Registration %s\n' "$PIN"
```

The [public reference recipe](../merge-crossover-01/) uses stock
`bench/vldb/workload.py` and `gen_bsbm(scale=11)`. [graph.json](kit/graph.json)
commits the generator, emitted stream and six complete physical files for
101,277,080 triples. With an existing byte-exact reference copy at `$W/base`,
skip generation and building the store. Keep verification. Fresh enrollment
must match every size and SHA-256 plus the original header and sampled PSO
directory. The six full hashes come from the independent reference image.
Shared manifest, sizes and sampled directory alone cannot establish historical
byte equality of every file. If regeneration differs, **stop** and preserve
the mismatch. Never replace these references with observed hashes.

The build helper checks Git trees before and after compilation, records return
codes and binds all three new binaries per role. Historical executable digests
are provenance only. Local paths and toolchains may change the bytes. Receipts
are consistency checks under a trusted local toolchain, without remote attestation.
Binding changes only `base.json`, its constant in `pins.py` and the driver's manifest.
Freeze verifies the four common enrollments before acquisition. Record the printed
pins independently. Keep all generated files private, including host and file
identity checks, process receipts, responses and logs.

Run A, B, C and D serially under that registration, with no other performance
work. Repeat this block once per panel, changing `PANEL`. Declaring exclusivity
is the operator's responsibility. The driver lock only serializes this copy.

```sh
PANEL=A
rc=0
close=$(run fresh.py "$W" acquire "$PANEL" --pin "$PIN" --exclusive) || rc=$?
printf 'Exit %s close %s\n' "$rc" "$close"
audit_panel() {
    run fresh.py "$W" audit "$PANEL" --pin "$PIN" --out "$W/audit-$PANEL" "$@"
}
if [ -n "$close" ]; then audit_panel --close "$close"; else audit_panel; fi
test "$rc" = 0
```

After the series, run `run prepare.py "$W" recheck` to repeat full content,
binary and template checks. Require the initial binding digest. Retain all
errors and partial closures. Absence of a close pin permits only recovery.
Never retry into an existing plan. Do not combine failed sessions with fresh ones.

The [four Jena 5.4.0 fixtures](kit/jena/) use the 4,477,080 triples on the
required predicates. The ledger binds the original graph and exact sent query
bytes. Replay checks the projected typed bindings against enumeration and closed
forms, including duplicate counts and complete order. This reuses the provided
ARQ answers. It neither executes Java nor rechecks the original projection from
scratch. The accompanying capture manifest commits additional private capture
artifacts without distributing them.
