# Exact peak on cyclic request supports at small budgets

Take `q` distinct requested pairs with fixed endpoint orders,
integer increments and final retentions as in the
[forest model](crj-lifetime-typical.md). Here the support may
contain any number of cycles. Call an endpoint delayed if it
receives zero on its first request, including endpoints that
never pay anything. Let `d` count delayed endpoints.

For budget `K` and `h=K+d+1`, the supplied solver takes

```text
(1+q)² 2^O(h²) time and (1+q) 2^O(h²) space.
```

It either rejects or returns a complete legal schedule with
trial peak at most `K`. The dependence on `q` can also be
made linear using an external undirected cutwidth algorithm
with a slightly larger exponent, as explained below. With
positive first increments only the budget is needed as a
parameter. The [degree-three hardness reduction](crj-lifetime-degree.md)
has this property.

For arbitrary numbers of delayed endpoints, the
[directed interval reduction](crj-lifetime-intervals.md)
identifies the parameterized problem with directed path-width.
Its solver depends exponentially on the largest strongly
connected component of the purchase graph.

This is an application of established techniques for cutwidth.
[Giannopoulou et al., Sections 1.2 and 5](https://arxiv.org/pdf/1606.05975#page=4)
discuss compression and iterative insertion for ordinary
undirected cutwidth. [Bodlaender, Jaffke and Telle, Section 2](https://link.springer.com/article/10.1007/s00224-021-10030-3)
give the typical sequence operations. The additional accounting
here preserves oriented precedences, joint pre-refund trials,
weighted edges, final retention, and the cost of exposing
initially unpaid roles.

```mermaid
flowchart LR
    subgraph Before
        F[Forest] --> T[One marked edge to the exterior]
    end
    subgraph After
        G[Arbitrary support] --> S[Split and weight the precedence graph]
        S --> B[Mark all links to unscanned jobs]
        B --> I[Insert next job in legal gaps]
        I --> R[Reduce each unmarked segment]
    end
```

## Exact charges on a directed graph

Make two jobs per request, a charge followed by a refund. Link
consecutive requests of each endpoint from refund to charge.
Job IDs are topological, with the two jobs of a request
consecutive. Give each connecting arc the total increments paid
by its endpoint through the earlier request. Give the internal
arc between the two jobs of each request the sum of both
endpoints' totals through that request. Put a permanent weight
on the refund job equal to the retention of all endpoints
finishing there.

For any prefix of a topological order the price is the sum of

* the weights of the arcs crossing the cut, and
* the permanent weights of the jobs in the prefix.

Indeed, each opened and unfinished endpoint occupies one link
in the chain of its requests. Two endpoints can share an
internal link, with the exact sum as its weight. Each finished
endpoint contributes its retention. The cut immediately after
a charge includes every acquisition even at a singleton role.
An interleaved refund can always be moved immediately after
its charge without violating dependencies or increasing the
maximum. The optimum is therefore exactly the least possible
peak of this graph price.

Restricting a topological order to an induced subgraph can only
remove costs at corresponding cuts. Any omitted vertices between
two retained ones can be crossed on either side of the observed
cut, since an arc internal to the induced subgraph retains the
same side information at both ends.

## A scan can disagree with every legal service order

Take any permutation for processing the split jobs in the
solver. At a prefix `X` of this scan mark all jobs of `X` with
a neighbor outside it, in either direction. Suppose at most `b`
jobs are ever marked. A state is a legal **service order** of
the subgraph induced by `X`, represented by

1. its sequence of induced prices including the initial zero,
2. each marked job's identity and the step at which it runs,
3. references expanding each step to the original jobs.

Between marked transitions, reduce the sequence to a typical
sequence. Adjacent equal prices coalesce, and a stretch between
two prices enclosing every intermediate one collapses to its
endpoints. A flat segment containing jobs retains one zero-change
step to carry them. Equal summaries need only one witness.
Dominance by repetition alignment can discard more summaries
when the marked order agrees, testing each gap separately as
in the [single-marker proof](crj-lifetime-typical.md).

To insert the next scanned job `v`, all its earlier scanned
neighbors are still marked. Try every gap after its known
predecessors and before its known successors. Use **induced**
prices. A newly included arc contributes its weight between
its two endpoints in this new service order, and permanent
weight at `v` contributes from `v` onwards. Equivalently add
the arc weight to the source job's signed increment and subtract
it at the destination, independently of the gap chosen. Reject
above budget. Drop obsolete marks, mark `v` if necessary and
reduce again.

**Why compression is exact.** No hidden job inside a reduced
stretch can touch an unscanned job. With outside work held
fixed throughout the stretch, the exterior and crossing costs
are constant and expansion is safe. Conversely, in any feasible
full order move all intervening outside work to the cheaper
end of the stretch, in its original relative order. Each
outside job then sees an internal price no higher than before,
with identical mark status and exterior work. The consecutive
internal jobs see their highest price at an endpoint whose
original cut was feasible. This also proves the validity of
dominance, since any repetition alignment preserving the marks
keeps the exterior costs at aligned cuts unchanged. Thus some
retained representative always extends any feasible prefix in
the sense needed at the next scan step. Induction proves both
directions of the decision procedure.

Each unmarked gap has length `O(K+1)` and at most `2^O(K+1)`
possible summaries, by the typical sequence bound. With at most
`b` marked transitions and their permutation this gives at most

```text
2^O((b+1)(K+1+log(b+1)))
```

states. Per scan job, gap trials, copying references, exact
deduplication and pairwise dominance tests all fit the same
asymptotic bound, even using deterministic comparisons. The
prototype uses dictionaries. Unpacking one surviving witness
takes linear time using shared concatenations.

## How the solver obtains a narrow scan

Introduce jobs one by one in topological ID order. Retain a
feasible order for the preceding induced subgraph. Append the
new job last. If this already meets `K`, keep going. Otherwise
use the appended order as a **scan** and run the preceding
decision procedure on the larger induced graph. Failure
certifies failure on the full graph by restriction.

In the previous feasible order a cut has at most `K` crossing
arcs of positive weight. A zero-weight arc crossing the cut
can be assigned to a delayed endpoint it carries. Each endpoint
has a path through its ordered requests and thus crosses a
topological cut at most once. The induced subgraphs here are
topological prefixes, so the path in any such subgraph is also
a prefix. Hence at most `d` zero-weight arcs cross. Appending
one job introduces at most two additional incoming arcs across
any old cut. Every marked job uses at least one crossing arc.
Thus `b ≤ K+d+2` even when the appended order is over budget.
At most `2q` scans each use at most `2q` jobs. This gives the
stated time and space bounds with no external layout solver.

A second route uses the undirected graph underlying the split
jobs. Every feasible solution witnesses undirected cutwidth at
most `K+d` by the same crossing count. Use
[Giannopoulou et al., Theorem 2](https://arxiv.org/pdf/1606.05975#page=4)
to reject or supply a scan with at most that many crossing
edges, regardless of orientation. The directed scan can then
run just once, giving `(1+q) 2^O(h² log(h+1))` time including
the external call. This is a theoretical consequence. The code
implements incremental insertion and can also accept a supplied
scan.

## Checks

The [solver](../bench/vldb/crj/rectangle_proof/lifetime_cuts.py)
and [checks](../bench/vldb/crj/rectangle_proof/lifetime_cut_checks.py)
use the same integer trial model as the full ideal search.
There are 327 supports with no isolated endpoints on axes
of one through three vertices. The 3,109 profiles include
retained charges, zero fees and concurrent refunds. We test
the exact optimum and, when positive, one less, repricing every
returned witness. The 24,068 decisions include iterative
compression and scans in forward and reverse topological
order. We also use random permutations on at most five cells.
The largest retained table in this suite has 1,260 states.

For five [mutual-first examples](crj-lifetime-gate.md) the
incremental solver confirms the formula at the threshold and
rejects one below it. Even the five-bit example with optimum
four visits 84,670 insertion gaps across both decisions. These
are costs of the search itself, separate from the peak of a
returned schedule.

Recreate the [receipt](../bench/results/crj-rectangle-proof/lifetime-cuts.json)
from the repository root.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_cut_checks \
  | diff -u bench/results/crj-rectangle-proof/lifetime-cuts.json -
```
