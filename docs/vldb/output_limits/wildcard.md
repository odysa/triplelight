# Delivery limits after dependent OPTIONALs

Of 2,658 WDBench assignments, **1,269** now have independent
proofs that they exceed 100,000 rows. Another 30 exceed the cap
only under native snapshot witnesses. Retain the original denominator,
all worker outcomes and the 1,211 successful historical comparisons.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Independent numerical and symbolic results] --> B[1217 independent exclusions]
    B --> C[1247 with native evidence]
  end
  subgraph After
    D[73 OPTIONAL intervals] --> E[69 over cap]
    E --> F[17 already independent]
    E --> G[52 new independent exclusions]
    B --> H[1269 independent exclusions]
    G --> H
    H --> I[1299 with native evidence]
  end
```

## Reconciliation

The [registered study](../wildcard/observations.md) isolated its
effects on an earlier subject-only ledger. The [cumulative report](../../../bench/results/wd-output-limits/wildcard.json)
applies the same observations after the [eight exact identities](path-equalities.md).
Of the 69 new over-cap proofs, 17 already have independent support on
this later ledger. All 52 additions are joint memory refusals.
One can be proved by first-edge mass alone. The remaining 51 depend
on continuations after missing edges. Check every overlap against
both ends of its interval. One collapsed interval upgrades a prior
threshold to an exact answer size.

| Cumulative measure | Before | After |
|---|---:|---:|
| Exact independent lengths | 2,388 | 2,389 |
| Threshold alone | 95 | 146 |
| No independent length or threshold | 175 | 123 |
| Independently above cap | 1,217 | 1,269 |
| Additional native-only exclusions | 30 | 30 |
| Maximum row-eligible assignments under independent proofs | 1,441 | 1,389 |

The last line is a ceiling. Bytes, time, memory, unsupported blank
nodes or a comparison error can reduce it. A measured length gives
no proof of individual RDF bindings.

In both meeting configurations, 628 of the 752 memory refusals
have independent over-cap proofs. Another 30 have only native
evidence, 82 are unresolved, 11 have independently small ordinary
lengths and one has a blank-node restriction. All original status
codes remain unchanged. These measurements cannot establish which
operator caused a memory refusal.

## Information and magnitude

A separate [integer bound](../wildcard/marginals.md) asks how much
can be inferred without correlations between missing edges. Reprice
the same 73 assignments. The six added validation requests stay out
of these projection counts. The table shows sums of guaranteed rows,
not estimates of runtimes or exact bag sizes.

| Allowed observations | Local projections | Continuation totals | Row exclusions | Sum of floors |
|---|---:|---:|---:|---:|
| First edges only | 73 | 0 | 5 | 2,837,016 |
| Also use globally empty continuations | 73 | 24 | 5 | 2,837,016 |
| Each first edge promoted separately | 149 | 24 | 69 | 604,971,133,089,188,994 |
| All subset promotions | 154 | 24 | 69 | 2,911,926,950,478,268,163,278,000 |

The last five logical projections improve two lower bounds and add
**zero** row exclusions at this cap. These calculations reuse the
same physical pass. A smaller logical input set alone does not
demonstrate cheaper execution.

A [post hoc concentration check](../../../bench/results/wd-wildcard/magnitude.json)
explains the difference in totals. A single three-branch result
accounts for more than 99.9999% of the final summed floor.
Removing the two largest terms still leaves a guaranteed
2,307,980,407,240 rows across the other 71 assignments. The median
individual floor across all 73 is 2,683,722,182. The mean would
badly misrepresent a typical query.

The three-branch case also separates numeric widths. Its local
projection uses 15 bits. Its lower bound needs **82 bits**, and
the upper bound fits in 84 bits. Any exact result therefore needs
more than an unsigned 64-bit count. All 73 upper bounds fit in
128 bits. This observation is specific to the sampled questions.
A general implementation must still check every multiplication
and addition for overflow.

## Replay

First follow the [mapped graph acquisition](../wildcard/README.md#replay).
Rebuild the preceding ledger from the pinned checkout. Supply the
unmodified private projection transcript. The public tests require no
graph. Two independent Python hash seeds agreed on both reports.

```sh
python3 -B -m unittest docs.vldb.wildcard.test_marginals docs.vldb.output_limits.test_wildcard_union
python3 -B -m docs.vldb.output_limits.wildcard_union "$CHECKOUT" "$OUT/private" "$OUT/merged.json"
cmp "$OUT/merged.json" bench/results/wd-output-limits/wildcard.json
python3 -B -m docs.vldb.wildcard.magnitude "$CHECKOUT" "$OUT/private" "$OUT/magnitude.json"
cmp "$OUT/magnitude.json" bench/results/wd-wildcard/magnitude.json
```
