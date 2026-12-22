# One grammar for several sorted orders

Each internal production concatenates a bounded number of children.
Different queries may permute those children. The leaves, the
partitions into subtrees and the stored point set are shared. A
block may contain repeated role IDs. The full triples must be
distinct. [Construction and exact cuts](separable-build.md) address
the case where the whole relation does not admit such a tree.

```text
Before   axial page → expand local values → stable groupings by B and A

Here     sorted S values + counts ┐
         sorted P values + counts ├─ one ordered tree of occurrences
         sorted O values + counts ┘          ↓
                                  reverse branches by role priority
                                       ↙                 ↘
                            ordered leaf access    rank-box counts
```

## The structural hypothesis

Fix m total orders on n occurrences. Number leaves in the first
order. A rooted tree with those leaves has the *common interval*
property when each subtree occupies an interval in every order.
Assume every internal node has between 2 and b children, for
constants m and b. The children are stored in first-order sequence.
Each other order specifies a permutation of those children, possibly
different at each node. Equivalently, concatenating child traversals
in the indicated permutations recursively reconstructs every order.
For b=2 this is a separable multidimensional permutation. Each
pairwise projection for general b has bounded substitution width.
The theorem requires one tree shared by the entire family.

**Theorem.** Given such a tree and its child orders, on a word RAM
with words of order log n bits, there is a representation with
O(n) bits that answers the following in constant worst-case time
for fixed m and b.

* Convert a leaf rank in one order to its rank in any other.
* Count the leaves whose ranks meet a conjunction of arbitrary
  intervals, one per order.
* Given a rank interval in one order and an upper rank bound in
  another, return the largest rank in the second order satisfying
  both, or report emptiness. The symmetric minimum is supported too.

Construction takes O(n) time and O(n) working words given the
decomposition. The hidden constants depend on both parameters.
The bound is compact, with no claim of entropy-optimal redundancy.
The space covers *navigation of the orders*, excluding raw ID
catalogs, external dictionaries and leaf payloads. A version using
O(n) words needs no microtables. First we give this version, then
explain the reduction to bits.

## Context and scope

