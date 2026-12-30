# Algorithms and explicit charges

The inputs are m labels in sorted ID order, r ordered gaps, R disjoint
eligible ranges in total and N occupied slots. Put U=m+r+R+N and
D=U+m log(2+m). Counts, weights, comparison indices and intermediate
sums fit exact words in the cost model. The reference uses Python integers.
No external oracle or lookup of hidden slots is required once a witness is
supplied or found.

## Residual network and extrema

`model.py` builds a sparse representation of the directed residual.
Each available range after subtracting occupied labels gives at most
two arcs from windows of power-of-two length. For [a,b) take its leftmost
and rightmost largest-fitting windows, whose union is exactly the range.
Every window has incoming arcs from its two halves and singletons are label
vertices. Add explicit occupied gap-to-label arcs. Every path between
original vertices compresses to a legal residual path and conversely.
The range vertices are discarded after SCC or path computation. This
requires O(D) space and construction time. Occupied row members and
eligibility intervals are already sorted.

The greedy extrema proof in PROOF.md needs exactly two residual searches
per occupied slot over all rows. The code rebuilds the compressed adjacency
after reorientations. Cost is O((N+1)D) and peak O(D). To solve one
specified cut in T only, obtaining its complete two extrema needs at most
2dᵀ searches, and only one SCC decomposition is needed. The search
complexity is an upper bound. No fresh feasibility solve is required per
threshold, key or position. The reference leaves obvious optimizations
such as skipping entirely fixed rows to a performance implementation.

If a witness is absent, `solve_with_margins` uses one ordinary augmenting
path solve. Each iteration starts from all labels with positive remaining
supply and stops at the first reached gap with positive deficit. This adds
at most N residual searches. No path proves infeasibility. This cost and the
degree, dictionary alignment and initial position observations must be
charged. A coarse decoder must not assume a particular extremal witness
for every row constitutes a single feasible global filling.

## Convex certificate

`interval.Certificate` compiles the at-most-N−1 equality records of
PROOF.md. Empty inputs use no records. In each SCC locate its gap
intervals by binary search. Visit the intervals in gap order, assigning
the first covering gap to each previously unassigned consecutive label
pair. A disjoint-set successor structure skips pairs already assigned.
Run in reverse for last cover. Each pair is assigned at most twice.
Binary searches in row extrema give the record endpoints. The total
post-extrema construction work is O(U log(2+U)) with O(U) records.

Given a new weight profile, each violated record adds a difference-array
mark. A scan yields every uncertain cut. Determine all other values with
the witness's weighted cumulative sum. This takes O(U) work.

For slot j in row T, the possible labels are the union of two ranges.

* In the incumbent's sorted row, take all labels in [Lⱼ,Hⱼ].
* In T's SCC label list, take all labels in that same key interval.

Convexity makes the second range eligible. Duplicate membership has no
effect on a minimum. Precompute at most two range queries per slot in the
concatenation of SCC lists and witness rows. For a new profile, offline
range minima cost O((m+N) α(m+N+2)) work with linear storage. Process the
right endpoints in order. Maintain disjoint contiguous start-index blocks
with the same rightmost minimum at the current endpoint. The blocks' minima
are strictly increasing. A new value absorbs the trailing blocks whose
minimum it meets or beats. Its index becomes the rightmost minimum of the
merged block. Each block pops at most once. `interval.Supports` uses
union by size with path compression to answer each start-index query.

A priced profile stores witness prefixes, their certainty and slot minima.
Binary search the monotone witness prefixes in O(log(2+N)) per ordinal,
followed by two constant-time checks. Known total zero, zero-weight owner
candidates and arbitrarily large exhausted offsets are handled explicitly.
For an already known slot and a single profile the certificate can instead
be scanned once without building the range-minimum index.

## Arbitrary unions of eligible ranges

The equality-only graph need not exist. `general.General` combines the
linear and nonlinear tests of PROOF.md for all cuts. It avoids materializing
the full incidence relation.

### Overlap ranges

