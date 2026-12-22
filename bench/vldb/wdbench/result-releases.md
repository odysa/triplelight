# Optional WDBench release comparisons

The [result-interface protocol](result-interfaces.md) fixes the graph,
request order, reference bags, deadlines, worker isolation and clocks.
Its original `wdbench-results-v1` jobs keep one executable per interface.
The optional `wdbench-releases-v1` path selects a binary at each launch.
HTTP, embedded IDs and owned terms remain distinct measurements.

```mermaid
flowchart LR
    subgraph Before
        A[Frozen question schedule] --> B[Single release and fixed policy pair]
        B --> C[Worker and resource journal]
    end
    subgraph After
        D[Same question schedule] --> E[Launch slot]
        F[Two pinned releases and frozen controls] --> E
        E --> G[Select worker by arm and interface]
        G --> H[Verify process executable and query controls]
        H --> I[Same journal and typed answer checks]
        I --> J[Release-specific replay and report]
    end
```

## Contrasts

The integrated label is `sys1`. Specify one control at installation time.
There is no automatic substitution.

| Control | Interpretation |
|---|---|
| `sysref1` | Primary comparison to a frozen main build with matched compiler settings |
| `fresh1` | Earlier frozen main. Its separate `owned1` binary must have the same source revision |
| `sys1` | Same executable on both sides, with the frozen query flags applied only to the integrated arm |

The first two contrasts can measure both binary changes and runtime
settings. Document any compiler or feature differences. The third
isolates the runtime switches as a group. Use different result
directories for different contrasts. A report accepts only one set of
pins and rejects mixing the original one-binary design with this design.

All jobs open the existing audited `derived-55-v1` disk snapshot.
The [release binder](owned_releases.py) reads the same canonical
`{"build":{...},"query":{...}}` policy as the generated-graph study.
Only query settings enter worker processes. By default the base receives no
`TL_*` settings. The candidate receives the explicit query subset.
The build section is retained to bind the source policy. Readers cannot
change how this snapshot was constructed. A switch that requires a
different file format may have no applicable work.

The collector rejects inherited engine options. On every initial
launch or restart it checks that `/proc/PID/exe` identifies the selected
binary and that the initial process environment contains exactly the
declared `TL_*` settings, four Rayon threads, the launcher's loopback
host and the exact scratch directory for that start. In a delegated
group this is the per-process spill directory. The startup record
stores a digest of the query settings without recording private paths.
The first Linux CI run of this extension rejected all nine live checks.
The harness compared its own two `TRIPLELIGHT_*` fields against the
query-only list. The corrected check verifies both separately and rejects
duplicate, omitted or changed transport controls. Attestation is outside
the request timers. It verifies delivery of the settings. Establishing
operator eligibility or actual selection requires independent diagnostics.

## Reproduction

