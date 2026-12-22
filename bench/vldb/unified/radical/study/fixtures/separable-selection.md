# Selecting a rank inside a box

This strengthens [the interval-tree result](separable.md). The
[three-role consequence](separable-roles.md) gives a smaller
structural sufficient condition for all six RDF orders. These
are static word-RAM results. The original binary page worker
uses simpler bounded navigation.

```text
Before    upper-rank intersections → count        two axes → predecessor
Now       mark exterior boundaries in all axes
                     ↓
             O(m) compressed paths → counts before and after each path
                     ↓
              skip weighted edges → select sibling → requested leaf
```

**Theorem.** Fix m total orders sharing one ordered interval
tree of maximum constant arity b, with n leaves and no unary
nodes. Given the tree and child permutations, one can build in
O(n) time with O(n) working words an O(n)-bit representation
that returns the kth surviving leaf in any one order after
intersecting arbitrary rank intervals in all m orders. Time
is constant for fixed b and m. The structure supports count,
minimum, maximum and rank conversion as well. Selection here
is by rank in a filtered output order. Empty and out-of-range
queries return absence.

The model uses words of Θ(log n) bits with the ordinary static
fusion-tree primitive. We use the small-tree cover, signature
counts, child access, rank conversion and LCA of the earlier
proof. [Bille, Nekrich and Pissis, SWAT 2024, §§3–4](https://drops.dagstuhl.de/storage/00lipics/lipics-vol294-swat2024/LIPIcs.SWAT.2024.14/LIPIcs.SWAT.2024.14.pdf#page=4)
give underpinning results on size-constrained weighted ancestors,
including bitvector and small-set predecessor primitives in
Lemmas 2–3. We adapt their heavy paths and top/bottom division.
Here the signatures accumulate downwards, can be large even at
leaves, and we must fit in bits. The needed size bound is on
increments. There is no general predecessor or unrestricted
permutation claim.

## A monotone crossing primitive

For each leaf outside a subtree rooted at v, form its signature
of orders preceding that whole subtree. Fix a predicate on
signatures requiring some axes before and others after.
Let A(v) count the outside leaves satisfying it. There are at
most 3^m noncontradictory predicates. For parent u and child v,

    0 ≤ A(v) − A(u) ≤ size(u) − size(v),

where size counts original leaves. Old outside leaves retain their
signatures. The new contribution consists of entire siblings.
A(v) is available in constant time from the earlier signature
counts. Given a descendant z and integer q in (0,A(z)], find the
unique edge u→v on its root path satisfying A(u)<q≤A(v).

### Inside clusters

Use the earlier partition into connected clusters of O(log n)
nodes each with ≤b holes. Contract each cluster to its root,
forming a skeleton of N=O(n/log n) vertices. The increment
inequality telescopes on each skeleton edge. Suppose z belongs
to a cluster with root r. If q>A(r), find the crossing locally
on r through z. Otherwise find the crossing on the skeleton
path to r. If that edge is C→D, locate the crossing inside C
on the path through the exit to the root of D. Include that
exit as a possible answer. Its incoming edge is a real tree edge.

For each local vertex on the indicated path, subtract A at the
cluster root. The difference is a count of local qualifying leaves
plus the sum of the sizes of a subset of holes. Each exterior
hole either contributes its full size or zero, determined by
the local shape, child permutations and the signature predicate.
A hole toward the vertex contributes zero. The same rule works
for the exit vertex itself. For each of the at most 2^b subsets,
subtract its total and the root contribution from q. Clamp the
remaining integer to [0,L+1], where L is the number of local
leaves. A local table returns the first vertex on this path
with exactly that subset and at least the requested local count,
or absence. The earliest returned vertex is the lower endpoint
of the crossing. The local encoding, path endpoint, predicate,
subset and clamped threshold need no large hole sizes inside
the table. Taking a sufficiently small logarithmic cluster
constant makes all tables o(n) bits and preprocessing time.

### Skeleton in O(N) words plus O(n) bits

Let w=Θ(log n), small enough for w-bit masks and standard
constant-time rank/select. The top tree consists of skeleton
vertices with more than w **skeleton vertices** in their
subtrees. Its terminal subtrees are disjoint, so it has at
most N/w leaves. The remaining maximal bottom trees have at
most w vertices each.

For each bottom tree, sort its vertices by (A, preorder index).
Store a predecessor structure for the distinct A values with
their starting positions, and a word mask per vertex indicating
all its ancestors in the sorted list, including itself. When
the bottom root's parent is absent or has value below q, find
the first A≥q and the first ancestor bit from that position.
This is the shallowest qualifying ancestor, also on repeated
values. Otherwise continue from the top parent. Bottom indexing
takes O(N) words. Even comparison sorting costs O(N log n) time.

Partition the top tree into heavy paths by following a child
of greatest **top-tree** subtree size, breaking ties in canonical
order. A root path meets at most 1+floor(log₂ N) paths. Every
heavy path ends at a top leaf. For each such leaf store the list
of heads on its path and a small predecessor structure returning
the last head of value strictly below q, coalescing equal keys
at their deepest indices. Total size is O((N/w) log N)=O(N)
words. Each set has O(log n) keys.

To search for the crossing to a top vertex, continue its heavy
path to the associated leaf and query that list. The desired
head exists because A(root)=0<q. By monotonicity it is still an
ancestor of the original vertex. Search that head's heavy path
for its first value ≥q. If it exists and is ancestral to the
target, return its incoming edge. Otherwise return the incoming
edge of the next listed head. Indeed the threshold was not
reached before leaving the chosen path, and that next light edge
ends at a value ≥q. Ancestry uses skeleton preorder intervals.

For a heavy path with head h store the nondecreasing offsets
A(v)−A(h). Its span is at most size(h) by the increment bound.
Summed across heads, these **original leaf counts** are at most
n(1+floor(log₂ N)), since a leaf lies below a chain of heads.
Storing all spans in unary directly could cost Θ(n log n) bits.

Instead, divide offsets into quotients by w and residues.
For every quotient from zero to the last, store one 1 per vertex
in that bucket followed by a 0 delimiter, supporting constant
rank/select. The total number of bits is O(N + n log N/w)=O(n),
including the empty buckets. Each nonempty bucket stores a
w-bit mask of present residues and a compact list of the first
vertex index for each present residue. The first vertex in a
bucket points to these fields. Lists and masks take O(N) words.
For a threshold offset, use delimiters to find the start and end
indices of its quotient. Select the least present qualifying
residue by the mask and recover the first corresponding vertex.
For a miss, the end index already points to the next nonempty
bucket's first vertex, or the path end. Thresholds beyond the
span immediately fail. No dictionary of empty buckets is needed.
These structures and their rank support can be built by linear
scans. All ancestor work is repeated only a constant number of
times across signature predicates.

## Ordered decomposition and selection

Use half-open rank intervals. For a nonempty interval [l,r) in
each order, mark the leaf just before it if l>0, requiring the
answer to **follow** the mark. Mark the leaf just after it if
r<n, requiring the answer to **precede** this mark. There are
at most 2m marks. Multiple constraints may use the same leaf.
A marked leaf cannot itself be an answer.

At a subtree root t with no active marks, the entire subtree is
one output segment. Otherwise let u be the LCA of its marked
leaves, found from the extreme canonical ranks. Between t and
u, every sibling off this path is wholly before or wholly after
all marks in each constrained order. Its eligibility is exactly
the conjunction of the active directions on its signature
relative to u. Contradictory directions make these off-path
siblings empty, without eliminating the search inside u.

Split that predicate into F and R by requiring precede or follow
respectively in the requested output order. The contribution
before u has length A_F(u)−A_F(t). The contribution after u has
length A_R(u)−A_R(t). Contradictory predicates have zero counts.
If u is a marked leaf, nothing inside qualifies. Otherwise visit
its children in output order. A mark in another child resolves
by that local comparison and rejects the entire visited child
on a violation. Pass only contained marks into the recursive
call. There are O(m) branching pivots and marked leaves since
each nonterminal pivot separates its marks between at least two
children. Thus O(bm) output segments suffice, including unmarked
subtrees, and summing their lengths gives the count.

Select the segment by subtracting lengths. An entire qualifying
subtree is immediate by its starting output rank. In a path
segment let k be a zero-based index within it. Eligible siblings
before u occur in increasing path depth. Find the crossing for
q=A_F(t)+k+1 on the path to u. If its edge is v→c, subtract
A_F(v)−A_F(t) from k. The remaining offset is within the
qualifying siblings at this edge. For siblings after u the
depth order decreases. Use q=A_R(u)−k and subtract A_R(u)−A_R(c)
from k. Within an edge both cases still use **forward output
order**. Test the at most b siblings by their local directions,
subtract whole eligible sizes, and return the indicated leaf
by its rank inside the selected subtree. The crossing counts
exclude the path child itself. This proves constant selection
time without materializing filtered arrays.

## Independent checks

[The path model](separable_selection.py) checks 33,114 boxes,
including 18,252 empty results, and all 52,547 selected leaves.
The before, after and full-subtree cases contribute 15,079,
12,246 and 25,222 respectively. It uses direct ancestor walks.
[The crossing model](separable_ancestor.py) tests the separate
ancestor algorithm on 384 skeletons with arbitrary bounded
increments. It checks 15,167 bottom, 428,299 heavy and 9,654
light answers, plus 15,201 within-cluster inversions against
explicit threshold searches. It uses explicit Python structures
and binary search for the small-set predecessor primitive. These
are functional checks of the proof, without succinct space or
speed claims for Python.

```sh
python3 -B study/fixtures/separable_selection.py
python3 -B study/fixtures/separable_ancestor.py
```
