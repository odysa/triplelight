# A polynomial test for arbitrary routes

The [multiset criterion](ROUTES.md) is finite but can be expensive to
enumerate. A forest of paths gives the same universal answer without
enumerating keys, traces, or assignments of auxiliary labels. This uses
the same assumptions and the same order of quantifiers as that criterion.
In particular, distinct keys of any allowed route are freely available.

## Algorithm

Process whole levels from first to last. Start with one root for each
first-level cache. Each route points to its root. The forest stores only
the caches we **keep** for later tests. Just before processing each new
level, every route points to one leaf. Its history of kept caches is
exactly the path from a root to this leaf.

For each cache $v$ in the new level consider the distinct leaves sending
routes to it. One source leaf is always safe. For **two or more source
leaves**, apply the following capacity test, with $q=c_v$.

* A forest node $u$ is pure for $v$ if every route through $u$ goes to
  $v$ at the new level. Other destinations can occur on a different
  branch of the same tree. A node with several destinations is mixed.
* For the current forest compute, from leaves toward roots,
  $$
  L(u)=\max\left(c_u,\sum_{w\text{ child of }u}L(w)\right),\qquad
  \delta(u)=L(u)-\sum_{w\text{ child of }u}L(w).
  $$
  A leaf has $L(u)=\delta(u)=c_u$.
* For a source leaf $p$, sum $\delta$ over just the pure nodes on its
  path. These form a suffix, possibly empty. Call the sum $\tau(p)$.
  The merge is safe exactly when
  $$
  q\ \le\ \min_{p\text{ sending to }v}\tau(p). \tag{4}
  $$

Stop at the first failing layer. If every test in a layer passes, append
each single-source cache as a new child of its sole source. Routes to
that cache now point to it. **Skip** each safe merge, retaining its
incoming histories separately. Skipping is a proof operation. It does
not change the physical system being analyzed.

This is a well-defined forest update. A source leaf with more than one
destination has no pure nodes on its path. Its sum is zero, so none of
its destinations can be a safe merge. Thus each leaf either stays a
leaf because all its routes go to one skipped merge, or all its routes
move to new children. A previously distinct pair of histories never
collapses.

## Why skipping preserves the tests

Say an earlier kept cache $a$ dominates a later cache $b$ on a particular
route if every catalogue route through $a$ also visits $b$ and
$c_a\ge c_b$. If a target is exposed at $a$, it is exposed at $b$.
Both the number of targets and the number of later nontargets can only
increase on projection from the smaller route set to the larger one.
Likewise if $a$ is oversized then $b$ is oversized.

We maintain two invariants after each successfully processed level.

1. Every skipped cache has a dominating kept predecessor on each of its
   routes. The predecessor can differ between routes.
2. All processed caches satisfy both saturation tests (3) of
   [the proof](PROOF.md) for every input.

The first level is immediate. By invariant 1, skipped ancestors cannot
change membership in $D_v$ or $R_v$ at any new cache, since each required
exposure or oversize condition follows from a kept ancestor. A single-source
cache has identical kept histories for all its incoming routes. If a key
belongs to $D_v$, all earlier keys in $T_v$ do too, by local exposure
being a prefix. Thus its rank in $D_v$ is its full target rank and it
has initial position below that rank as required. Likewise a
nonempty $R_v$ equals $T_v$ with $t_v>c_v$. Both static tests hold.

## The calculation on a path

Fix a merge $v$ and a source leaf $p$. For a pure node $u$ on the path
to $p$, let $S_u$ sum $L$ over the side subtrees leaving that path at
$u$ or below. Include each such subtree once at its root. Then

$$
\tau(p)=\max_{u\text{ pure on the path}}(c_u-S_u). \tag{5}
$$

Use zero for an empty maximum. To prove (5), at the leaf the claimed
maximum is $c_p=L(p)$. In a pure suffix starting at $u$, the maximum
for that suffix is $L(u)-S_u$. Indeed if $w$ is the next path node,
$S_u=S_w+\sum_{j\ne w}L(j)$ where $j$ ranges over children of $u$.
Then

$$
L(u)-S_u=\max\{c_u-S_u,L(w)-S_w\}
         =\delta(u)+L(w)-S_w.
$$

This gives both the maximum and the sum formula by induction. In
particular (4) gives some pure $u$ with $c_u\ge q$ on **each** source
path. Such a kept $u$ dominates $v$, proving invariant 1 for this merge.

To see the meaning of $L$, consider a pure side subtree rooted at $w$.
All its auxiliary keys visit $v$ and so belong to $Y$ in the route
criterion. Suppose each needs some kept cache within that subtree with
auxiliary load no larger than its capacity. The largest possible number
of these keys is $L(w)$. Up to $c_w$ can all use $w$. With more than
$c_w$, none can use $w$ and each must be accounted for in one child
subtree. The children are disjoint, so their maxima add and can be
attained together. The same reasoning at leaves proves the recursion.

## Sufficiency of the test

If a static test fails at $v$, the sufficiency argument in
[the route criterion](ROUTES.md) produces a route $r$ ending this step
at $v$ and auxiliary sets $Y,Z$ satisfying its three conditions.
Use the source leaf $p$ of $r$. Each $Y$ key has an earlier cache
off $r$ with auxiliary load at most its capacity. If that cache was
skipped, invariant 1 gives a kept predecessor for this key having at
most that load and at least that capacity. This predecessor cannot
lie on $r$ because every route through it visits the skipped cache.

