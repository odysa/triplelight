# Three role orders suffice for six sorted views

Suppose there is one lexicographic order L_X per role X in a
distinct RDF triple set, with X as its primary role. Choose either
tie priority independently for each role. Suppose each pair of
these three orders admits a common interval tree of bounded arity.
The three trees can differ. The [rank selection result](separable-selection.md)
gives pairwise rank conversion, two-axis box counts and selection
in either order. Each service uses O(n) bits. A single simultaneous
tree on all three roles also suffices and additionally gives
arbitrary three-axis box counts and selection.

```text
Earlier    one common tree required across SPO SOP PSO POS OSP OPS

Now        L_S ───── L_P       pairwise rank operations
             ╲       ╱                  ↓
                L_O       fixed-role intervals + filtered selection
                                        ↓
                              any of the six output orders
```

**Theorem.** With these pairwise structures, three role catalogs
and three run-start maps, ranks in all six lexicographic orders
can be converted to occurrences and back in constant time.
All fixed-prefix and next-coordinate range counts, seeks and
ordered visits take constant time after a constant number of
role dictionary lookups, plus constant delay per output. The
navigation takes O(n) bits beyond the distinct raw ID catalogs.
The claim applies within one block. Combining separate blocks
still needs filtering and possibly merging.

This result concerns a sufficient structural condition for static
constant-time rank operations. The [Ring](https://doi.org/10.1145/3448016.3457256)
already supports multiple graph orders in compact space and is a
direct prior for avoiding six separate triple indexes. The
[earlier interval argument](separable.md) discusses separable
permutations and the stronger generality of pattern avoidance.
There is no priority claim for the idea of using three orders.

## Translation with ties

A row is a leaf, identified for instance by rank in L_S. Role
catalogs hold distinct sorted values. Mark the start of each ID in
the corresponding leading order. Rank and select on these maps
give the ID of a leaf and both endpoints of its run. Runs and
intervals use zero-based half-open ranks.

Request a row by rank i in any order XYZ. Locate the X run [l,r)
containing i in L_X. Both orders have the same run boundaries.
Within this run, L_Y orders by Y then Z because X is fixed.
Select rank i−l in L_Y restricted to the given L_X interval.
This gives exactly the row requested. Conversely the XYZ rank of
a known leaf is l plus the count in the L_X run and the L_Y
prefix strictly before that leaf. This works through all equality
patterns, including one huge tied primary role and singletons.
No inverse of an unstored arbitrary permutation is assumed.

## Ranges

For no fixed role, X bounds become one interval in the requested
XYZ order. Its length gives the count. Translate individual
ranks as above. With only X fixed, intersect its L_X run with
the Y range in L_Y and select in L_Y order.

With X and Y fixed and Z restricted to a range or singleton,
write L_X as XBC. Intersect X's run in L_X with the B interval
in L_B. Here B is either the fixed Y or the ranged Z. The hits
form one contiguous interval in L_X, since B is its second
role. Find that interval by counting and selecting its first
and last hits, returning immediately if empty. Intersect this
new L_X interval with the remaining C interval in L_C. Selecting
in L_X now has the desired order because only Z may vary.
The same procedure handles a complete triple. Thus two different
pair structures can be used successively without a three-axis
range-selection primitive. It is essential that all structures
represent the same occurrence identities.

## Strict separation from a six-order tree

Use L_S=SPO, L_P=PSO and L_O=OSP. For n=2m with m≥2, label leaves
1 through n in increasing distinct subject order. P is zero on
1 through m and one elsewhere. Assign distinct objects so that
in OSP the leaves are

    1, n, 2, n−1, 3, n−2, …, m, m+1.

SPO and PSO are identity. A binary common tree peels off the
indicated alternating extremes. All nonsingleton common
intervals of identity and OSP are suffixes of that displayed
sequence. Indeed a contiguous segment of length at least two
begins with the two extremes of the remaining values. To be
contiguous in identity it must contain every remaining value.

POS is instead

    1, 2, …, m, n, n−1, …, m+1.

Any nonsingleton suffix after at least two removals still
contains m and m+1, but omits n, which is between them in POS.
The only nonsingleton common intervals of all six orders are the
whole set and the set omitting leaf 1. A common tree for all six
thus needs a node of arity at least n−1. The three selected
orders need only arity two.

There is a separate packet-count separation even with arbitrary
caps removed. Concatenate g copies of the three rows

    (0,0,2), (1,0,0), (2,1,1)

after offsetting the three roles by (3i,2i,3i) in copy i.
All orders agree across copies. Within each copy, PSO and SPO are
identity and OSP is 231 in one-based positions, so one common
binary tree suffices globally for the three chosen orders.
However POS is 213 inside each copy. There is no pair of
adjacent leaves common to identity, 231 and 213. Heredity forces
at least one internal cut per copy for six-order binary trees.
Cut immediately after the first two rows of each copy. The pieces
inside each resulting packet are singletons or pairs, with all
orders agreeing across copies. This achieves exactly g+1 packets.

For the chosen three canonical tie orders the binary compiler
needs only the signs of P and O decreases across a split. A
nondecrease includes equality. A reversal requires strictly
decreasing cross pairs. Unlike the six-order condition, a tied
coordinate may occupy only part of a mixed split. The same
[stack proof](separable-build.md) applies with the three
comparisons. The [original worker](separable-wire.md) retains
the stronger six-order requirement. Its frozen results do not
measure this relaxation.

## Tests

[The role oracle](separable_roles.py) uses explicit tiny arrays
for the pair operations. On every subset of a binary cube and
all eight independent choices of leading orders, the 2,048
instances pass 49,152 rank round trips and 545,280 prefix/range
checks against direct sorts. It additionally verifies both strict
families for every m and g from 2 through 24.

```sh
python3 -B study/fixtures/separable_roles.py
```
