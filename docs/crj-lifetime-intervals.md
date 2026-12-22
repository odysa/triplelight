# Sparse endpoint lifetimes and directed path-width

Take a sparse set of requested pairs, with a fixed order along
each row and column as in the [lifetime model](crj-lifetime-sparse.md).
On each request both endpoints can acquire nonnegative integer
amounts. Charge the whole live sum after these acquisitions and
before releasing either endpoint. At the final request of an
endpoint refund all but a fixed part of its cumulative amount.
The objective is the minimum possible maximum charge over
interleavings respecting both orders.

**Result.** Deciding this peak with budget `K` is parameter-equivalent
to directed path-width. The reduction to directed path-width uses
at most `2qK` vertices for `q` requests after simple rejections.
The converse works even when every endpoint has at most three
requests and each paid endpoint acquires exactly one unit on
first use. Those prices arise on a single fixed path query under
raw paired traversal. Many endpoints are initially free. The
[fixed-parameter bound with a separate count of delayed endpoints](crj-lifetime-cuts.md)
can therefore carry a large second parameter.

The [all-positive construction](crj-lifetime-positive.md) also
works under all six tested projections, with maximum degree three
and up to five arrivals on an endpoint.

Use the convention `w(G)` equals the largest bag size minus one,
minimized over directed path decompositions of a nonempty graph.
In particular a directed acyclic graph has width zero. The
closely related matching construction of
[Bulteau, Marchand and Ponty, IPEC 2021, Definitions 2–3 and Proposition 4](https://drops.dagstuhl.de/storage/00lipics/lipics-vol214-ipec2021/LIPIcs.IPEC.2021.11/LIPIcs.IPEC.2021.11.pdf#page=6)
uses the bag size itself. Their perfect matching pairs a removal
and an insertion with a precedence dependency. Here a unit
purchase and its refund form such a pair. The work below gives
the transfer to simultaneous two-endpoint operations, a weighted
solver and a bounded-degree construction in the reverse direction.

```mermaid
flowchart LR
    subgraph Before
        J[Requested pairs] --> I[Search all legal subsets]
    end
    subgraph After
        A[Purchase and refund pairs] --> D[Weighted interval constraints]
        D --> C[Independent strongly connected parts]
        C --> O[Introduction order]
        O --> S[Bucket requests by time]
    end
```

## One interval per purchase and refund

In the precedence graph connect consecutive requests at each
endpoint. Add a sink after all real requests. Write `a ≤ b`
for reachability, including equality. Each paid unit has a
purchase request `P` and a refund request `R`. Designate the
earliest units of each endpoint up to its retained amount as
refunding at the sink. This designation has no effect on any
real charge.

Collect all units sharing `(P,R)` in a group with weight equal to
its multiplicity. Each purchase gives at most three groups,
one per endpoint's final request and one for permanent units.
For distinct groups add exactly the directed arcs

```text
i → j   iff   P_i ≤ R_j.
```

Assign each group a nonempty closed integer interval `[l_i,r_i]`
with `l_i ≤ r_j` on every arc. The minimum peak total weight
contained at a single time is exactly the original optimum.

* Given a schedule, use purchase and refund positions, inclusive.
  The sink charge cannot exceed the preceding trial peak.
* Given intervals, shift starts to positive integers. Assign each
  real request `p` the maximum `l_i` with `P_i ≤ p`, or zero
  if there is none. Schedule by this time, breaking ties in the
  original topological order. Times are monotone on every
  precedence. A group live at the trial of `p` started at or
  before that time. Its refund occurs at or after the trial.
  The assigned time of its refund is at most its own `r`, since
  every purchase reaching the refund contributes an incoming
  arc or is the group itself. Thus all live groups fit in the
  current bag. The argument allows simultaneous purchases, two
  refunds at one request, immediate refunds and zero-price jobs.

Replacing each weight by that many unit copies gives the same
optimum. Connect each group internally in both directions and
replicate external arcs across every pair of copies. In any
interval representation all copies in a group have a common
point by pairwise intersection. Shorten all copies to their
common intersection. Every required outside inequality survives
by the all-pairs rule.

Reject if any endpoint total exceeds `K`, since its entire total
coexists at its last trial. The expanded graph now has at most
`2qK` vertices even for binary prices. Empty purchases have peak
zero. Otherwise the question is `w(G) ≤ K−1`. This statement is
about parameter reduction, so expansion may depend on `K`.

## Exact solver without expanding weights

For a group introduction order and prefix `X`, let `W(X)` be
the total weight of members of `X` targeted by an arc from
outside `X`. Each next introduction `v` costs `W(X)+weight(v)`.
Sorting intervals by start proves this lower bound even with ties.
Conversely start each interval at its introduction and end it at
the latest introduction of itself and its in-neighbors. This
realizes the stated price. In the unit case, minimizing the
largest prefix boundary `W(X)` thus gives `w(G)`.

Solve each strongly connected component separately and concatenate
in topological order. Restriction gives a lower bound, and
no earlier component waits for a later one. In one component `V`
use the recurrence

```text
cost(V) = 0
cost(X) = min over v outside X of
          max(W(X) + weight(v), cost(X ∪ {v})).
```

[The solver](../bench/vldb/crj/rectangle_proof/lifetime_intervals.py)
propagates purchase masks along consecutive owner requests in one
topological sweep. It records masks at refund points and transposes
them to build outgoing arcs. With `g` groups, these operations use
`O(q+g²)` mask or arithmetic operations and polynomial storage.
For component sizes `s`, subset weights and target unions take
`O(Σ 2^s)` entries. The recurrence takes `O(Σ s 2^s)` operations
and retains one component's tables at a time. These bounds count
operations on masks up to `g` bits wide and exact sums of the
input prices. They do not bound wall time by treating Python
integers as processor words. The reconstructed order gives a
schedule by bucketing requests as above.

## Reverse direction

Given a nonempty loopless digraph `H`, construct a bipartite
digraph `D` with left vertices `R_v¹,R_v²` and right vertices
`C_v`. Its arcs are

* `C_v → R_v¹,R_v²`,
* `R_v^i → C_u` when `v=u` or `v → u` in `H`.

Then `w(D)=w(H)+1`. For the upper bound replace each vertex in
an order of `H` by the consecutive introductions `R_v¹,C_v,R_v²`.
Between triples the only waiting vertices are the `C_u` for the
current boundary in `H`. During a triple there is at most one
extra waiting vertex, first `R_v¹` and then `C_v`.

Conversely, order `H` by the second introduction of its two
left copies in any order of `D`. Immediately before this second
introduction for `v`, each earlier boundary member `u` contributes
at least one waiting vertex. If `C_u` is present it still lacks
a sender from an unfinished pair. If absent its left copies wait
for it. The vertex `v` also contributes one, since either its
first left copy waits or `C_v` waits for its second. These charges
are distinct. Every proper prefix of the induced order is covered,
and the last boundary is empty.

### Ordered requests implementing D

[The construction](../bench/vldb/crj/rectangle_proof/lifetime_signals.py)
uses primary rows for the left vertices and primary columns for
the right vertices. Each primary pays one unit at its first
request, holds it through its last and then releases it. The
remaining roles never pay. The following description uses
`e` in increasing lexicographic order of source and target
for the left-to-right arcs.

* Give each arc private columns `A_e,B_e` and rows `U_e,W_e`.
  Within each family order by `e`. Place all `A` before all `B`
  below the primary columns, and all `U` before all `W` above
  the primary rows.
* A primary row starts at its first outgoing `A_e`. Each `U_e`
  requests `A_e`, then `A_{e+1}` if that arc has the same
  source, then `B_e`. Thus each `A_e` gets its source or the
  previous `U`, then `U_e`.
* Each `W_e` requests the preceding `B` of the same target if
  present, then `B_e`. The last `W` of a target then requests
  its primary column. The order at `B_e` is `U_e,W_e` and the
  next `W` for this target if present.

Use a disjoint transposed construction for right-to-left arcs,
sharing only the primary roles. Each primary has one opening
and one closing request. Low auxiliary coordinates always precede
primary coordinates, which precede high ones. No role has more
than three requests. Starting at an opening, movement along
`A` and `U` can reach only branches of that source. Every
one of its branches can be reached. After entering a `B`,
propagation is confined to one target up to its closing request.
Closings have no successors. Thus the induced graph on purchases
is precisely `D`. By the interval argument the optimum is
`w(D)+1=w(H)+2`.

### Realizing the prices on raw paired tapes

Use each request once, with distinct row and column terms and
one fresh tag `?w` per request, in the fixed pattern

```sparql
?s :a ?w . ?w :b ?t . ?s :p+ ?t
```

For `:p` give each primary row a private successor and each
primary column a private predecessor. Give each auxiliary row
only a private predecessor and each auxiliary column only a
private successor. All endpoints are active and every requested pair
is negative. Use raw roles, both advances before the next verdict,
and count distinct positive arrivals on retained tapes. Empty
lists pay an end event and create no arrival. The auxiliary role
at every primary opening is fresh, so the primary acquires its
one unit on the first round even as the other side exhausts.
Later rounds can add no further arrival. Release both tapes at
their own last uses. This gives the prescribed profile exactly.
An engine that groups empty roles, elides negative jobs, or tests
one side's exhaustion before advancing the other can change it.

## Checks

```sh
nice -n 19 python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_interval_checks \
  | diff -u bench/results/crj-rectangle-proof/lifetime-intervals.json -
```

[The independent comparisons](../bench/vldb/crj/rectangle_proof/lifetime_interval_checks.py)
give the following [counts](../bench/results/crj-rectangle-proof/lifetime-intervals.json).

* The 3,109 profiles on 327 supports through three by three match
  full legal-subset optimization and direct schedule replay.
  There are 12,142 groups for 17,792 units. The largest component
  has 17 vertices.
* On 1,024 independent copies of a three-request support with
  purchases of `2^40`, the solver represents `2^52` units by
  4,096 groups. The largest component has four vertices and the
  peak is `3·2^40`.
* All 4,165 labeled digraphs through four vertices give precisely
  the required directed arcs and the predicted schedule price
  using permutation search on the input digraph. For 133 cases
  (all through three vertices and every 65th four-vertex mask),
  independent interval optimization agrees. Raw paired tapes
  match the charges over three schedules each, 399 in total.