In a pure path node $u$ all auxiliary keys must be in $Y$. Their
off-path kept predecessors must lie in the side subtrees below $u$.
They cannot have left the path earlier and returned, since the kept
histories form a forest. The preceding calculation gives $n_u\le S_u$.
But condition 2 of the route criterion requires $q+n_u>c_u$ at every
such $u$. This forces $q>\tau(p)$ by (5) whenever a pure suffix exists.
It also holds trivially for the empty suffix. Thus passing (4) proves
invariant 2. This completes sufficiency for arbitrarily many levels.

## Constructing a violation

Suppose (4) fails. Choose a minimizing source leaf $p$ and a route $r$
from it to $v$. We construct auxiliary keys satisfying the route test
at this layer. All preceding layers satisfy the two saturation tests,
so the canonical first-key deletion witness works here.

If a source leaf feeds multiple destinations, it has threshold zero
and every dedicated source leaf has positive threshold. We can thus
take $p$ mixed in this case. Use one $Y$ via another source leaf and
enough $Z$ via the same leaf $p$ as $r$, going to a different destination.
The $Y$ key uses its own leaf for protection. The $Z$ keys can fill
every kept ancestor along the path to $p$.

Otherwise every source leaf is dedicated to $v$. In each pure side
subtree of the path to $p$, take the full attainable $L$ auxiliary
keys as $Y$. The load is then $S_u$ on every pure path node $u$, and
$q+S_u>c_u$ by (5). If this gives no $Y$ keys, take one via a different
source leaf, using that leaf for protection. If there is any mixed
ancestor, take enough $Z$ via the deepest mixed ancestor, destined
elsewhere, to fill it and every ancestor above it. Such a route exists
by mixedness. These fillers cannot pass through a pure side subtree or
the dedicated leaf protecting the extra $Y$ key.

In either case every $Y$ has the required off-path capacity. The strict
inequality $q+n_u>c_u$ holds at all kept ancestors on $r$. For a skipped
ancestor the same inequality follows by dominance because all auxiliary
keys counted at its dominating predecessor visit it as well. This
constructs the promised witness. Therefore (4) is exact for the first
unsafe layer, conditional on prior layers having passed.

## Implementation

[forest.py](forest.py) performs the test and returns a compressed witness.
Given $D$ levels, $K$ routes and $V$ distinct cache nodes, each layer
requires $O(K+V)$ dictionary and integer operations. A witness is trimmed
using $O(D(K+V))$ additional operations. The overall bound is
$O(D(K+V))$ such operations under ordinary constant-average-time map
access. Capacity sums and witness multiplicities are bounded by sums of
input capacities. The algorithm does not expand them. Extra space is
$O(K+V)$ beyond the $O(DK)$ snapshot of the route table. The count of operations is
polynomial and does not scale linearly with the numerical capacities.

For a single swap memo, include its stable replacement at the root and
also check the separate width requirement in [the memo proof](MEMO.md).
The forest test alone is for stable caches.


## What the topology alone determines

An incoming history is equivalent to a distinct route prefix through
the preceding physical level. This holds inductively. When all tests
pass, a history that goes to a skipped merge has exactly one destination,
so omitting this destination loses no distinction between prefixes.
A history going to kept children records each different destination.

This gives two different answers depending on how capacities are chosen.

* **Refinement** is necessary and sufficient for safety under every
  positive assignment. At the first merge of two distinct histories set all
  earlier capacities to one and the merged capacity to two. Use
  $A=B=(a,b_1,b_2)$ with $a$ on one history, the two $b$ keys on the
  other and $F=(b_1,b_2)$. Common ancestors send the whole scan, the
  branch for $a$ stops it, and the branch for the $b$ keys sends both.
  The merge goes from zero misses to three. This argument uses the
  freedom to choose the capacities.
* **A safe assignment exists** unless a route prefix has two
  destinations, one of which also receives a different
  prefix in that layer. This would force a mixed source leaf at a merge,
  giving threshold zero if all prior layers passed. In the absence of
  this obstruction, every merged source leaf is dedicated. Its own
  capacity contributes to (4), so any capacities nonincreasing along
  routes suffice. In particular equal positive capacities work.

For example, with at most two caches per layer a third distinct route
cannot appear in a safe catalogue. At the first split producing a third
history the splitting prefix needs two destinations of its own and the
other prefix needs at least one more. This explains why a panel with
three distinct routes across binary levels can contain only failures.

### Increasing an intermediate capacity can invalidate the guarantee

Take a common four-slot cache, two one-slot branches and a common
two-slot sink. Both thresholds at the sink are three. Increase just
the first branch to three slots and the second branch's threshold
becomes one. The previous universal guarantee fails. In the new
configuration take $A=B=(a_1,a_2,a_3,b_1,b_2)$, assign each letter
to its own branch and omit $a_1$. The sink goes from zero target
misses to three. The comparison concerns the deletion guarantee across two runs. In fact
both target counts fell in this particular example.
