# When may an RDF index discard the address of a join partner?

A reverse posting can store the number of the *block* containing an occurrence without saying which subject in that block owns it. Can the engine nevertheless find the exact cumulative length of the join at every outer position? For a block of ordered subjects the answer depends on which alternative placements are possible. We give an exact test. A single feasible placement suffices to identify **all** degree vectors on which omitting the addresses preserves the ordered prefix sums.

This is a logical recovery theorem and a small independent oracle. It does not measure compressed storage or guarantee a faster seek. The test can reject a case in which the particular requested rank was easy. It asks whether *all* cuts are determined.

## Observation model

Fix an immutable RDF set, one outer predicate, and one block in predicate, subject, object order. The block contains complete subject runs. The available information includes

- the subject and number of slots in each run
- the count of occurrences of each object label in the block, obtained from a posting of coarse addresses
- optionally, the exact positions and labels of some occurrences.

The disclosed positions are fixed. We assume no information from how those positions were selected. A row of the incidence matrix below is one gap between disclosed labels in a subject run. A gap of size h chooses h distinct labels strictly between its two boundaries and lists them in increasing order. End gaps have an open side. The allowed sets for different gaps of the same subject are disjoint. Subtract the disclosed labels from the counts before forming the residual supplies. A label may occur under several subjects. Duplicate edges are excluded. If a block splits a subject run, its boundary labels must also be fixed or the adjacent blocks must be treated together.

Write F[i] for the label at outer slot i. In a join of two predicates on the object, let w(g) be the inner degree of label g, including zero. An outer slot contributes exactly this many bindings. For several inner predicates use a vector of degrees. The prefix mass is

    W(x) = sum of w(F[i]) over 0 ≤ i < x.

The question is whether W(x) is identical for every legal filling at every cut x. Taking adjacent differences shows that this is equivalent to invariance of the sequence of slot weights. Each component has its own set of valid join offsets.


## A certificate from one filling

At build time the input provides a feasible filling. A reader can instead find any one by a bipartite flow with a supply constraint at every label, demand h at each gap, and unit capacity on each allowed incidence. Ascending order fixes the sequence within a gap. We count the cost of obtaining the filling separately.

Form a directed residual graph. Orient each chosen edge from the gap to the label. Orient an unused allowed edge in the other direction. Work with the following rules.

1. Keep only edges internal to strongly connected components. Ignore directions on the surviving edges. Find their vertex-biconnected blocks. These are maximal sets of edges in the same undirected cycle component. Two blocks can share an articulation vertex.
2. For each block require equality of the weights of all its labels. At a gap t in this block take the closed interval from the smallest to the largest label adjacent to t in the block. Call it the block's span at t.
3. Require every label in the original sorted row inside this span to have the block's weight. Include fixed incidences. They can change position even when membership is forced.
4. More generally a gap can be constrained by an arbitrary list of allowed labels, for example after other membership exclusions. For this extension, also equate the weights of blocks with overlapping spans at a gap. Ordinary intervals never need this extra rule.

Take the transitive closure of the equalities on labels. No weights are supplied to this computation. The resulting partition can be checked against a new set of degrees without assuming that the original design workload predicted them.

**Theorem.** The ordered prefix sums are determined for every cut if and only if the weights are constant in each resulting class. The classes also characterize recovery simultaneously for any set of inner predicates by using vectors of weights. They do not depend on the choice of feasible filling.

To locate a particular answer with zero-based offset r in one component, first reject r ≥ W(n). Otherwise find the first cut x with W(x) > r. The owner is x−1 and the inner ordinal is r−W(x−1). To return the binding we still need the actual object at that slot and the corresponding inner item. Equal degrees do not identify a label. A failed certificate calls for another resolution of the index or a scan of the unresolved block.


## Proof

### Exchanges at a gap

The difference between any two fillings orients the changed edges as a circulation of the first residual graph. This uses equality of both row and column sums. It splits into edge-disjoint simple directed cycles. Conversely flipping any such cycle changes only allowed memberships, preserves all sums and remains feasible. An edge can therefore change exactly when its endpoints are in the same strongly connected component.

At a gap t on a cycle, let a be the label removed and b the label inserted. Reordering this row shifts the intervening incumbents by one position. If the ordered weights are invariant, a, b and every incumbent between them must have the same weight. Conversely that condition suffices for this single exchange.

### Which incidences can exchanges connect?

At t join two incident edges when a simple directed cycle uses both. The connected components of this local relation are exactly the sets of incident edges belonging to the same undirected block.

One direction follows because any directed simple cycle is also an undirected cycle. For the other, work in one strongly connected component with the original orientations. Its directed simple cycles span the real circulation space. Indeed, summing one directed cycle containing each edge gives a strictly positive circulation. Add enough multiples of it to any signed circulation to obtain a nonnegative circulation, decompose that circulation into directed cycles and subtract the added multiples.

