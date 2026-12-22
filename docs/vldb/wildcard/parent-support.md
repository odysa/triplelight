# What can an earlier scan tell us about a longer OPTIONAL chain?

For the [three-edge chain](envelope.md), even incomplete information
about how many parents own each predicate can sharpen the interval.
A completed scan of a different query can supply that information.
The following calculation uses existing query receipts only. No new
graph scan, scope change or query-plan decision is part of the study.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    U[Independent subject projections] --> E[Four intervals using predicate totals]
  end
  subgraph After
    E --> P[Retain the independent intervals]
    A[Finished reverse scans from 67 separate two-edge queries] --> H[Distinct parent counts]
    H --> C[Conditional intervals on the native snapshot]
    P --> C
    B[Partial scans in the two race settings] --> D[Additional sensitivity using prefixes]
    H --> D
    P --> D
  end
```

## Bound using support counts

Use the notation and fragment of the [earlier proof](envelope.md#one-branch).
All counts refer to one simple RDF graph. The first edge reaches
a parent `y`, or leaves `y` unbound. The next edges are `q(y,z)` and
`r(z,w)` with their orientations already applied. Let

- `a,b` count first-edge occurrences with missing and present children,
- `m,n` be the exact triple totals of `q,r`, and `N = max(1,n)`,
- `h,d` count the distinct parents of `q,r` respectively.

If `m = 0`, the result has exactly `(a+b)N` rows. Otherwise let
`G` denote the continuation count from an unbound `y`. Write `E(y)`
for the continuation count from a particular bound `y`.

A target of `q` can have at most `h` distinct incoming edges. A
parent with at least one `q` edge has at most `m−h+1` distinct
targets, since all other parents must use at least one edge each.
The total excess of `r` degrees above one is `n−d`. The targets in
a single row can collect this excess at most once.

```text
G = m + ∑ over z of indegree_q(z) max(0,degree_r(z)−1)
  ≤ m + h(n−d)

