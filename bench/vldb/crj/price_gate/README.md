# Offline gate for an unknown posting price

```sh
python3 -B -m bench.vldb.crj.price_gate --case c2rpqs/143
python3 -B -m unittest bench.vldb.crj.price_gate.test_gate
```

This diagnostic reads the [pinned scalar receipts](../prefixes/prices.md).
It uses no graph data, times no queries and changes no worker decisions.
The output states `allocations_recovered=false`. Run the two commands
from the repository root. The test includes a separate synthetic
instance on which the plans themselves can be recovered.

## What the numbers mean

Fix one request, deterministic BFS orders and one certificate model.
For a feasible vector of retained prefixes let E count delivered events
and U count distinct oriented cells. Both include list ends. All costs
are integers. Each cell occurs at most once per root in one role, so
U ≤ E ≤ rU with r the larger role count. Let e and u denote the separate
optima. `quotes[p]` is the exact minimum C(p) of E+pU, including C(0)=e.
The cell-only cut gives u. The archive records these minima without
the corresponding optimizer coordinates.

For a fixed plan or a lottery of plans use the mean cost vector (x,y).
The worst ratio over nonnegative prices, excluding the all-zero price,
is max(x/e, y/u). Every feasible mixed purchase costs at least the same
linear combination of e and u. The two pure prices attain the individual
ratios. If one minimum vanishes, both vanish and the empty plan works.
The ratio is then undefined. A lottery fixes its weights before the price
or coin outcome is known. The evaluator cannot condition its price on
the realized draw. This is a multiplicative ratio, distinct from
additive regret.

### Historical query 143

| Certificate model | Best fixed ratio interval | Best lottery interval | E at price 4, at most | U at price 4, at most |
| --- | ---: | ---: | ---: | ---: |
| Paired | 1.16452–1.40737 | 1.16451–1.23457 | 459,363 | 55,956 |
| Meeting | 1.16569–1.41087 | 1.16567–1.23563 | 458,129 | 55,918 |

Intervals round outward. Use the exact fractions in the output for
comparisons. The two component ceilings may come from different ends of
a support interval. **Every** optimum at price 4 respects both ceilings.
For meeting, the separate best counts among the five recorded schedules
are 551,313 events and 68,446 cells. Both ceilings are strictly smaller.
The comparison includes memo, union and the three weighted schedules.
It excludes relay, seals and methods using different proof rules.

Prices 4 and 16 suffice for the reported lottery upper bounds. Recover
one optimizer at each of these prices, then choose the best point on
their segment using the recovered counts. This permits planning from
the full instance. It gives neither a causal online strategy nor timing
evidence. Inspection, advice, enforcing memory limits and finding the
plans all have costs outside this model.

## Verifying the envelope

The [existing mixed checks](../postings/mixed.py) test concavity,
endpoint slopes and recorded schedules. The [existing portfolio
solver](../corpus_v3_robust.py) optimizes over observed policies. Here
the optimizer vectors are missing. The gate asks which guarantees
follow from the exact scalar costs alone. Linear minimax and mixing
supported plans are standard tools.

* For each sampled p, put E=C(p)−pU. Require E+qU ≥ C(q) for every
  other sample q, U ≥ u and U ≤ E ≤ rU. Intersect and round inward to
  integer U. At the cell-only endpoint set U=u and bound E. Empty
  intervals reject inconsistent data. `supports` gives the two boundary
  vectors per price. The worst attainable fixed ratio on each interval
  occurs at an endpoint. The least of these maxima is a fixed-plan upper
  guarantee. Selecting a worst endpoint per price makes it sharp.
* For any w between zero and one use the linear score
  (1−w)E/e + wU/u. Over a finite cost table, maximizing the minimum
  score over w gives the best lottery ratio by linear minimax.
  At a given w, maximize this score separately within each support
  interval, then take the least of those maxima. This is an upper bound
  for every compatible table. It is attainable by retaining just the
  maximizing vector at each quoted price. Take the largest such bound
  over w. It suffices to check the endpoints and line crossings.
  Restricting this calculation to any two support intervals gives a
  guarantee using only that predetermined pair of optimizers.
* For lower bounds, include all compatible integer costs. At fixed
  U=k take E=max over p of C(p)−pk. Only u ≤ k ≤ e is needed because
  an event minimizer uses at most e cells. This boundary is affine
  between line intersections. Keep the neighboring integers of each
  intersection and the two extremes. For a fixed-plan minimum include
  the neighboring integers of max over p of C(p)u/(e+pu), where the
  boundary crosses the normalized diagonal.

Sharpness here concerns integer cost tables with the stated constraints.
Those extremal tables need not come from graphs. The scalar bounds can
leave substantial uncertainty about an individual graph.

## Recovering an optimal lottery with a cut oracle

Given complete profiles and certificate staircases, `lottery.allocate`
uses the [union cut](../postings/cut.py). Start with the event and cell
minimizers. Query the price tying them. If the optimum ties, interpolate
the two plans until their normalized costs agree. The price gives a
matching lower bound. Otherwise replace the endpoint on the same side
of the diagonal as the cheaper plan. The segment crossing strictly
decreases. A finite set of cost pairs terminates. A minimizing point
on the diagonal needs no mixing. The result supplies plan lengths,
rational probabilities and the supporting integer prices in cell,
event order followed by the optimal scalar cost. The cut implementation
can refuse an oversized capacity.

The 15-vertex test has three disjoint negative demands. All sources
point to one hub with two sinks. Each target has two private predecessor
leaves. Exhausting m sources and the remaining reverse roots gives,
in order, (15,15), (17,17), (19,14), (21,11). Any other proof can be
shortened to one of those choices. The best fixed ratio is 14/11 at
(19,14), which never minimizes a linear price. With weights 11/21 and
10/21 on the first and last points the expected ratio is 25/21.
The independent lower certificate is 2E+3U ≥ 75. This example prevents
using the best scalar support as an exact deterministic solver.