Build the two source revisions using the [same commands](result-interfaces.md#replay)
and preserve toolchain and feature receipts. For each label supply
`LABEL.tar.gz` with `LABEL/triplelight`, `LABEL/wdbench-ids` and
`LABEL/wdbench-owned`, plus `LABEL.ready` containing the 40-character
source revision and archive SHA-256 separated by whitespace. For the
`fresh1` fallback only, `owned1.tar.gz` may contain `wdbench-owned` at
its root with its own `owned1.ready` receipt. The [installer](owned_install.py)
extracts just the expected regular files. It records the source revision,
archive digest and executable digest of every worker.

Supply `SETTINGS` as a JSON file with string settings, encoded by
`json.dumps(data, indent=2, sort_keys=True) + "\n"`. Pin the digest
`SETTINGS_SHA256` before observing results. The [tests](test_owned_releases.py)
include a training fixture with separate writer and reader options.

Run from the checkout root on a four-thread Linux host with the verified
private query checkout `wd`, existing `store`, delegated cgroup `parent`,
release archives `archives`, new deployment directory `deployment` and
an empty output directory `out`.

```sh
export RAYON_NUM_THREADS=4
w=bench/vldb/wdbench
driver=$(git rev-parse HEAD)
pin=$(python3 -B "$w/owned_install.py" "$archives" "$deployment" \
  --base sysref1 --settings "$SETTINGS" --settings-sha256 "$SETTINGS_SHA256")

run_release_job() {
    local suite="$1" mode="$2" policy="$3" tag="$1-$2-$3"
    python3 -B "$w/owned_bench.py" "$wd" "$store" "$out/$tag" \
      --driver "$driver" --suite "$suite" --mode "$mode" --policy "$policy" \
      --releases "$deployment/releases.json" --releases-sha256 "$pin" \
      --settings "$deployment/settings.json" --settings-sha256 "$SETTINGS_SHA256" \
      --cgroup-parent "$parent" || return 1
    python3 -B "$w/owned_audit.py" "$out/$tag" --pack "$out/$tag.json.gz"
}
for mode in owned ids http; do
    run_release_job gate "$mode" base
    run_release_job gate "$mode" integrated
    run_release_job cohort "$mode" mirror
done
python3 -B "$w/owned_report.py" "$out"/*.json.gz > "$out/report.json"
```

Use `full` with `base` and `integrated` for the 2,658-query passes.
For paired cache probes run `cold124`, `cold125`, `cold129` and
`cold234` with `mirror`. Run only one job at a time. Retain every
partial directory, unequal result and unsuccessful attempt. The
[original protocol](result-interfaces.md) defines which measured
pairs can contribute to cold, repeat or within-interface timing ratios.

## Bound selection on the same release

Use [the derivation script](owned_selection.py) to preserve the original
settings and freeze two new policies. The starting policy must omit
`TL_CRJ_SELECT`. The script adds `TL_CRJ_SELECT=bound` to the query
settings in both files. Only `selection.json` has the additional
top-level entry `"contrast": "selection"`. That tag changes the
control's settings and requires the same `sys1` artifact on both arms.

```mermaid
flowchart LR
  subgraph Before
    Q[Frozen policy] --> G[All query flags on]
    R[Reference build] --> N[No flags]
  end
  subgraph After
    S[One integrated binary] --> C[Original query flags]
    S --> D[Original flags plus bound selection]
    C --> P[Check running executable and settings]
    D --> P
    P --> T[Paired launches with typed bags]
  end
```

| Settings | Control | Base query settings | Integrated query settings |
|---|---|---|---|
| Original | `sysref1` | Empty | Frozen query settings |
| `bound.json` | `sysref1` | Empty | Frozen settings plus bound selection |
| `selection.json` | `sys1` | Frozen query settings | Frozen settings plus bound selection |

For example, the original training file with SHA-256
`92c30ff07eb84c1937552f11475d077c91842e78e1bb545f41e8b95729da1640`
yields `105b933cdb4f4ee840e0776fb3d2c2e492a2261754f5bf3b7dadc00c02ce111a`
for `bound.json` and `a45a09ebf3f9b028a4f1e66f04dc2e08934978b8d55d1e96f1225157b4060d15`
for `selection.json`. Check the hashes against an independently frozen
policy before collecting results.

```sh
python3 -B "$w/owned_selection.py" "$SETTINGS" "$SETTINGS_SHA256" "$policies"
```

Run the [installation and replay](#reproduction) twice, using a separate
deployment and output directory each time. For the first comparison
set `SETTINGS` to `$policies/bound.json` and request `--base sysref1`.
Run `full` with both `base` and `integrated`. For the isolated comparison
use `$policies/selection.json` and `--base sys1`. Run `bound7` with
`mirror`. In each case set `SETTINGS_SHA256` to the digest of that
particular policy. Keep reports for the two contrasts separate.

The [seven diagnostic IDs](owned_protocol.py) come from earlier path
experiments. Four training queries, `c2rpqs/123`, `124`, `126` and `127`,
have independent HDT answer bags. The three controls with existing
membership filtering, `paths/213`, `paths/510` and `c2rpqs/272`, have
independent Jena bags. `bound7` retains their relative order in the
full corpus and uses the full job's answer and time limits, with eight
mirrored launches. Each interface has 56 assigned slots. This is a
targeted diagnostic, so avoid generalizing its ratios to held-out
queries. The full corpus includes these IDs too.

For selector policies the installer checks that `sys1/revision` agrees
with the release receipt and that all three integrated executables
contain the selector key. This catches earlier builds that would
silently ignore the switch. On both arms, after every launch and
restart, the driver reads `/proc/PID/exe` and compares its SHA-256
against that arm and interface. It also checks the executable inode
and all engine controls in `/proc/PID/environ`. Replay requires both
`worker_sha256` and `settings_sha256` in the startup sample only.
These checks are inside startup cost and outside the query clocks.
They establish identity and policy delivery. Proving an actual
bound selection still requires a separate operator diagnostic.

## One corrected executable per interface

The `lex1` comparison pins
[e45735c2](https://github.com/odysa/triplelight/commit/e45735c2af306f3d0c4e53b6ac4f90d841f024e5)
for both arms. It asks how a frozen combination of query settings
behaves on the source containing the RDF term correction. It cannot
isolate the effect of the correction. The older `sys1` cross-release
and selector-only protocols keep their original settings and evidence.

```mermaid
flowchart LR
  subgraph Earlier
    X["sysref1"] --> A["Base"]
    Y["sys1"] --> B["Bound policy"]
  end
  subgraph Followup
    S["One lex1 archive"] --> U["A. No engine settings"]
    S --> V["B. Pinned query settings"]
    U --> W["Warm order AB then BA"]
    V --> W
    U --> G["30 gates and 2,658 attempts per arm"]
    V --> G
    W --> C["Check every independent typed bag"]
    G --> C
    C --> R["Keep all outcomes and qualify repeat pairs"]
  end
```

Follow the release instructions above with `lex1.tar.gz`, `lex1.ready`
and `lex1/revision` in the archive. Use one archive for all three
interfaces. Both arm records must match exactly. On every worker
start or restart we check the running executable digest and process
environment against the assignment. The [new settings](lexical.json)
apply the original twelve `sys1` bound query controls on the integrated
arm. The base has none. The existing store predates this test. Build
settings are empty and no ingest effect is measured.

```sh
export RAYON_NUM_THREADS=4
w=bench/vldb/wdbench
driver=$(git rev-parse HEAD)
SETTINGS_SHA256=dd5886fd875c3d61ceff736149f11316a2850f0e37d681be78bf8800e46061d6
pin=$(python3 -B "$w/owned_install.py" "$archives" "$deployment" \
  --base lex1 --settings "$w/lexical.json" --settings-sha256 "$SETTINGS_SHA256")

# Use run_release_job defined above, retaining every failure.
for mode in ids http owned; do
    run_release_job gate "$mode" base || exit 1
    run_release_job gate "$mode" integrated || exit 1
    run_release_job lex24 "$mode" mirror || exit 1
done
for mode in ids http owned; do
    if [ "$mode" = http ]; then order="integrated base"; else order="base integrated"; fi
    for policy in $order; do run_release_job full "$mode" "$policy" || exit 1; done
done
python3 -B "$w/owned_report.py" "$out"/*.json.gz > "$out/report.json"
```

The collector keeps the 30 original gate requests and their original
references. Each full pass retains all 2,658 questions, including
`c2rpqs/320`. The lexical full and warm suites also verify the
[independent HDT supplement](../../results/wdbench-hdt-tail/answers.json).
Eighteen overlap controls must agree. Add 139 ordinary typed answers,
including `c2rpqs/464`. The normalized blank-node answer for
`c2rpqs/526` stays separate. This yields 1,219 available ordinary
references on the full list and 24 on the warm list. An incomplete
result stays incomplete irrespective of these additional checks.

### Warm follow-up selection

The [24-case selector](owned_lexical.py) takes the union of all newly
delivered answers on HTTP or IDs, the five largest positive matched
clock deltas separately per interface and ten previously active
requests. The baseline report digest is `feb02f71e9b32e32d185fea17add50d1f903e85a92c768a53ad7df8051d7ee5a`.
The [frozen baseline report](../../results/crj-fresh1/summary.json) is public. CI regenerates the selection from its bytes. The standalone VM driver uses the same fixed keys without requiring a second copy of the report.
Selection is post hoc and can exaggerate effects through regression
to the mean. Owned results use the same keys despite having no role
in selection.

| Criterion | Selected labels |
|---|---|
| Gained on at least one interface | c2rpqs/320, c2rpqs/273, paths/201, c2rpqs/6, c2rpqs/152 |
| HTTP losses | c2rpqs/320, c2rpqs/222, multiple_bgps/656, c2rpqs/476, c2rpqs/142 |
| ID losses | paths/213, paths/241, multiple_bgps/357, multiple_bgps/347, paths/277 |
| Earlier active | c2rpqs/234, c2rpqs/129, c2rpqs/133, c2rpqs/125, c2rpqs/126, c2rpqs/143, c2rpqs/124, c2rpqs/132, c2rpqs/127, c2rpqs/123 |

One launch visits the union in frozen full-corpus order. Each query
is issued twice consecutively, with no eviction between or before
requests. Four launches, `A B` then `B A`, yield 192 attempts per
interface. All use 60 seconds plus two seconds grace, 100,000 rows and
32 MiB. The 709,993-row `c2rpqs/143` reference already exceeds that
row budget. Keep it as a censored control.

A repeat comparison requires both attempts to have the same worker
start number and both to match the independent bag, in every launch.
The report preserves all transitions and excluded slots. An additional
`observed_zero_reads` comparison requires both the repeat read-byte
delta and major fault delta to be present and zero on every launch.
Neither test proves universal page residency. The primary first-call
comparison uses the original agreement test and has uncontrolled OS
cache state. Compare the balanced block medians, individual launches
and omissions separately. No result from these selected cases should
stand in for throughput or tail latency of the full corpus.
