# Exact test for whole-row blocks

## Observation

A block covers consecutive complete rows of one fixed predicate's PSO order. The observer knows the ordered subject run lengths, the ordered object dictionary and each labeled object's count in the block. Within each subject the object IDs are strictly increasing. All alternative completions must have those exact margins and binary incidence. The block boundaries below depend on run lengths alone. No other object addresses, anchors, graph constraints or layout side channels are public. Changing one block preserves the complete object totals. This keeps the degree weights fixed even when an inner predicate is also an outer predicate being rearranged.

Write w(g) for any exact fixed scalar or vector of object weights. For two joins use the pair of inner degrees, with zero for a missing key. If F is the word of object ordinals in PSO order, W(x) sums w(F[i]) over i < x. Equality of W(x) at every cut across all feasible assignments is equivalent, by differencing, to equality of the ordered weight word. The test below concerns all cuts, so it can reject a block even if a particular requested cut is fixed. Each endpoint sum is always known from the margins.

## Construction

Discard zero-count labels. Sort m positive columns by decreasing block count c, breaking ties by increasing original object ordinal. The ordering used inside a row remains the original object order. For row lengths d and 0 ≤ k ≤ m set

~~~text
f(k) = Σᵢ min(dᵢ,k)
Δ(k) = f(k) − sum(c[1..k]) .
~~~

A valid assignment has nonnegative slack and zero slack at 0 and m. Mark every zero. Consecutive marks l and u define a band with the columns in ranks l+1 through u. In each band with u−l > 1, take the least and greatest **object ordinals** in the band. Test that

1. all labels of this band have the same weight, and
2. every earlier column, ranked 1 through l, with object ordinal strictly between the two extrema has that weight.

The block is invariant exactly when both checks pass in every such band. A block has a unique assignment exactly when all bands are singletons.

## Proof

At a tight cut k every row must have exactly min(dᵢ,k) of the first k labels. Summing these individual upper bounds attains their sum, so each is attained. Consequently a row of length d with l < d < u must contain all first l labels, then d−l chosen among the band, with no later labels. A row whose degree is itself tight contains exactly its first d labels. Rows assigned to different band interiors have no coupled choices. Ties between count ranks can be resolved by any fixed permutation since the tightness argument holds for the selected order.

For a nonsingleton band of width b keep only its interior rows with l < d < u. Subtract the mandatory contributions of rows with d ≥ u from its column counts. The reduced row degrees r = d−l lie strictly between 0 and b. For 0 < a < b the reduced slack at a is exactly Δ(l+a)−Δ(l), hence strictly positive. In particular a nonsingleton band has at least two interior rows. No rows gives zero interior slack. One row gives fixed zero or one counts and zero slack at its first column. This also follows from strict slack at a=1 and a=b−1, which makes each reduced column count strictly between zero and the number of interior rows.

Orient each selected band entry from its row to its label and each absent one from its label to its row. This residual digraph is strongly connected. Otherwise take a proper nonempty closed set with row part Y and label part T. The labels cannot be empty because rows have positive degree. They cannot be all labels because outside rows have degree less than b. Each row in Y selects only from T. Every row outside Y contains every member of T. Thus the sum of the reduced column counts over T attains Σ min(rᵢ,|T|), contradicting strict slack at that cardinality. This argument uses the complete bipartite support of the reduced table.

Every edge on a directed simple cycle can be flipped along that cycle, preserving all margins, so every band incidence is flexible. This proves the uniqueness claim. A useful stronger consequence is that, at any one interior row, its sum of coefficients attached to selected labels is invariant iff the coefficients are constant on the entire band. For necessity give only the edges incident to this row a cost, positive coefficient on entering and negative coefficient on leaving. If the row sum is invariant, every directed simple cycle costs zero, hence so does every directed closed walk. Strong connectivity makes the arc costs differences of vertex potentials, obtained by following any directed path from a root and closing by a common return path. Removing this row leaves a connected undirected complete bipartite graph with zero costs, so all label potentials agree. Each incident coefficient must therefore be identical. Sufficiency is immediate from the fixed degree.

If the ordered weight word is invariant, each row total is invariant, which gives check 1 by this consequence, coordinate by coordinate. Suppose an earlier forced label y is strictly between the band's extrema. Use the coefficient 1[g<y], which is nonconstant on the band. Some directed simple cycle must then change this coefficient sum at the row. Flipping it replaces one selected key by another across y. In object order the sorted list shifts every intervening label by one slot. An unchanged weight word under that shift requires the two exchanged weights and every intervening weight, including y's, to agree. This proves check 2.

Conversely all previously forced labels outside the extrema retain their sorted positions. The middle segment consists of the selected r labels and the previously forced labels strictly inside the span. Its length is fixed and both checks give it a constant weight. This proves invariance of each row and their concatenation. No assigned witness, matching solver, or dense adjacency is needed to apply the test.

This is a specialization of the fixed binary margin and residual-cycle arguments in the adjacent flow850, refine847 and permprior851 analyses. Gale–Ryser feasibility and flow potentials are classical. The formulation does not claim priority for those results. A general block with partial subjects, holes in object eligibility, or fixed posting occurrences requires additional constraints.

## Complexity

Let n be the number of slots. Sort lengths and counts, then accumulate f by adding the number of rows with degree at least k at each step. This advances one row pointer monotonically. The scans of earlier labels for displacement cost O(n) in total. Each nonsingleton band has a witness row with d > l, and distinct bands have disjoint witness rows. Thus the sum of all scanned l is at most the sum of witness degrees. The classification needs O(n) work after sorting. Computing exception prices also sorts the keys of each span by weight. Their aggregate input length is O(n).

The implementation uses two passes over the authenticated little-endian SPO extraction. The first forms exact global object degrees and aligns both predicates by common HDT ID. The second preserves PSO within each predicate by filtering the sorted SPO stream. It maintains one pending complete row and one incremental block per predicate and target. If a row by itself meets or exceeds the target, it stands alone. Otherwise end before or after the first overshoot, choosing whichever is closer and breaking ties earlier. This is deterministic even for the short final block. There is no per-edge table in memory. Counts are reset using touched labels, so clearing them costs O(number of block labels). For a fixed number of targets the retained data are linear in the object alphabet plus the maximum block or oversized row. The block census records no clocks.
