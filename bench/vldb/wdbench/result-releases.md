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
Only query settings enter worker processes. The base receives no
`TL_*` settings. The candidate receives the explicit query subset.
The build section is retained to bind the source policy. Readers cannot
change how this snapshot was constructed. A switch that requires a
different file format may have no applicable work.

The collector rejects inherited engine options. On every initial
launch or restart it checks that `/proc/PID/exe` identifies the selected
binary and that the initial process environment contains exactly the
declared `TL_*` settings and four Rayon threads. The startup record
stores only a digest of those query settings. Attestation is outside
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
