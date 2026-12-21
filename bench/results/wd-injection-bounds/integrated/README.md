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
    R --> V[Check complete typed replies]
  end
  E --> V
  A[ARQ and local bag fixtures] --> V
```

| Source and build | Interface | Scope matches | Matrix matches |
|---|---|---:|---:|
| `4f8e296d3c7aba9f972e68018217c4f593dc7f16`, initial correction | IDs and owned, each | 47/47 | 1,092/1,092 |
| `5fb726bc8dbf9309d6bd26a6edef24455a36da2e`, reorganized | IDs and owned, each | 47/47 | 1,092/1,092 |

The embedded worker hashes change in the second release. Every scope
receipt and complete ordered matrix digest agrees per interface.
Both releases in this comparison used CLIs without the server feature,
so no HTTP measurement is inferred. These are exact synthetic checks,
without a timing or performance claim.

Run at the repository root using `work`, `w3c` and a release folder
`revised` as described in the [original protocol](../scope/README.md#replay).
Use a fresh directory for each invocation. The `matrix_archive`
reader reconstructs every individual result.

```bash
set -eu
export RAYON_NUM_THREADS=1
r=bench/results/wd-injection-bounds/integrated
python3 -B -m docs.vldb.injection.scope_probe "$work/embedded-scope" --w3c "$w3c" --embedded "$revised" > "$work/embedded-scope.json"
python3 -B -m docs.vldb.injection.matrix_probe "$work/embedded-matrix" --embedded "$revised" > "$work/embedded-matrix.json"
python3 -B -m docs.vldb.injection.matrix_archive "$r/embedded-matrix.json" > "$work/embedded.jsonl"
python3 -B -m unittest docs.vldb.injection.test_integrated
shasum -a 256 -c "$r/SHA256SUMS"
```
