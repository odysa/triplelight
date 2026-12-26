# Primary isolated blank references

[Version 3](gap_isolated.py) adds 25 independently checked bags to the
[isolated version 2 reference](gap_bindings.md). All 25 use the original
query on mapped HDT and include 458,124 projected rows in total. The resulting
1,249 reference cases include 1,247 at or below 100,000 rows. The byte cap,
worker limits and successful delivery still matter. Use only with
`run.py --isolated-bnodes`. The ordinary reference remains at 1,223 cases.

The [primary protocol](blank_reference.md) first checked three existing
controls. All matched. The 43 registered targets had the following outcomes.

| Prior independent evidence | Typed | Unsupported blanks | Engine timeout | Client timeout |
|---|---:|---:|---:|---:|
| Jena blank result | 25 | 3 | 0 | 0 |
| Open path | 0 | 0 | 0 | 1 |
| Path length only | 0 | 0 | 9 | 5 |
| Total | 25 | 3 | 9 | 6 |

All 18 refusals and timeouts remain without typed additions. In particular
`paths/143` reached the client deadline. Its separate historical digest
cannot fill a missing original-query answer. The path-first sensitivity
experiment is excluded from this reference.

## Public and private evidence

The [compact receipt](../../results/wd-blank-reference/primary.json) lists all
46 assignments in registration order. A completed case contains its bag size,
typed SHA-256 and number of distinct blank labels. Failures retain their status.
The proof omits query text, result terms, labels, local paths and timings.
Its runtime hash can be reconstructed from the recorded class digests, heap,
JDK and the registered graph and library hashes. Public replay checks each
control and target against the registered counts, gate and protocol. The
private verifier additionally checks the original runtime, sample ledger,
query registration and sealed reference bytes. Recomputing the result digests
from RDF data requires a new graph evaluation.

A separate retrospective comparison covers `multiple_bgps/450`. Its independent
16,069-row normalized digest matches all 19 HTTP and 19 IDs completions in
the [historical packed diagnostic](../../results/vldb-packed-v5). The
[test](test_gap_isolated.py) checks each original archive and answer. This
adds independent evidence for an existing diagnostic result. It leaves
historical attempt statuses and ordinary comparisons unchanged.

```mermaid
flowchart LR
    subgraph Existing
        V2[Isolated V2]
        P[Original-query primary and registration]
    end
    subgraph Added
        P --> G[Verify controls, counts and blank protocol]
        G --> A[25 typed bags]
        G --> X[18 excluded outcomes]
        A --> M[Check disjoint keys]
        V2 --> M
        M --> V3[Isolated V3]
        V3 --> R[Full run audit]
    end
```

## Replay

Run from the repository root. Export requires the pinned WDBench checkout,
the sealed primary directory and the exact isolated V2 file. Use new output
paths. The final command replays the original primary without reading the HDT.

```sh
python3 -B -m unittest bench.vldb.wdbench.test_gap_isolated
WDBENCH="$CHECKOUT" WDBENCH_BLANK_PRIMARY="$PRIMARY" python3 -B -m unittest bench.vldb.wdbench.test_gap_isolated bench.vldb.wdbench.test_gap_pack
python3 -B -m bench.vldb.wdbench.gap_bindings "$CHECKOUT" "$OUT/isolated-v2.json" --isolated-bnodes
python3 -B -m bench.vldb.wdbench.gap_isolated "$CHECKOUT" "$PRIMARY" "$OUT/isolated-v2.json" "$OUT/isolated-v3.json"
```

The V3 SHA-256 is `c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504`.
The [full run audit](gap_pack.md) selects the original generation by digest.
It checks the blank count for every claimed match. Explicit physical policies
remain part of the run identity and do not alter the expected answers.