[Asinowski and Mansour, §1 and Theorem 3](https://arxiv.org/pdf/0803.3414)
define separable d-permutations and characterize forbidden patterns.
[Heber, Mayr and Stoye](https://homepages.inf.ed.ac.uk/rmayr/ALGO2009.pdf)
compute common intervals of several given permutations in linear
time plus output size. [Zhang and Gildea](https://aclanthology.org/W07-0404/)
give linear-time permutation factorization for synchronous grammars.
Those are strong antecedents for the tree model and its construction.

[Chakraborty et al., ISAAC 2024](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ISAAC.2024.17)
give succinct separable-permutation access and inverse queries.
[Kozma and Opler, ESA 2026, Theorem 3 and open questions](https://drops.dagstuhl.de/storage/00lipics/lipics-vol388-esa2026/html/LIPIcs.ESA.2026.92/LIPIcs.ESA.2026.92.html)
support rectangle counts and minima for the much broader class
avoiding any fixed permutation pattern, in O(log log n) query time.
They ask about constant-time counting for that class. Our argument
gives a constant-time bound under the stricter common-tree
hypothesis. It leaves the general open question unresolved. The
particular argument below uses signatures of outside leaves to
skip long paths and a single ancestor jump for rectangle extrema.
No priority claim follows from these comparisons.

## Counting by skipping intervening siblings

For node v, each leaf x outside v is either entirely before or
entirely after v in each order. Its *signature* is the set of
orders in which it precedes v. Write S(v,s) for the count having
signature s, and

    B(v,J) = Σ_{s ⊇ J} S(v,s).

At the root every entry is zero. For each child, inherit its
parent's entries. Add each sibling's whole size to the entry
described by the local orders of that sibling relative to the
child. This accounts for every outside leaf once. In particular
B(v,{j}) is the zero-based start of v in order j. With subtree
sizes and a map from each order's ranks to leaves this already
gives conversion in constant time using linear words.

First count leaves satisfying a set J of inclusive upper ranks.
Replace each rank by its boundary leaf. If an upper rank is
negative the count is zero. Ignore vacuous dimensions. At a
recursive call on node t each remaining boundary leaf lies in t.
With no remaining tests return the whole size. Otherwise set u to
the lowest common ancestor of the boundary leaves. This is also
the LCA of the two extreme boundary leaves in the first order,
or that one leaf when they coincide.

Every x inside t but outside u has constant side relative to all
of u in each order. Thus exactly

    B(u,J) − B(t,J)

of these leaves pass. The subtraction removes all leaves exterior
to t because their side relative to t and u is identical. If u
is a leaf, add one and finish. Otherwise examine its children.
For a child c, discard it when any boundary in another child
precedes c in the corresponding order. All other external tests
are satisfied throughout c. Recurse in c on just the tests with a
boundary there. The nonempty test sets partition J before any
rejections, and there are at least two nonempty parts at any
branching call. Charging the rejected parts too gives at most
2|J|−1 calls with nonempty tests. This avoids walking a tall
comb. At most b children are examined per call. Inclusion and
exclusion over upper ranks gives an arbitrary box with at most
2ᵐ such prefix calls. Constants can be large. One can also sum
leaf weights by storing weighted signatures and subtree totals,
using linear words when totals fit a word.

For two orders the counting rule is particularly simple. The two
boundary leaves either agree, or split at a single LCA. In the
latter case the residual tests within the two child subtrees
are one-dimensional lengths. No range search over point values
is needed after locating the ranks.

## Rectangle predecessor

Use one order as the canonical order for this query and call the
other the target order. Let z be the leaf at the inclusive
canonical upper bound. If z lies in the target interval I, return
it. Empty intervals and out-of-bounds cuts are handled directly.
Otherwise I lies strictly to one target side of z. Let y be the
endpoint of I nearer z in target rank. Take u=LCA(z,y).

In u, the child containing z cannot meet I. Its target interval is
contiguous and excludes y. Check every sibling preceding that child
in canonical order, intersecting its target interval with I. A
range maximum on the array of canonical ranks in target order
returns the best eligible leaf of each nonempty intersection.
Any such candidate in u dominates every possible earlier leaf
outside u.

If no candidate was found, jump to the nearest strict ancestor v
of u where the child toward u has a canonically earlier sibling
on the required target side. This pointer, or absence, is stored
for each node and pair of orders and each side, by a top-down
pass. Check v's preceding siblings in the same way. Every earlier
ancestor without such a sibling is irrelevant. All candidates
beyond v on the chosen side are farther from z in target rank
than the eligible siblings at v, since they are exterior to v.
The chosen endpoint y is inside u. The interval I cannot reach
such a farther candidate without passing through the nearer
eligible sibling. Thus if this second check fails the answer is
empty. If it succeeds the result dominates all higher candidates.
This proves the single-jump bound. Reversing the canonical order
gives a successor. Imposing a second canonical bound needs only
a final comparison, giving rectangle minima and maxima.

## From words to bits

Use a succinct [static range-minimum structure](https://arxiv.org/abs/0812.2775)
on each target array above, with signs chosen for the required
extremum. It returns a position, from which the rank conversion
recovers the value. Do not retain the full arrays. For LCA, use
the n−1 gaps between consecutive first-order leaves. The gap value
is the depth of the node at which its two leaves split. A minimum
depth gap between distinct leaves gives their LCA. All ties here
name the same node. A node with d children supplies d−1 gaps.
A single leaf needs no gap structure.

It remains to support rank-to-leaf, gap-to-node, child navigation,
sizes, signatures and jump pointers without one persistent word per
node. Use a small-tree cover, in the tradition of
[Munro et al.](https://www.wild-inter.net/publications/munro-nicholson-seelbach-benkner-wild-2021.pdf).
The following direct partition is enough.

1. Call a node large when its subtree has at least h nodes, with
   h a sufficiently small constant times log n, rounded up.
   The large nodes form a rooted subtree if any exist. Its terminal
   nodes have disjoint subtrees of size at least h. Consequently
   there are O(n/h) terminals and branching large nodes.
2. A large node with zero or at least two large children forms
   one cluster together with all of its small child subtrees.
   On each maximal chain with exactly one large child per node,
   combine consecutive nodes and their small child subtrees until
   reaching h nodes, then start another cluster. Keep the last
   shorter cluster too. The no-large-node case is one cluster.
   There are O(n/h) clusters, each with at most (b+1)h nodes
   and at most b holes for omitted child subtrees.
3. A cluster header occupies a constant number of words. Store
   signatures and ancestor jumps at its root, hole handles and
   sizes, and an encoding of the local tree with holes, child
   permutations and node types. For fixed m and b this encoding
   takes O(h) bits. Choose h small enough that tabulating every
   encoding and every local query costs o(n) bits and time,
   even allowing polynomial factors in h. Very small inputs may
   use direct tables.
4. For a local vertex, a table returns the contribution to each
   signature from local leaves outside its subtree. Each hole
   outside the subtree contributes its entire stored size to one
   table-designated signature. Add the root's outside signatures.
   The same method gives the subtree size. An ancestor jump is
   either wholly local or the root's stored jump. Child navigation
   resolves a local handle or one hole handle. The earlier-sibling
   test for a jump depends only on the child orders.
5. In any leaf order the leaves local to a cluster occupy at most
   b+1 intervals, because a hole interrupts that order by one
   contiguous subtree. This holds also for the first-order gap
   sequence, with the gaps *inside* a hole deleted. For each such
   sequence, mark starts of its nonempty local intervals in a
   bitvector supporting constant-time rank. An array of O(n/h)
   headers maps the resulting interval number to a cluster and
   local offset. The local table then identifies the leaf or gap
   vertex. A leaf's rank follows from its singleton signature sum.

This uses O(n) bits for all headers, tables, topology and rank or
range structures for fixed parameters. Construction can use
explicit temporary arrays. No microtable has to encode an arbitrary
large subtree size. Each hole influences only a constant number
of additions. This argument gives an asymptotic bound, separate
from an implementation's actual memory accounting.

## Application to a relation block

Take the six lexicographic orders of an RDF triple set. Each is a
strict total order even with ties in a role. For each role store a
sorted catalog of distinct IDs and a bit marking the first occurrence
of each value in one role-leading order. Prefix rank gives the
catalog ordinal, and select gives its interval. Any output rank in
any order identifies a leaf, then the three leading-order ranks and
hence the original IDs. There is no separately stored edge list.
The catalogs cost 64(Dₛ+Dₚ+Dₒ) bits with raw u64 values and the
multiplicities cost three n-bit maps plus rank/select support.
The grammar and its navigation add O(n) bits.

For any ID bound, search the appropriate catalog, then convert to a
rank bound including the whole relevant tie class. Therefore a
three-role range count costs three pairs of dictionary searches
plus constant time, even for a nonprefix mask. Prefix ranges in
a chosen lexicographic order can instead be found by binary search
over reconstructed triples. Every result is then selected by
successive ranks. Multiple blocks require paying all candidate
searches and merging interleaved ordered streams. The single-block
bound does not hide that cost.

With all roles distinct, a fixed ordered full binary tree and
the same three catalogs already allow 4ⁿ⁻¹ assignments. Choose
directions for the last two roles separately at every internal
node, retaining forward order for the first. Each choice changes
the relative order of two leaves across its split and is recovered
by one such comparison. Hence at least 2(n−1) bits can be necessary
besides the sorted catalogs. This sanity check makes no claim to
the optimal constant.

## Checks

[The binary model](separable_ranges.py) uses explicit small tables
and direct range maxima to test the identities. It compares
3,672,510 predecessor queries, 1,660,888 three-order and 3,696,823
six-order prefix counts against direct enumeration on 5,072
distinct order families. The three-order sets use every prefix
length. The six-order sets use empty, middle and full cuts.
[The larger-fanout model](separable_fanout.py) checks 312 further
trees of arity up to six, 400,400 predecessor queries, 46,800
prefix counts and 1,248 cluster partitions, including skewed
trees and two, three or six orders. The models check the query
arguments and cluster bounds. Neither is a measured compact
microtable implementation.

```sh
python3 -B study/fixtures/separable_ranges.py
python3 -B study/fixtures/separable_fanout.py
```
