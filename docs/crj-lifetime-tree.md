# Logarithmic peak ratios on sparse forests

The [linked sparse theorem](crj-lifetime-sparse.md) needs a
restriction on the support, the costs or the information available.
Here every endpoint retains at most one unit and the entire
bipartite request tree, including both partner orders, is known in
advance. No deterministic algorithm has a constant competitive
peak ratio if each request reveals its charges only **after**
commitment. A separate distribution also rules out a constant
expected ratio with an oblivious adversary.

The deterministic growth rate is tight. A centroid order gives
`O(log q)` for any `q`-edge forest, arbitrary degrees and arbitrary
monotone endpoint profiles. A [weighted path experiment](crj-lifetime-hubs.md)
also realizes a sharp peak separation on these same support trees
with ordinary paired traversal and a fixed order.

The input objects are abstract monotone lifetime profiles. There is
no claim that each assignment of these charges can be produced by
TripleLight's actual adjacency tapes. Hiding an arbitrary branch of
the support is unnecessary. The theorem does require hiding the
endpoint increments until their own step.

```mermaid
flowchart TD
    subgraph Before
        A[Child result] --> B[Parent result]
        C[Sibling result] --> B
    end
    subgraph After
        D[Publish row token] --> F[Merge at real partner]
        E[Publish column token] --> F
        F --> G[Raise continuing child to one before other drops]
        G --> H[Publish parent at a second real partner]
        H --> I[Drop continuing child after billing]
    end
```

## Upper bound for every forest

View each row and column as a vertex and each real cell as an
undirected edge. Process connected components serially. On a tree
with more than one edge, choose an ordinary vertex centroid. Removing
it leaves branches of at most half the vertices. Reattach a private
copy of the centroid to each branch by its single original edge.
Recursively order each branch, concatenating the results in the
centroid's prescribed **partner order**. A one-edge tree has just
one possible order. A copy is for computing this order only. The
actual shared endpoint progresses without resets through all these
branches, even if an intervening branch takes many payments before
reaching the shared endpoint.

For all non-centroid vertices the entire remaining partner list
lies in a single branch. The one shared vertex sees its partners
in their required order. This proves legality by induction. A
branch with `k` original vertices receives exactly `k` edges
including its link. Thus for `q` edges each subproblem has at most
`ceil(q/2)` edges. Maximum depth `d≤ceil(log₂ q)` follows.

Let `M` be the largest realized single endpoint fee, `P` the
largest sum of the two current cell endpoints' fees just after
growth, and `R` the sum of all final retentions. Each is individually
at most the optimum. Immediately before any refund, every other
positive unfinished endpoint must be a centroid on the active
recursion path. All preceding disjoint branches have finished their
remaining endpoints, and future branches have paid nothing yet.
Unless the component consists of a single edge, the current edge
already includes the last centroid on its recursion path. Hence

```text
peak ≤ P + max(0,d−1) M + R.
```

Only prior drops contribute retention to this estimate. The current
cell is fully charged. This is at most `max(1,d)+1` times the
optimum, improving by one if all retentions vanish.

The [implementation](../bench/vldb/crj/rectangle_proof/lifetime_sparse_forest.py)
receives sorted partner lists. It finds the first vertex above half
in a bottom-up subtree-size pass. No child component there exceeds
half, and the complement is smaller than half. Stable partition of
the ordered edges preserves both local orders in each recursive call.
Linear work per level gives `O(q log(q+1))` time, expected with
the prototype's dictionaries. Lists along a recursion path decrease
geometrically, so working storage is `O(q)` words. This tariff is
separate from the endpoint-only bound. Centroid decomposition is an
established technique. See [Fast Approximation of Search Trees on
Trees with Centroid Trees](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ICALP.2023.19)
for background on that construction and a different search cost.

## Lower bound support

Use a perfect binary tree of height `h≥2` with `L=2^h` leaves,
nodes numbered in heap order from root 1. A node's children are
`2v,2v+1`. The tree prescribes the precedence of publications. The
actual sparse support is a different bipartite tree.

* Give each nonroot node `v` one endpoint `T_v`, a row for even
  nodes and a column for odd nodes. Each leaf also has one private
  zero-cost endpoint on the opposite axis. Put all private helpers
  first and order the `T_v` on each side by decreasing node number.
* Each leaf publishes at the pair of its own endpoint and helper.
  Each internal node `v` merges at the pair of its children's
  endpoints. For nonroot `v`, let `K_v` be the child on the
  opposite axis to `T_v`. Immediately after merging in that local
  order, `K_v` continues to the publication of `v` at `(T_v,K_v)`,
  written with the row coordinate first. No requirement of global
  consecutiveness is imposed. Root 1 stops at the merge.
* Thus each endpoint sees its own publication, then its merge with
  its sibling, and possibly its parent's publication, in this order.
  Its first partner is a helper or a deeper token, its second is a
  sibling, and its third if present is its parent. These are exactly
  the prescribed increasing partner orders. There are no additional
  precedences.

There are `3L/2−1` rows and as many columns, `2L−2`
publications and `L−1` merges. The support has maximum degree
three. Each helper connects to its leaf token, each sibling pair is
joined and each nonroot internal token connects to the merged
subtree below it. It is connected with one fewer edge than
vertices. Every merge follows both subtree publications, and every
internal publication follows its merge.

## Binary profiles and exact offline optimum

