# Replay after moving the scope check

The [original nested controls](../scope/README.md) and
[compatibility matrix](../matrix/README.md) remain frozen. These later
release checks use their original queries, expected typed bags and limits.
The earlier startup failure stays in its own receipt.

```mermaid
flowchart LR
  subgraph Before
    Q[Frozen controls] --> C[First corrected release]
    C --> E[Embedded typed replies]
  end
  subgraph Added
    Q --> S[Reorganized release]
    S --> R[Fresh tiny stores and workers]
    Q --> T[Structural release including HTTP]
    T --> R
    R --> V[Check complete typed replies]
  end
  E --> V
  A[ARQ and local bag fixtures] --> V
```

| Source and build | Interface | Scope matches | Matrix matches |
|---|---|---:|---:|
| `4f8e296d3c7aba9f972e68018217c4f593dc7f16`, initial correction | IDs and owned, each | 47/47 | 1,092/1,092 |
| `5fb726bc8dbf9309d6bd26a6edef24455a36da2e`, reorganized | IDs and owned, each | 47/47 | 1,092/1,092 |
| `21b20ce9b388f4c7cdcbf27126a7e0c0274c3597`, structural | HTTP, IDs and owned, each | 47/47 | 1,092/1,092 |
| `474dde0c41a6da0a47fcd615e8b4559ccaf54444`, expression scope | HTTP, IDs and owned, each | 47/47 | 1,092/1,092 |

The embedded worker hashes change in the second release. Every scope
receipt and complete ordered matrix digest agrees per interface.
The first two CLIs lacked the server feature, so neither supplies an
HTTP measurement. The third release checks the complete [scope](full-scope.json)
and [matrix](full-matrix.json) packets over all three interfaces.
These are exact deterministic synthetic checks without a timing or
performance claim. A separate panel with fresh UUIDs and blank nodes
still has 28 disagreements in 48 probes per interface on the third
release. None of those probes enters these two denominators.
The fourth release matches all 48 [fresh-expression probes](../fresh/README.md)
on each interface while retaining both complete deterministic answer sequences.
The measured build changed, so binary hashes must also change.

Run at the repository root using `work`, `w3c` and a release folder
`revised` as described in the [original protocol](../scope/README.md#replay).
Use `full` for the third release built with the server feature.
Use `volatile` for the fourth release with the same build settings.
Run both full commands again with that release and a distinct output prefix
to obtain [scope](volatile-scope.json) and [matrix](volatile-matrix.json).
Use a fresh directory for each invocation. The `matrix_archive`
reader reconstructs every individual result.

```bash
set -eu
export RAYON_NUM_THREADS=1
r=bench/results/wd-injection-bounds/integrated
python3 -B -m docs.vldb.injection.scope_probe "$work/embedded-scope" --w3c "$w3c" --embedded "$revised" > "$work/embedded-scope.json"
python3 -B -m docs.vldb.injection.matrix_probe "$work/embedded-matrix" --embedded "$revised" > "$work/embedded-matrix.json"
python3 -B -m docs.vldb.injection.scope_probe "$work/full-scope" --w3c "$w3c" --release "$full" > "$work/full-scope.json"
python3 -B -m docs.vldb.injection.matrix_probe "$work/full-matrix" --release "$full" > "$work/full-matrix.json"
python3 -B -m docs.vldb.injection.matrix_archive "$r/embedded-matrix.json" > "$work/embedded.jsonl"
python3 -B -m unittest docs.vldb.injection.test_integrated
shasum -a 256 -c "$r/SHA256SUMS"
```