E(y) ≤ max(N, m−h+1+n−d).
```

The `N` term is essential. A bound child with no `q` match leaves
`z` unbound and the final OPTIONAL can match the entire predicate.
Even when every `r` degree is one, this branch may contribute
`n` copies.

For an interval `L ≤ h ≤ H` and only a lower bound `D ≤ d`, take
`D ≥ 1` if `n > 0` and zero otherwise. All bounds are integers with
`1 ≤ L ≤ H ≤ m` and `D ≤ n`. The upper bound for the whole query is

```text
max over h in {L,H} of a(m+h(n−D)) + b max(N,m−h+1+n−D).
```

The expression decreases weakly with `d` and is convex in `h`, so
these two endpoint evaluations suffice. For the lower bound, use
`am+b` unless `H = 1`. With one parent of `q`, every bound `y`
either uses all `m` edges or receives the fallback `N`. This gives
`am + b min(m,N)`. With no support information the formulas recover
the earlier two endpoints.

Both bounds are attainable when only those quantities are fixed
and predicates can be chosen fresh. For the upper bound let all
`h` parents reach one common intermediate term and put the remaining
`m−h` edges on a single parent to fresh targets. When `n > 0`, put
all `n−D` excess successors at the common intermediate and give the
other `D−1` parents of `r` one edge each. Bind active first children
to the largest row or to a fresh key with no match, whichever is
better. If `n = 0`, omit the final edges. For the lower bound use
disjoint middle targets and final parents. When `H > 1`, give one
parent exactly one edge and place all active first children there.
Otherwise choose between the single row and a fresh key. The
[construction by mass](envelope.md#when-the-bounds-are-attainable)
realizes arbitrary `a,b`. Repeated predicates can restrict the
possible witnesses.

## When the final edge reverses the same predicate

One of the four cases uses `q(y,z)` followed by `q(w,z)`. Here
`n = m` and the nonempty column counts `c_z = indegree_q(z)` give

```text
G = ∑ c_z²,     1 ≤ c_z ≤ h,     ∑ c_z = m.
```

For positive `m`, `E(y) ≤ m` since a row visits each column at most
once. A fresh bound child with no edge attains `m` via the unbound
fallback. Take `h = H`. At least `s = max(D,ceil(m/H))` positive
columns are necessary. Start each at one. Fill one after another to
capacity `H` until all `m−s` extra units are placed. The sum of their
squares gives the sharp upper for `G`. When `H = 1` it is just `m`.

To see the maximum, pad every feasible vector with zeros and sort
in decreasing order. For `k < s` the first `k` entries sum to at most
`min(kH, m−s+k)`, because at least `s−k` other columns are nonempty.
The filled vector attains all these prefix bounds, and its sum is
`m` for every longer prefix. Moving a unit from a smaller column to
an already larger one increases the sum of squares. Equivalently,
for sorted filled and competing vectors `u,v`, summation by parts
in `∑(u_i−v_i)(u_i+v_i)` gives a nonnegative result from the prefix
bounds and monotonicity of `u_i+v_i`. Every feasible vector at a
smaller `h` obeys the same upper bounds. Assign the column entries
cyclically to `H` parents. No column repeats a parent, and since
`m ≥ H` every parent gets an edge. The upper is attainable.

For the minimum use `m` distinct targets. The bound child can select
a single-edge parent when `H > 1`. If `H = 1` every continuation has
size `m`. This gives the same lower formula as above. Without a
positive-column floor beyond one, the maximum squared sum simplifies
to `floor(m/H) H² + (m mod H)²`.

The [exact integer implementation](parent_support.py) and
[exhaustive tests](test_parent_support.py) enumerate all middle
relations with at most three edges on a three-by-three grid. For
distinct predicates the tests enumerate final degree allocations
over six positions, including three independent fresh terms.
For the inverse case the final relation is determined by the middle
one. Every feasible parent interval and parent floor is checked at
four weight pairs. Additional checks cover invalid margins, an
unbound fallback larger than every active row, and an inverse
relation whose support floor changes the maximum.

## Preregistered evidence levels

The [registration](../../../bench/results/wd-chain/support-plan.json)
matches the 67 earlier two-edge assignments to the four longer ones
by predicate and orientation. These are separate original queries.
There are 23 distinct directions among the 67. Sorted by the number
of first and last matches, the four pairs are `(0,34)`, `(2,2)`,
`(3,34)` and `(34,0)`. The last uses the same predicate in reverse.
These are syntax overlaps only. They guarantee no successful scan.

1. The independent baseline reconstructs all four intervals from
   the earlier subject-scan totals and missing-parent masses. These
   are retrospective summaries of the subject run. They cannot
   be presented as predictions made before that run.
2. The separate `forced_finished` comparison uses only previously
   completed reverse scans for other queries. Their observed
   distinct parent counts could be reused for a later query on
   the same snapshot. The replay makes no online execution or
   out-of-sample accuracy claim.
3. `race_only` and `packed_only` use just the corresponding setting.
   `all_finished` includes only completed reverse scans across settings.
   `prefix_only` isolates unfinished reverse traversals within
   otherwise successful queries. `combined` is a post hoc sensitivity
   using every eligible observation. These are separate costs and
   evidence sources. The original native counts remain unmodified.

A reverse traversal that has completed degree reads for `u` owners,
including `v` repeated owners, certifies `u ≤ h ≤ m−v`. Each repeated
owner consumes at least one edge in excess of one. On complete
traversal the owner count is exact. Intersect the bounds across
scans sharing both predicate and orientation. A total mismatch
or an empty intersection invalidates the transfer. To avoid
conditioning the analysis on success, report exposure and failures
over all assigned modes and retain all four targets in every layer.

Only an accepted route with a complete process and a scalar consistent
with the corresponding source bounds can supply observations. No raw
cost from a timed-out or aborted worker is used. Disagreement among
delivered scalars, including the control, blocks this analysis. An
absent trace supplies no observation. The [replay](support_transfer.py)
authenticates the complete subject transcript and native campaign
before merging counters. A conditional interval assumes that the two
mapped sources denote the same graph. It cannot establish an independent
reference, change the historical classification or confirm the identity
of typed bindings.

## Reproduction

Use the private query checkout and earlier subject transcript.
The first command after the tests generates the plan without any
native outcomes. Supply the [original native receipts](chain.md)
only for the final comparison, after publishing their immutable report.

```sh
P=bench/results/wd-chain
python3 -B -m unittest docs.vldb.wildcard.test_parent_support docs.vldb.wildcard.test_support_transfer
python3 -B -m docs.vldb.wildcard.support_transfer "$CHECKOUT" "$OPTIONAL" "$OUT/support-plan.json"
cmp "$OUT/support-plan.json" "$P/support-plan.json"
python3 -B -m docs.vldb.wildcard.support_transfer "$CHECKOUT" "$OPTIONAL" "$OUT/support.json" \
  --native "$NATIVE"
```