At each sibling pair designate exactly one child. Its token costs
one from publication, the other token costs zero then. At every
nonroot merge the continuing child becomes one if still zero. The
other child ends there. The continuing child ends at the parent's
publication. At the final root merge both children end. Every endpoint
drops fully at its last partner, after both increments at that cell
are charged. There is no terminal transient, no negative increment
and no retained output. Once all designations are fixed, the fees
are fixed for every legal interleaving.

Offline process the undesignated child's subtree first, then the
designated one, then the merge and, except at the root, the
publication. By induction a completed subtree leaves only its token
at its prescribed publication cost. There is no positive external
cost when entering the second subtree. Each merge charges at most
two, and each internal publication overlaps at most the continuing
unit. This achieves peak two. One of the two children of the root
is a designated internal node. Its own publication necessarily bills
the unit on that new token and the continuing unit below it before
the latter drops. Thus the optimum is exactly two for every
designation when `h≥2`. Height one costs exactly one.

## Deterministic lower bound

Fix a deterministic policy. In each sibling pair designate the
first child to publish. A merge discloses nothing about another
pair's choice, and the first publication is the earliest point
that could reveal its own designation. Hence the choices can be
recorded as a single input profile and played back with identical
observations and decisions. An algorithm that fails to finish does
not supply a competing schedule.

Consider the instant just before the last leaf publishes. In every
sibling subtree off the path to that leaf, all leaves have published.
If the subtree root has published, it must have been first among
its siblings. Its parent cannot merge until the missing leaf is
paid. Its designated token therefore still holds a unit.

If the subtree root has yet to publish, choose any deepest
unpublished internal node in that subtree. Both its children have
published. Before their merge one designated child holds a unit,
and after it the continuing child holds a unit until the node
publishes. This is precisely why the extra increment at a merge
matters. An uncharged hole between the merge and publication would
allow the schedule to suspend a prepared subtree for free.

These `h` disjoint sibling subtrees require distinct concurrent
units. The ratio is at least `h/2=Ω(log q)` where
`q=3·2^h−3` real cells. The proof permits arbitrary interleaving
and full knowledge of the orientations and support. The deterministic
statement alone says nothing about an oblivious randomized lower
bound.

## Oblivious randomized lower bound

Independently choose a uniform designated child in each pair before
the schedule starts. Fix any deterministic controller. Record one
bit per pair indicating whether its first published child was the
designated one. These bits themselves are independent uniform bits,
despite the adaptive order of the first publications. There is a
bijection between assignment vectors and bit vectors. Given a
desired vector, simulate the controller. Whenever a first publication
is committed, fix that pair's designation to agree with the bit.
No earlier observation used it. Conversely a fixed designation
vector determines one play and one bit vector. The same argument
holds conditional on the random tape of a randomized controller.

Partition the leaves into `2^(h−d)` complete subtrees of height
`1≤d≤h`. In each the probability of all first-publication bits
being one is `p=2^(1−2^d)`. The events for these subtrees are
independent. One such event implies at least `d` live units at
the corresponding subtree's last leaf, by the preceding argument
using just its own internal sibling pairs. Consequently

```text
Pr[peak ≥ d] ≥ 1 − (1−p)^(2^(h−d)).
```

For `d=floor(log₂ h)−1` and `h≥4`, the right hand side tends to
one. The expected ratio under this distribution is at least
`(1−o(1))d/2=Ω(log log q)`. Averaging over fixed input profiles
gives one oblivious instance with at least this expected ratio for
any randomized policy. This weaker lower bound does not establish
the optimal randomized order of growth.

## Checks and related work

The [checker](../bench/vldb/crj/rectangle_proof/lifetime_sparse_tree.py)
constructs actual sorted partner lists and verifies the publication,
merge and transfer dependencies. It enumerates all legal height-two
orders and all fixed designations through height three. The latter
use an independent all-downsets sparse optimum and check that the
first-publication indicator vectors occur exactly once for each
policy. The deterministic tests first assign designations on demand,
then replay their frozen values against the same controller, checking
the entire cell order. The policy named `random` uses a fixed seed
for deterministic replay with choices affected by paid costs.

There are 280 height-two orders. The designation replay at height
14 uses 49,149 real payments. Against the row-tie virtual rule,
the constructed profile costs that rule 8,193 units, the centroid
order eight and offline two. Against the centroid order itself,
the **different** constructed profile costs it 14 units and offline
two. The centroid bound there is 16. The [sparse sweep](crj-lifetime-sparse.md)
also checks centroid prices on all 179 forest shapes from its 327
small supports. Across 1,790 tested profiles with and without
terminal retention, centroid peaks sum to 43,564 and exact offline
peaks to 41,464. These sums are descriptive. The worst-case comparison
uses the theorem above.

```sh
work=$(mktemp -d)
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_sparse_tree > "$work/tree.json"
cmp "$work/tree.json" bench/results/crj-rectangle-proof/lifetime-sparse-tree.json
```

Tree-shaped dependencies and the cost of retaining an input
through its consumer are established topics. For instance,
[Eyraud-Dubois et al.](https://arxiv.org/pdf/1410.0329#page=3)
study tree scheduling under memory and parallel-time constraints.
The [online experiment in Memory-Aware Scheduling of Large Task
Graphs](https://arxiv.org/pdf/2611.36304#page=28) makes readiness
and immediate memory fit available before starting a task.
Here the entire support is available from the start, and the
increment at an eligible cell is hidden until commitment. The
[discussion of realized dense costs](crj-lifetime-balance.md#relation-to-prior-results)
covers adjacent offline models. No general novelty claim for
tree scheduling follows from these comparisons.
