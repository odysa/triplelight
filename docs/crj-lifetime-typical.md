# Exact retained peaks on ordered forests

Let the requested pairs form a bipartite forest with `q` edges.
Each endpoint prescribes its own partner order. A pair carries two
known nonnegative integer increments. Charge both, bill the peak,
then refund any endpoint that finished, leaving its specified
permanent retention. Write `M` for the largest total increment of a
single endpoint and `R` for the sum of retentions.

**Result.** A budget `K` can be checked with a witness in
`(1+q) 2^O(K)` time and space. The optimum and an attaining
schedule take `(1+q) 2^O(OPT)`. In particular this gives a
polynomial algorithm at bounded `M` and `R = O(log(q+2))`,
even with arbitrary degrees and with arrivals late in a tape.
All estimates count arithmetic and addressing on values fitting
a machine word. The search is offline, with the table of increments
already supplied. For [cyclic supports](crj-lifetime-cuts.md)
the number of endpoints paying nothing initially gives a
second parameter alongside the budget.

This is an application of typical sequences. See
[Bodlaender, Jaffke and Telle, Definitions 2.2–2.6](https://link.springer.com/article/10.1007/s00224-021-10030-3)
for extension, domination, merging and compression. For
positive and negative costs on a precedence DAG, see
[Jin et al., Section 2](https://arxiv.org/pdf/2312.13526#page=7).
We need a marked transition in each summary, since the local tree
has arbitrary edge directions. A schedule can mix different parts
of a child subtree with its parent. A connected component need not
have a single source or sink.

```mermaid
flowchart TD
    subgraph Before
        I[Forest of real requests] --> J[Enumerate every reachable subset]
    end
    subgraph After
        S[Split charges and refunds] --> T[Oriented tree of degree at most three]
        T --> P[Two typical sequences around the root event]
        P --> A[Merge at most two children]
        A --> E[Expand a legal order and refund eagerly]
    end
```

## A one-sided degree boundary

In the [mutual-first model](crj-lifetime-degree.md) the first
requests form a perfect matching, `M=1` and `R=0`. Suppose
only the rows have at most two partners. Contract the matching.
Orient each remaining request from its row to the row matched
to its column. Indices strictly decrease and each row has
out-degree at most one. An undirected cycle would give its
largest vertex two outgoing arcs. Thus the contracted graph is
a forest. Expanding each vertex back to its matched edge keeps
that property. The same applies with the axes reversed.

Consequently the optimum is polynomial-time computable when
**one** side has degree at most two and the other has arbitrary
degree. Three on both sides already suffices for NP-completeness
by the explicit query reduction. With two on both sides the
direct path rule there is linear.

## The oriented tree and its balances

Split each request into two jobs. The first adds both increments.
The second subtracts all final refunds there. Give the second
job just the first as predecessor within this pair. For each
endpoint join consecutive requests by an arc from the earlier
refund to the later charge. Every order of the original requests
gives a legal schedule with the same peak by taking consecutive
jobs. Conversely a split schedule can move each refund immediately
after its own charge. This respects all predecessors, can only
lower intervening balances and keeps the pre-refund trial. Each
endpoint's contributions remain nonnegative.

A support component with `a` requests and `a+1` endpoints gives
`2a` jobs with `a + 2a − (a+1) = 2a−1` edges. They are connected
because every incident list is linked. This is a tree of maximum
degree three, with at most two neighbors before each charge or
after each refund. Give all components a single tree by adding a
chain of zero-cost jobs. Include a leading dummy and one more
dummy per component, with an arc from each component's dummy
to a leaf of its tree. The chain can run in full before any real
job and adds no precedence among components. Root this undirected
tree at the leading dummy. Every vertex now has at most two
children.

One cannot generally concatenate optimum component schedules.
For example let two rows each have two distinct private columns.
In each row the first column takes two units and returns them
immediately. The second takes one and retains it. Both rows cost
zero themselves. Taking both first pairs before both second pairs
gives peak two. Taking either complete row first gives peak three.

### Why a subtree may have a negative balance

Reject `K<M` or `K<R` immediately. An endpoint has a path through
all its charge and refund jobs, even if many have cost zero.
Assign its final refund to previous increments up to the refunded
amount. The rest contributes permanent positive increments.
For a rooted subtree `U` let `b` be the sum of the total refunds
of the endpoints whose paths could cross the parent edge. Use
the one connecting endpoint on a consecutive-request edge, both
endpoints on the internal edge of a request and zero on a dummy
edge. In particular `b≤2M`.

Read a global feasible schedule at any cut. Restrict its prefix to
`U` and add the signed prices there.

* If the parent edge points into `U`, the subtree sum lies in
  `[−b,K]`. A refund of a purchase from outside must use the
  parent edge. No outside refund of an inside purchase can use
  the edge in the opposite direction, so the complement is
  nonnegative.
* If the parent edge points out of `U` the sum lies in `[0,K+b]`
  by exchanging the two sides.
* The full tree uses `[0,K]`.

A single pair purchasing and refunding two units illustrates the
first case. Rooting its two jobs at the charge leaves the refund
as a subtree with balance `−2` after its only job. Clipping every
partial sum at zero would discard that legal order.

## A summary with one distinguished step

Record the successive local prefix sums, including zero. Keep
the transition of the subtree root as a distinguished step.
There are two sequences, one through the value immediately before
that step and one beginning immediately after it. Both are
nonempty even for a leaf. Reduce each separately.

1. Coalesce adjacent identical values.
2. If all entries between two nonconsecutive endpoints lie in
   the closed interval between their values, delete the interior.
3. Repeat to irreducibility.

Keep each resulting step's original jobs as a concatenation
of smaller chunks. All concealed local values lie between the
step's endpoints. A flat side can be stored as a single value
and its jobs attached to the corresponding side of the root
step. No root job is deleted.

**Context lemma.** A feasible interleaving may be made to execute
each concealed chunk consecutively. During deletion between
levels `a≤b`, place all intervening outside jobs at the lower
level `a`, just before the chunk. For `a>b` place them at the
end, at level `b`. The outside order stays fixed, and its
intermediate balances only improve. Running the local chunk
consecutively is safe, since its maximum occurs at an endpoint.

These shifts preserve precedence because the only interaction
with the exterior is at the distinguished step and all reductions
stay on a single side. Flat jobs next to that step can move up to
its boundary without cost. Conversely a schedule of summaries
expands directly by running each step's saved jobs in place.
This proves that a representative per summary suffices.

**Optional dominance.** A sequence `A` dominates `B` if values
can be repeated in both to get equally long sequences, aligned
with `A≤B` entry by entry. A grid search checks this in quadratic
time by allowing a step in either index or both, provided the
inequality holds. Drop a summary if another dominates separately
before and after the root step. Indeed one can align both root
steps, hold the new local schedule fixed on outside moves at each
old cut, and use the alignment to advance the new one. Moves of
the new sequence alone run while the old one is fixed. Its
endpoint balances at every alignment are no greater, and all
outside precedences are unchanged. Successive replacements
compose.

### Size

Let a side take its values from an interval of `H` integers.
If it is nonconstant, any occurrences of its global minimum and
maximum must be adjacent. Pick one such pair and suppose it is
increasing. Before the minimum the immediately preceding entry,
if present, is the strict maximum of that earlier prefix. Otherwise
taking an earlier maximum and the minimum would allow another
deletion. Continue backwards by alternating strict extrema of
the remaining prefix. The suffix has the symmetric property.
Consequently the two sets of values on the two sides of the
split between those adjacent extrema, and the orientation,
determine the whole sequence. Each side of that split uses no
value twice. Length is at most `2H` and the number of possible
sequences is at most `H + 2·4^H`. A distinguished summary thus
also has length `O(H)` and `2^O(H)` possibilities. Here
`H≤K+2M+1≤3K+1`.

### Algorithm

Process the rooted tree bottom-up. For each combination of its
child summaries interleave their steps with the one new root job.
Require each child's distinguished step to be on the correct
side of the new job according to their arc. Stop any branch
leaving the current subtree's allowed interval. Mark the new
job, reduce the two sides and keep one representative per
summary. The implementation also removes dominated summaries.

If a full order is feasible, the context lemma allows replacing
each child in turn by a consecutive expansion of some retained
summary, with no new overspend. The parent therefore has a
considered interleaving. Filtering by its interval is valid by
the crossing-refund argument applied to the resulting full
schedule. Induction up to the whole tree gives completeness.
Soundness follows by expanding any final summary and then
returning refunds to their purchase times. Every pair appears
once and each trial fits.

With at most two child summaries the number of interleavings per
combination is `2^O(H)`, including all partial branches. Sequence
reduction, alignment and reinsertion of single steps have only
polynomial factors in `H`. Concatenated witnesses share chunk
references, so saving a representative never requires copying
the whole underlying subtree. This gives the stated decision
bound. The prototype uses dictionaries for exact keys. Even
scanning each table linearly stays within the same exponential
bound.

Start at `max(M,R)`, doubling the search interval until success
then using binary search. No attempted budget exceeds twice the
optimum plus one. The [centroid bound](crj-lifetime-tree.md)
also gives an upper limit of
`R + (max(1,ceil(log₂ q))+1)M` for `q>0`. This proves the
polynomial specialization. The dependence on a binary-encoded
unbounded price or total permanent retention can be exponential.

## Replay

The [implementation](../bench/vldb/crj/rectangle_proof/lifetime_typical.py)
reports an optimum and the complete legal request order.
The [checks](../bench/vldb/crj/rectangle_proof/lifetime_typical_checks.py)
reprice each witness before comparing to a full ideal search.

* The small suite includes all 179 ordered support forests
  on nonempty axes of sizes one through three without isolated
  endpoints. Across 2,043 price profiles, including 1,752 with
  positive permanent retention, both solvers agree. All 148
  cyclic supports in the same domain are rejected.
* Reducing 87,380 integer sequences of lengths one through
  eight over four values produces 112 irreducible sequences,
  with maximum length seven.
* The one-sided degree-two family takes vertices of a binary
  tree in heap order on rows and in reverse order on columns.
  Buy each matched pair, and place one extra demand between
  every nonroot row and its parent's column. Heights one
  through nine have peaks `2,3,4,4,5,5,6,6,7`. The largest
  instance has 1,021 requests.
* The [hidden branch family](crj-lifetime-tree.md) gives a
  different check on larger ordered trees. The largest tested
  instance has 6,141 requests, peak two, and at most two
  summaries retained together at a single node after dominance.

These are logical search counts. The
[receipt](../bench/results/crj-rectangle-proof/lifetime-typical.json)
can be regenerated with

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_typical_checks \
  | diff -u bench/results/crj-rectangle-proof/lifetime-typical.json -
```
