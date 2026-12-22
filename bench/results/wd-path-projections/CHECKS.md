# Checking the frozen interval predictions

Of 29 symbolic equalities committed before acquisition, **24 had a
subsequent accepted numerical answer and all 24 matched**. Seven of
these checks repeated an earlier exact length. The other 17 were new
to the input reference pool. No interval was violated in the 408
comparisons. The remaining five equalities were secondary assignments
that timed out. They remain unmeasured.

| Frozen group | Assigned | Measured | Finite upper bound tested | Equalities tested | New equality tests | Unmeasured equalities |
|---|---:|---:|---:|---:|---:|---:|
| Typed controls | 24 | 24 | 17 | 3 | 0 | 0 |
| Historical count only | 306 | 299 | 203 | 11 | 7 | 0 |
| Secondary | 151 | 85 | 53 | 10 | 10 | 5 |
| Total | 481 | 408 | 273 | 24 | 17 | 5 |

The three control equalities were all empty. All 21 other tested
equalities were positive. Six focus equalities relied on the retry
stage. Of 295 finite bounds, 22 still have no measurement. Of 408
measured sizes, 135 have no finite upper bound in this method. The
stronger twofold cover tightened five upper bounds, and all five have
a numerical check. None produced a new equality on this panel.

The five additional symbolic proofs represent 642,420,190,266 bag
occurrences from three C2RPQs and two paths. All exceed 100,000 rows.
Three already overlap Jena row thresholds. Deduplicate these assignments
against prior threshold and structural studies before counting any
new exclusions. They add **no** evidence to the remaining eight
incomplete embedded counts on the original ledger.

## Separation of evidence

The [prediction release](https://github.com/odysa/triplelight/commit/a61cfa38bc9cf65236af614c04eb3c647080dce2)
fixed the 481 intervals and all 29 equalities before the mapped path
run on 22 December. The input assignment and the proof sources precede
that run. Earlier native length observations motivated the experiment,
so this is a held-out comparison against the new path interpreter only.
The prior archive is a consistency check subject to selection.

```mermaid
flowchart LR
  subgraph Earlier
    A[Original typed and direct lengths] --> B[Freeze projected intervals]
    A --> C[Freeze assignment]
  end
  subgraph Independent_check
    C --> D[Run HDT path counter]
    D --> E[Require controls and exact receipt]
    B --> F[Check every available interval]
    E --> F
    F --> G[Separate new symbolic equalities]
    F --> H[Retain uncovered and failed attempts]
  end
```

A measured match confirms a numerical length. It does not witness
agreement of term labels or multiplicities of particular bindings.
A projected equality with no accepted measurement remains a symbolic
deduction conditional on its independent source counts and the query
transfer proof. These separate lines of evidence can share the graph,
the mapping and the earlier references.

## Replay

The [checked release](checked.json) uses only the [separate 1,280 MiB
diagnostic](../wd-cardinality-paths/RESULTS.md) after all 24 control
lengths agreed, including one retry. The preregistered 768 MiB process
failed and supplied no accepted size. No prediction changed a search
limit, assignment or query text.

Use the [same pinned WDBench checkout](../wd-cardinality-paths/README.md).
No graph files or worker process are needed. The comparison rebuilds the
final earlier source pool, witness proofs, interval digest and equality
assignments before joining them with the measured sizes. These commands
also retain the original [source-pool ablations](README.md).

```bash
set -euo pipefail
r=bench/results/wd-path-projections
p=docs.vldb.injection
shasum -a 256 -c "$r/SHA256SUMS"
shasum -a 256 -c "$r/checked.SHA256SUMS"
python3 -B -m unittest "$p.test_projection" "$p.test_projection_comparison"
python3 -B -m "$p.projection_report" "$source" | cmp - "$r/frozen.json"
python3 -B -m "$p.projection_comparison" "$source" | cmp - "$r/checked.json"
```

The [comparison API](../../../docs/vldb/injection/projection_comparison.py)
exposes `counts(source)` for the five symbolic-only additions. It
rejects any disagreement. Keep the earlier measured numerical lengths
and the typed answer ledger in separate columns.