For each local component at t consider the signed flow balance restricted to its incident edges. Every directed simple cycle has zero such balance. By linearity every signed circulation does too. An undirected simple cycle has a signed circulation obtained by walking it in one direction, assigning +1 or −1 according to agreement with the arc. If the two edges at t belonged to different local components, each of those components would have nonzero balance. This is impossible. Any two edges of a vertex-biconnected block lie on a common simple cycle, as follows by subdividing the two edges and taking two internally disjoint paths between the new vertices.

Consequently all incident labels of a block at t have one weight. The exchange intervals at t cover their span because a connected chain of pairs links its smallest and largest neighbors. Every incumbent in that span must have the same weight too. Connecting through all gaps of the block proves the necessity of rules 2 and 3.


### Can two blocks cross?

For interval domains, suppose one neighbor label of a second block at t lies inside the first block's span. The first block contains a path between its extreme neighbors avoiding t, by biconnectivity. If the new label were on this path it would give two shared vertices. Otherwise some gap along the path has neighbors on either side of the new label. Its allowed interval includes that label. Both endpoints of the resulting extra edge are in t's strong component, so the edge survives. Together with the path to t and the second block's incidence at t it forms a simple cycle using both blocks, a contradiction.

For arbitrary domains consider intersecting spans of two distinct blocks A and B at t. If their common part contains an incumbent, rule 3 equates the two weights. This includes the case of nested spans because every participating block removes at least one incumbent. Otherwise write the spans [a,c] and [b,d] with a < b < c < d. Edges to c and b are both unused at t. Choose directed cycles adding these two labels. Each lies in its own block. They share no edge and their only common vertex is t. Flip both. The A cycle removes a label below b, the B cycle one above c. The new label b now occupies the former position of the last incumbent below b. This incumbent lies in A's span. Invariance at that position forces equality of the two weights. This proves rule 4.

### Sufficiency

At each gap merge overlapping spans. All incumbents and all newly available labels inside a merged span have one weight by the rules. Any feasible change decomposes into cycles of the original residual graph. Each cycle is inside one block, and its exchange at a gap preserves the number of incumbents in the corresponding merged span. Outside all spans the assigned labels stay fixed. Every sorted row therefore retains its weight sequence, proving sufficiency.

Finally these rules are equalities alone. Assigning a different integer to each class satisfies them, so no additional equality is forced. The partition is canonical even though the paths and cycles used to find it may depend on a particular witness.

### Exact posting ordinals

A posting coordinate P[g,j] = i gives two facts. Slot i has label g, and exactly j earlier slots have label g. We number occurrences from zero within the block. Merely revealing F[i] = g loses the second fact. For example, with three singleton rows and supplies of two a's and one b, F[1] = a permits both aab and baa. The coordinate P[a,1] = 1 forces aab.

For each g, cut the column at its ranked anchors. Add sentinels at −1 and n with ordinals −1 and the total count. For successive anchors of ordinals j and k the open interval must contain k−j−1 occurrences. Subtract any exact forward-only labels g already visible in the interval. Give the remainder to a new copy of g restricted to that interval. Order copies by original label, then by interval. Since each anchor was also a disclosed slot, a gap lies in a single interval of each label. A possible incidence there can use just one copy. Copies of a common label never compete for a slot in the same gap. Row order is preserved.

Every filling of the original anchored problem lifts to a filling of this new instance, and erasing copy IDs in any solution restores all posted ordinals by summation. A ranked anchor and a forward disclosure of the same slot are subtracted only once. Some copies may be ineligible in a gap, so use the arbitrary-domain rule, including overlapping spans. At the end equate all copies of each original label. The resulting equalities on original labels are again necessary and sufficient.

### Reading the result

With a successful certificate one can form the common weight sequence from any witness, or store a separate sampled prefix structure and count its bytes. If only the marginals remain at query time and there is no such auxiliary structure, an implementation may have to reconstruct a witness. This test alone provides no constant-time access. Retaining a different structure to recover the actual output binding can still be necessary.

Three examples show how simpler tests can fail. Each row lists labels in ascending order.

* A single strongly connected component can have independent exchanges. With domains 0123, 01 and 23 and rows 03, 1 and 2, only 0=1 and 2=3 are required, where equality denotes equal weights.
* A label with fixed membership can move. With rows 01 and 12, all labels allowed and weights (7,9,7), both rows always total 16, but the first slot can have weight 7 or 9. Sorting matters.
* A single switch can miss a pair of crossing switches. For domains 0123, 02 and 13, consider rows 03, 2 and 1 and weights (0,1,0,1). Either individual switch preserves all weights. Doing both makes the first row 12 with ordered weights (1,0).

The observation model is local. It makes no claim that marginals are sufficient to represent an RDF set losslessly. It does not assume an engine must materialize six orders. The property studied here is what exact ordered join navigation can reuse across indexes. A materialized answer still costs at least its own output size.

## Ordered intervals without a dense graph

The ordinary forward-slot model has an especially simple implementation. Given one feasible assignment, [ranges.py](ranges.py) needs O(n log(n+1)) time and O(n) words, with n counting only labels, gaps and chosen incidences. Its gap endpoints are inclusive.

