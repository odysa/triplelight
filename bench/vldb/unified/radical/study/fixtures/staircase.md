# A single order of two-axis RDF staircases

The rectangular subject grammar can pay one occurrence per edge
even on the identity matrix. An n-by-n identity has n edges,
n nonempty rows and n nonempty columns. No two cells share a
rectangle of present cells. The alternative grammar uses one initial
cell and n−1 diagonal advances. It also represents a changing sequence
of adjacent rows whose labels drift one step at a time.

```text
Earlier   subject intervals × label intervals → rectangle incidence
                                            → two incidence orders
Here      occupied cells → unit steps → disjoint chains in one order
                         row stab → increasing chain → increasing label spans
                       label stab → decreasing chain → increasing subject spans
```

The physical order has to work for **every** row and column at once.
An argument for two paths seen at a single coordinate would not rule
out a cycle of comparisons across different coordinates.

## A joint order for every cover

Take subject ranks x and distinct (predicate,object) ranks y in their
unsigned lexical orders. Cells are distinct RDF triples. A chain is
a sequence of occupied cells with successive differences in
{(1,0),(0,1),(1,1)}. A chain cover here always partitions the cells.
Straight line interpolation gives disjoint plane curves. Unit horizontal
and vertical segments meet only at integer endpoints, a diagonal
stays in its own open unit square except at endpoints and all
diagonals have the same slope. For each chain its row and column
supports are intervals. Any nonempty intersection with a fixed
coordinate is a consecutive run on the other coordinate.

**Theorem.** There is one ordering of the chains such that restricting
it to those active on row x gives increasing label intervals, and
restricting its reverse to those active on label y gives increasing
subject intervals. No subdivision of any chain is needed. This holds
for all covers, including nonoptimal ones.

**Proof.** Define A before B for distinct chains whenever points a in
A and b in B satisfy a.x ≥ b.x and a.y ≤ b.y. The single-coordinate
comparisons are a subset of these constraints. Use clock t=x+y along
each interpolated curve. Each curve is a continuous graph x(t) over
its closed time interval and both coordinates are nondecreasing.
Where two time intervals overlap their x order is strict and constant,
because coincidence in x and t would give the same point.

Suppose there is a directed cycle and take a shortest one. Let B be a
member whose finish T is earliest. For any other member A define its
representative at T to be A(T) if available and its first point
otherwise. All finish at or after T. For an incoming comparison A
before B the representative has x ≥ B(T).x and y ≤ B(T).y, with at
least one strict inequality. To see this, if A starts after T then
A.start.y ≤ a.y ≤ b.y ≤ B(T).y and the clock inequality forces a larger
x. Otherwise use the comparison witnesses. For t(a) ≤ t(b) compare
the curves at t(b) using x monotonicity. For t(a) > t(b) compare at
min(t(a),T) using y monotonicity. Both curves exist at the chosen
time. The strict x order persists to T.

The mirror statement for B before C holds by exchanging x and y.
Hence the two neighbors either coincide, impossible by strictness,
or the representatives imply A before C. This gives a shorter cycle,
a contradiction. Topologically sort just the necessary comparisons.
Comparing successive chain IDs within each row in increasing y and
within each column in decreasing x suffices by transitivity. Both
edge sets are generated in one row-major scan, retaining the last
ID per column. There are at most 2N comparisons for N occupied cells.
A chosen tie among unrelated chains affects neither logical order. ∎

Both monotonicity and noncrossing matter. Allow a jump and take
A = (0,0),(1,3) and B = (0,1),(1,2). Row 0 demands A first and row
1 demands B first. The four vertices are distinct and the segments
cross. A path containing only the endpoints of a jump can also leave
holes in an axis projection.

## Construction

The [planner](../../stair/cover.rs) merges the row-major cell stream
against each of its three unit translates with monotone fingers. No
extra sort is needed **once** the cell ranks are assigned. Put the
outgoing slots of the cells on the left of a bipartite graph and the
incoming slots on the right. Any matching gives a cover. Each accepted
link has one predecessor and one successor slot and strictly increases
x+y, so a directed cycle is impossible. Conversely any cover gives
such a matching. With N cells and M matched links the count is N−M.