Represent each row support as a concatenation of subarrays of SCC label
lists plus singletons for forced incumbents. Intersect the allowed ranges
with the sorted label list of that gap's SCC. Split the resulting runs
where forced terms occur. Across all rows this creates at most R+2N
pieces. A key interval query in a support list touches at most two partial
pieces and a contiguous range of whole pieces. Precompute these addresses
for the N slot supports and at most N overlap tests. On each new profile
build a min/max tree on the concatenated SCC lists, then one on whole-piece
min/max values. Compare min and max on [Lₖ₊₁,Hₖ] for the second condition
of the theorem. Query [Lⱼ,Hⱼ] for each slot's minimum. This costs
O(U log(2+U)) work and O(U) records.

### Linear tests as a temporal potential problem

For every pair g<h consecutive among the eligible internal labels of one
gap T, its potential equation has right side

* 0 until and including cut O_T + count(H_T ≤ g)
* w(h)−w(g) starting at O_T + count(H_T < h)+1
* w(z)−w(g) at each intervening cut, with z the corresponding member of H_T.

These rules include times strictly before and after T. All equations with
the same endpoints apply simultaneously. Thus the union of zero intervals
for a pair is defined by its **last** supporting gap, and the union of
full-difference intervals by its **first**. The two intervals can overlap.
In that case they both constrain the potentials. For every intermediate
cut strictly inside T with g<z<h, z is a fixed incumbent, since g,h are
consecutive among all eligible labels of this SCC. There is at most one
such exceptional pair at each cut. Emit that singleton event separately.

Consecutive pairs inside a single eligible interval are adjacent in the
whole SCC order. Use the same first/last-cover sweep as above. Between
successive nonempty eligible ranges add the endpoint pair explicitly.
There are at most m+R different pairs. To locate singleton events at
fixed residents, find the nearest eligible internal label on each side by
binary search over the gap's interval endpoints in SCC coordinates.
Thus at most 2(m+R)+N events describe all potential equations over time.

Place each inclusive event range in the canonical O(log(2+N)) nodes of a
segment tree over cuts. During a traversal maintain a rollback disjoint
set carrying additive potential differences. Each node-to-root path has
logarithmic depth by union by size. When endpoints are already connected,
compare their determined difference against the edge's prescribed value.
A contradiction rejects the entire subtree. Otherwise merge two roots
with the required relative shift. Roll back mutations on return.

Per profile this takes O(U log(2+N) log(2+m) + U log(2+U)) work.
The stored segment-tree event lists cost O(U log(2+N)) references.
The reference uses ordinary Python maps when collecting endpoints. Hash
lookup charges are expected. Sorting the endpoint events and merging
duplicates gives a deterministic O(U log(2+U)) alternative.

For a **single** known cut there is no need for a time tree. Only compute
the pivot extrema. In each row interval impose the score equations on
consecutive SCC labels. For the three scoring types (full, clamped, zero)
take the union of covered adjacent-pair ranges by difference arrays and
add at most R cross-range pairs separately. The remaining linear equations
on O(m+R) edges can be checked by one traversal integrating potentials.
A scan over the target support answers the overlap and minimum checks.
This specialization is implemented in single.py. The tiny model sorts the
support list with an additional O(m log(2+m)) term. A membership-marked
linear traversal would suffice. No engine performance claim is made.

## Localizing the preprocessing work

`split.extrema` exploits independence of the residual SCCs. All
intercomponent pairs are fixed at the witness. Within each nontrivial
component remove its external incumbents, restrict eligible ranges to
its labels, and reindex the labels in sorted order. Solve extrema there
and merge the forced incumbents back in. The local row and column
margins follow from the restricted witness. Any combination of local
completions is feasible. Sorting in the fixed labels preserves
coordinatewise dominance.

A complete component of unit rows needs no residual searches. Each row
takes any one of the component's labels by exchanging whole contents with
another unit row. Both extremes follow immediately. This applies even
if the original physical rows have many forced external labels.

For component c write N_c for the number of internally occupied slots and
D_c for the corresponding sparse residual bound. After the original SCC
decomposition the additional expense is bounded by

    O(U log(2+U) + sum over remaining components c of N_c D_c).

Here remaining excludes the complete unit-row shortcut. The worst case
of one giant component still pays the original bound. This optimization
operates entirely on derived metadata. It does not assume any degree
profile. It can be used as

```python
from split import extrema
from interval import Certificate
prepared = Certificate(snapshot, extrema(snapshot))
```

The same optional argument is accepted by General.
