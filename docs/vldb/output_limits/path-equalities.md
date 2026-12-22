# Exact output lengths from projections and product identities

This stage keeps the [numeric path audit](path-union.md) intact.
Of 151 secondary assignments, 85 already had numeric sizes from the
larger-heap experiment. The other 66 remain in this denominator.
Five have coincident lower and upper bounds in the separately frozen
[projection study](../injection/projections.md). The original
counter timed out on all five. Preserve those timeouts, exclude the
85 measured assignments and mark the five new values as mathematical
consequences of other answers.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[151 secondary assignments] --> B[85 measured lengths]
    A --> C[66 without this measurement]
  end
  subgraph After
    C --> D[Replay frozen projections]
    D --> E[Five equal lower and upper bounds]
    E --> F[Check earlier thresholds and sizes]
    F --> G[Promote five exact lengths]
    H[Rebuild five product identities] --> I[Verify agreement on two shared results]
    G --> I
    I --> J[Promote three more exact lengths]
  end
```

[The reducer](path_equalities.py) verifies the prior numeric ledger
and recomputes the projection evidence from the same pinned query
checkout. All five new lengths exceed 100,000 rows. Three already
had an independent threshold from the earlier reference engine.
An exact length can improve the strength of the evidence for an
assignment that was already known to exceed the cap. It cannot add
a second exclusion for that assignment.

## Post hoc product identities

Replay the [short product proofs](../injection/equations.md) using
only measured lengths as operands. One proof expands the two products
of tagged alternatives and checks that each multiset of components
has equal multiplicity on both sides. Division requires a known
positive denominator and zero remainder. The [equation report](../../../bench/results/wd-path-projections/equations.json)
supplies five such proofs. Two recover values among the five
projection results. Recheck those for equality and set them aside.
The three remaining proofs cover two conjunctive path queries and
one query with several basic graph patterns.

The product stage includes all 273 assignments without an independent
exact length after the projections. This is an accounting denominator.
Some of those assignments fall outside the algebraic fragment. The
product proofs were found after looking at the available lengths.
Keep the source of each new proof explicit, including any prior
exclusion. None of these proofs verifies individual bindings, resolves
blank-node identity or changes a recorded outcome.

## Results after removing overlaps

The [combined report](../../../bench/results/wd-output-limits/path-equalities.json)
retains all 2,658 assignments. All eight additional exact lengths
exceed the 100,000-row cap. Seven already had an independent
lower bound above that cap. Of the seven, four already had
a threshold from the earlier reference engine.

| Evidence | Independent exact lengths | Independent bounds only | With neither | Proven row exclusions | Including native-only exclusions |
|---|---:|---:|---:|---:|---:|
| Numeric path audit and prior witnesses | 2,380 | 102 | 176 | 1,216 | 1,246 |
| Plus five projection results | 2,385 | 97 | 176 | 1,216 | 1,246 |
| Plus three distinct product identities | 2,388 | 95 | 175 | 1,217 | 1,247 |

The sole additional row exclusion occurs among the original
752 memory refusals in each meeting configuration. Of these,
576 exceed the row cap independently, 30 do so only under
the native snapshot, 134 remain unresolved, 11 have independent
lengths within the cap and one belongs to the separate blank-node
category. The proof concerns delivery. A query that must exceed
the cap may still waste substantial memory before its first row.

## Reproduction

Set `CHECKOUT` as in the [numeric audit](path-union.md). This
computation needs the pinned query source and public evidence,
with no live graph or worker. The same record was obtained with
Python hash seeds 1 and 9.

```sh
python3 -B -m unittest docs.vldb.output_limits.test_path_equalities
python3 -B -m docs.vldb.output_limits.path_equalities "$CHECKOUT" "$OUT/equalities.json"
cmp "$OUT/equalities.json" bench/results/wd-output-limits/path-equalities.json
```