**Two allowed steps.** For fixed translations a<b in lexicographic
order each component alternates between left coordinates spaced by
b−a, with right coordinates interleaved after translating by a. The
steps between distinct left vertices of any alternating traversal must
be consistently b−a or a−b. Each vertex has degree at most two, so
there is no cycle. In the row-major scan take the first available
right neighbor, preferring a. This is exact in each component. The
earliest left vertex's smaller available target has no other remaining
left neighbor. When only one target remains, assigning it now costs
at most the one later assignment to it. Remove the chosen vertices
and induct. All components can be interleaved without effect.

**Pair** tests all three two-step families. After each matching it
also connects free endpoints using the omitted direction and keeps
the best result. This linear pass saves at least 2M*/3 links, where
M* is the unrestricted optimum. Deleting the least common direction
of any maximum matching leaves at least that many links in one
tested family. The bound concerns saved links. Chain counts and byte charges
can behave quite differently.

**Exact** additionally applies shortest augmenting-path phases to
the filled solution. It minimizes chain count in O(N√N) time and
O(N) words. Both modes subsequently assign the common order above.
These bounds exclude dictionary construction, navigation and image
encoding. They imply no optimum for actual storage, query costs or
resident memory.

## Checks and prior art

[The independent small-graph tests](../../stair/cover/tests.rs)
compare all 65,536 four-by-four graphs with augmentations using a
separate quadratic neighbor construction and all three omitted
directions. Pair loses on 72 graphs with maximum shortfall one link.
The same tests enumerate all 12,901 three-by-three graph and cover
pairs, including nonoptimal covers, and check both projected orders.