Inside a strong component list its labels a1 < ... < ak in ID order. At the cut between ai and a(i+1) count the gaps in the component whose interval contains both. If two or more gaps cross the cut, equate the two labels. At every such gap also equate all chosen labels between them. This is exactly the ordered partition.

Indeed, two crossing gaps and the two labels give an undirected four-cycle. Thus both incidences are in a common block. Conversely any pair of neighbors of one gap in a block are connected by a path avoiding it. Every intervening cut is crossed by a further gap on this path, which must allow both adjacent labels by convexity. This proves the equivalence and accounts for forced incumbents.

Subtract the selected labels from each gap's allowed interval. There are at most as many unused intervals as gaps plus slots. In the first pass of Kosaraju's algorithm, a label discovers an unvisited gap whose unused interval covers it. Sort intervals by left endpoint and store maximum right endpoints in a binary tree. The leftmost interval ending at or after the label either covers it or starts too far right for any answer. Delete all intervals of a gap on discovery. In the transpose, a gap discovers an unvisited label in each unused interval by successor search. Delete each discovered label. Selected arcs use explicit lists. Each successful search discovers a vertex. There is one final failed search per label or interval. These passes compute the same component relation as the full graph.

For each gap use binary search to find the two endpoints in its component's label list. Range additions over the cuts and a prefix scan give all crossing counts. Binary search again to place each forced incumbent. This avoids enumerating all pairs of gaps and labels.

[interval_test.py](interval_test.py) repeats the positional comparison on every filling of the three exhaustive interval panels, 1,111,512 in total. [dense.json](dense.json) records a separate graph with 4,096 singleton rows, all labels permitted. Of the 16,777,216 possible incidences the procedure stores just the 4,096 chosen incidences and 8,190 unused intervals, plus search structures. It returns 4,095 equalities. This is a controlled input size check.

## One address

The [fixed-rank criterion and proof](ORDINAL.md) distinguish locating a single binding from determining the complete weight sequence. [ordinal.py](ordinal.py) gives a decision procedure including partially disclosed inverse coordinates. The test for one cut can require equal sums of different weights even though invariance at all cuts reduces to equalities between labels.

## Complexity and verification

Let m denote the label count including copies, r the number of gaps, h the number of residual slots and A the explicit number of allowed incidences. For the explicit algorithm write N = m+r+h+A. Given one filling and explicit domains, constructing the residual graph, its strong components and its undirected blocks takes linear time. At each gap sort the spans by left endpoint. A single pointer in the sorted witness row charges each incumbent at most once. Equating overlapping spans and taking a disjoint-set closure yields O(N log(N+1)) time and O(N) space in total. Relabeling partially disclosed runs charges the anchors as additional input, plus at most one binary search per incidence. The explicit graph can be much larger than a posting list. The programs below target finite verification.

Run `sh verify.sh` in this directory. The optional PYTHON variable selects the interpreter. The recorded totals were reproduced with CPython 3.12 and 3.14. No downloaded data or dependencies are required.

- [certify.py](certify.py) accepts one witness and the allowed intervals or sets. The reference DFS supports at most 384 gaps and 384 labels. [coordinates.py](coordinates.py) implements partial posting ordinals, with at most 128 original labels and the same limits on the transformed instance.
- [check.py](check.py) enumerates all sorted fillings within each listed domain family, groups them by visible margins, and derives the equalities directly from possible labels at each position. It compares this independent result with the certificate from **each** feasible filling. [expected.jsonl](expected.jsonl) gives six exhaustive panels modulo gap permutation and one seeded stress panel. Together they check 1,342,423 assignments in 813,676 profiles. Panels overlap. Counts describe test cases and carry no workload frequencies.
- [rank_test.py](rank_test.py) loops over 2–4 labels, 1–3 nonempty ordered subject runs, at most five slots and all assignments of hidden, forward-only or ranked status to every position. Fillings are grouped by visible labels, ranks and supplies before the independent positional test. [ranks.jsonl](ranks.jsonl) records another 237,222 assignments.

## Relation to earlier work

[Kao, Theorem 2.1](https://arxiv.org/pdf/cs/0101034#page=3) characterizes linear invariants of tables with known margins. This is close to asking for the total contribution of a whole gap. [Kita, Lemma 6.6 and Theorem 6.7](https://arxiv.org/pdf/1606.08246#page=13) treats flexible incidences of bipartite b-matchings. [Wu and Grumbach, Theorem 9](https://arxiv.org/pdf/0904.1920#page=10) relate strong and undirected biconnected components. [Amarilli et al., Proposition 70](https://arxiv.org/pdf/1707.07222#page=37) analyze order-sensitive accumulation over linear extensions by safe swaps. The question here concerns every **sorted position** in a row of a degree-constrained incidence matrix. The shift of fixed incumbents, crossing exchanges and the observation carried by a retained inverse ordinal are the parts specific to this formulation. These relationships preclude treating residual SCCs, switch arguments or linear totals as new results. Priority for the ordered formulation remains open.