[Har-Peled and Jones, §3.1.1](https://vga.usask.ca/cccg2020/papers/Some%20Geometric%20Applications%20of%20Anti-Chains.pdf#page=4)
already derive nonintersecting monotone geometric chains via matching.
They allow general comparable pairs and optimize the geometry to
prevent crossings. Here the unit steps enforce noncrossing on every
feasible matching. The bipartite reduction and
[Hopcroft–Karp phases](https://doi.org/10.1137/0202019) are established.
[Monotone subdivisions](https://doi.org/10.1137/0218056) already
use chain ordering for point location. The question here is whether
one order suffices for reporting both directions of an isolated
RDF cell cover and whether it pays for its navigation. The theorem
is a self-contained sufficient condition, without a priority claim.

## A linear gap after greedy completion

For i=0,…,r−1 translate these six cells by (2i,2i).

```text
A=(0,0) B=(0,1) C=(1,1)
D=(1,0) E=(2,1) F=(3,1)
```

The optimum has two chains, ABCABC… and DEFDEF…. One chain cannot
include both B and D. A prime denotes the next translate if present.
The three seeds in row-major order have the following assignments
after filling, directly by substitution at each translated row.

| Omitted step | Assignments | Chain count |
|---|---|---:|
| (0,1) | A→D, B→C, D→E, C→A′, E→F | r+1 |
| (1,0) | A→B, D→C, C→A′, E→D′, final C→E and E→F | 2r |
| (1,1) | A→B, B→C, C→E, E→A′, F→D′, final E→F | r+1 |

Thus even with the completion pass the ratio on chain count is
unbounded, despite the lower bound on saved links. This family
is tested up to 12,000 occupied cells.

## Physical design

The [index](../../stair/mod.rs) accepts sorted SPO on 64-bit hosts.
Collapse adjacent duplicates. Keep S subjects with the compulsory
unit gap removed, the [guarded predicate catalog](predicates.md),
one O per PO label and the OP-to-PO permutation of all D labels.
Construction adds a sort of the input pairs, a lookup per distinct
triple and an OP sort. D may equal N. This permutation can therefore
be expensive even before indexing chains.

For K chains in joint order keep two K-element anchor columns and
K+1 boundaries into two bit streams of length L=N−K. The boundaries
start at 0 and end at L. Equal successive boundaries denote a
singleton. Each stream records the increment of one coordinate on
every transition. At least one of the two bits must be set. For each
64 bits store the number of preceding ones, including a final total.

A chain with transitions [a,b) has positions a through b inclusive.
Let Rᵢ(t) count axis i bits before t in the entire stream. Then

    xᵢ(t) = anchorᵢ + Rᵢ(t) − Rᵢ(a).

To find a coordinate first check the chain endpoints. Select the
first and last position with the required population in that chain.
Search word summaries then clear preceding ones in one word.
Every intervening step increments the other axis. Thus the opposite
run begins at the other coordinate of the first position and has
length last−first+1. With h active chains [Scan](../../stair/chains.rs)
inspects K anchors plus O(h log(2+L/64)) rank and word accesses.
Each select may also clear up to 63 bits.

**Sweep** adds [four event lists](../../stair/events.rs). On each
axis sort (coordinate,chain) pairs for inclusive starts and separately
for inclusive ends. Each list contains every chain once. Store its
coordinates and a wavelet tree of the IDs. Build each level by
stably splitting the current subarrays in half by ID range, including
unary nodes in the rightmost fringe. Concatenate u=ceil(log₂ K)
levels for positive K and zero levels otherwise. Earlier complete
nodes on each level have half their bits set. An interval starting
at ID z therefore has z/2 preceding ones on that level. Add the known
population of completed levels. A nontrivial prefix then needs one
rank probe to get its high-child population.

At q count starts ≤q and ends <q. The expired IDs are a subset of the
started IDs, also after projecting both prefixes into any subtree.
Subtract the two populations to get the number live there. Skip a
zero, emit an entire ID interval for a full count and otherwise
recurse in the required order. Only counts associated with the same
ID set are subtracted. The two prefixes can have different orders.
The theorem gives ordered disjoint answer intervals. For h>0 live
chains the visited nodes are bounded by a constant times the sum over
depths j of min(2ʲ,h). Including root search and run extraction costs

    O(log(2+K) + h log(2+K/h) + h log(2+L/64)).

When h=0 just the root search suffices. Streaming uses O(log(2+K))
stack words. Sweep construction adds four sorts and O(Ku) stable bit
routing. [Compact binary relations](https://arxiv.org/abs/1201.3602)
already use wavelet trees for rich access. The application here
reports live segments on either axis in one common order.

## Wire and space

Use six bytes TLST01, one predicate marker A, B or C and a
navigation byte 0 or 1. A little-endian u64 distinct count capped
at 2³²−1 follows. Then write the term catalog, anchors, offsets,
both streams with rank and optional Sweep lists. Each column has a
17-byte header and packed little-endian words. With observed range
w write B(n,w)=8 ceil(n bit_length(w)/64). Use zero for an empty
extent. Let A=ceil(L/64), V=ceil(Ku/64). The body bounds below
exclude term catalogs and framing.

| Part | Body bytes at most |
|---|---|
| Anchors and offsets | B(K,S−1)+B(K,D−1)+B(K+1,L) |
| Canonical transition words | 16A |
| Rank | 2B(A+1,L) |
| Optional event coordinates | 2B(K,S−1)+2B(K,D−1) |
| Optional ID bits and rank | 32V+4B(V+1,Ku) |

Framing is 16+17(10+g+12e) bytes where g∈{1,2,3} counts predicate
columns and e is one for Sweep, zero for Scan. Event coordinates
duplicate some anchors. All four event permutations and the OP
permutation count as navigation. Zero charged replica bytes means
there is no separately materialized transpose of the edge payload.
Informational redundancy remains.

Reopen checks dictionary order, verifies rank samples and directly
checks both projected orders. At a column the previous chain's
minimum row must exceed every row of the new chain. Each row must
advance strictly. All rows and labels must occur. Sweep rebuilds
all event lists from the validated paths and compares every column.
This costs O(N+K log(2+K)) operations plus label validation and
O(S+D+K) temporary words. The producer is trusted. Untrusted
decompression limits and authentication are outside this prototype.

## Six orders and compressed operators

[Access](../../stair/access.rs) answers SPO and POS by direct axis
sweeps. OPS applies the label permutation before stabbing. SOP orders
one subject's eligible labels. PSO and OSP heap-merge the nonempty
clipped subject intervals within each outer group. For g intervals
and k outputs this takes O((g+k) log(2+g)) heap work and O(g)
positions. The first answer can pay all g. In OP binary search
compare P only when O ties. A subject-object pair filters its
subject's labels by O. Counts sum interval lengths when possible.

Two PO tails intersect in subject rank space. Two SP tails with
the same P intersect in label rank space. Store the first interval
list and sweep the second against it. Disjointness and monotonicity
justify advancing a list when its end is consumed. Counts add overlap
lengths without triple expansion. Other pairs store one scalar list
and compare actual IDs. These operators support the common triangle
and aggregate harness. Dedicated path search, updates, a complete
SPARQL engine and an external-memory builder remain unsupported.

[The exact frontier](../../results/staircase/README.md) gives commands
and the negative result for very small graphs.

[The mixed extension](mixed.md) retains long paths and prices
individual points against their own slot permutation. It includes
an exact packing certificate and a case where the recovered
layout increases physical bytes.
