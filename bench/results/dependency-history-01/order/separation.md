# Separation and its limits

This is the constructive half of the [incident-order result](README.md#result-for-a-fixed-menu). The two orders, all endpoint IDs, the proof mode and the paid clock are fixed before choosing the graph. The menu is finite. Count paired rounds throughout this proof. Multiplying both sides by two gives paid events.

## Reducing to one disagreement

Suppose two orders differ at a role. Choose which order should be expensive. By [transposition](README.md#result-for-a-fixed-menu), a common target can be treated as a common source. Write the conflicting tickets as (s,a) before (s,b) in the chosen expensive order and reversed in the other. The targets a and b are distinct. The source s may equal either one. The roles F(s), R(a) and R(b) remain three different readers.

Let m be the number of other distinct tickets. Let S and T be the sets of source and target labels. Define

    e = min(m, |S| + |T| − 3).

In both constructions below, among original labels only s has outgoing edges and only a and b have incoming edges. Every other ticket therefore has an empty oriented role outside the three special roles. It costs at most one round. If it costs a round, at least one previously unexhausted empty role is exhausted. All such tickets together cost at most e rounds, irrespective of their placement. A ticket cannot advance both F(s) and R(b) unless it is (s,b).

## A simple raw witness and why it needs care

For this illustration only, name the targets in **increasing** ID order a < b. Allow an order-preserving embedding of the original IDs with room to insert fresh labels. Choose an integer h > m. In s's ordered outgoing row put h−1 private sinks, a, 2h−1 other private sinks, then b. Give a and b separate sets of h−1 private predecessors ordered before s. The sink and predecessor sets are disjoint. Include no other predicate arcs.

The forward hit ranks are h and 3h. Both reverse hit ranks are h. The private leaves provide no early intersection. A coincident source and target produces a real loop at its ranked position. With the b ticket first it takes at most h rounds. If it takes j, then F(s) has already bought at least j events and the a ticket needs at most h−j more. The entire cheaper order costs at most h+e rounds.

With a first, F(s) or R(a) must reach h. The two special tickets together cost at most 2h rounds. Because e < h, F(s) cannot reach b before it settles. R(b) must therefore reach h as well. Before the b pivot, no round counted toward the first threshold can advance R(b). The expensive order costs at least 2h rounds.

Two restrictions matter. The original IDs may leave no space before s or between a and b. Also, a role projection can erase the padding. With h=5, add another distinct label c and use the orders (s,c),(s,a),(s,b) and (s,c),(s,b),(s,a). In the plain graph the costs are 10 and 6 rounds. Under the projection below all private leaves disappear, (s,c) prewarms s, and the costs become 2 and 2. This refutes direct reuse of that witness under projection.

## Additional clocks tested

The following are mathematical variants for testing the construction. No assumption about their presence in a particular codebase is required.

Let K consist of vertices with both a nonself predecessor and a nonself successor in the full graph. Keep edges from S ∪ K to T ∪ K. Every internal vertex of a simple directed path has both roles. Positive returns are either direct loops or contain a simple cycle through the root. This justifies the global projection for the fixed menu.

For the filtered reader, freeze its requested terminals to those paired with that particular root in that orientation. Admit a first arrival only at a K vertex or a requested terminal. Suppress nonroot loops and unwanted root returns. An actual first return matters for a demanded self-pair. Keep first hits on exterior terminals, including arrivals after several steps. Only the root and K vertices can be expanded. An exterior nonroot reached by a nonself edge has no proper continuation in that direction. It cannot be a necessary interior meeting. This explains why the reader can omit its expansion.

The projected no-credit clock pays for each retained-projection callback and row end, even if a callback is rejected. In the four credit variants, each reader has its own initially empty bucket with capacity three. Just after every kth eligible discovery it earns one credit, losing any overflow. Test k=1, 2, 4 and 8. A rejected callback consumes a credit if available, continuing the turn. With no credit it produces a paid neutral and ends the turn. An eligible discovery or row end always costs one paid event and ends the turn. No later raw work is prepaid. Each paired round advances both readers by one paid event.

These rules give fixed tapes only with immutable per-root eligibility and retained reader state. Ordinary commutation, transposition and the common-optimum upper bound in the [main argument](README.md) then apply to paid events. The credit model may consume multiple raw callbacks per paid turn. No raw-to-paid speedup follows from this comparison.

## Fixed IDs and protected padding

Return to naming a and b by the order we want to make expensive. There is no numeric ordering requirement on a, b or s. Choose odd h ≥ 5 with h > e. Set

    d = (h−1)/2 for direct proofs
    d = (h+1)/2 for mixed proofs.

Use 4h−4+d distinct fresh labels disjoint from every original ticket label. Sort only these fresh labels and assign them to the following blocks in order. X is empty at h=5.

    Z₁ … Zₕ₋₁, A, G, P₁ … P_d, X₁ … Xₕ₋₅, Y₁ … Y₂ₕ

The position of any fresh label relative to original labels is immaterial. Install exactly the following arcs.

| Tail | Heads |
| --- | --- |
| s | A, G, P₁ and all X |
| A | a |
| G | every Y |
| Each Z | a and the next Z cyclically |
| X and Y | the next vertex on one cycle through all X followed by all Y |
| P₁ through P_d | the next P on the chain, with the last pointing to b |

There are 8h−8+d distinct arcs. The X/Y and Z cycles are disjoint. Every fresh vertex belongs to K. In particular the private neighbors survive the global projection. All decisive nontrivial row orderings compare fresh labels with each other. Original IDs can be consecutive, at an ordinal limit, or equal between source and target roles.

### Event thresholds

1. F(s) sees A, G and P₁ at positions 1, 2 and 3. There are h−2 edges in its first row and the row ends at h−1. The sole successor of A gives a at h. FIFO then processes G's 2h successors before expanding P₁. In particular F(s) cannot see P₂ or b in its first 3h events.
2. R(a) sees the h−1 Z predecessors before A at h. It cannot reach s earlier. Its proper prefix before h is disjoint from the corresponding forward prefix. If a=s, the forward arrival at h is a positive return through A. Neither seed alone suffices.
3. R(b) traverses a chain in reverse. There is one edge and one row end at successive vertices, until the decisive hit. It sees P₁ at 2d−1 and s at 2d+1. Thus in direct mode it reaches s at h. In mixed mode it meets at P₁ once F(s) reaches 3 and R(b) reaches h. While F(s) has not expanded P₁ there is no other earlier intersection or direct hit. The case b=s certifies an actual cycle.

All discoveries determining these thresholds are first eligible arrivals, including a demanded root return. The extra callbacks on the G row also reach distinct eligible vertices. The six clocks therefore agree on the thresholds. The empty roles bounding the other pivots retain their unit END cost.

### Comparing whole orders

With b first, the pivot takes at most h rounds. Even if R(b) was prewarmed, h rounds suffice for both coordinates of the mixed witness. If this pivot takes j rounds, at most h−j more are needed for a since F(s) has already advanced by j. Include the other pivots for a total at most h+e.

With a first, either F(s) or R(a) must reach h by its decision. Each special pivot takes at most h rounds, so the total is at most 2h+e < 3h. Thus F(s) cannot reach the later chain vertices, and R(b) must itself receive h events. The first threshold was met before (s,b) began. None of those h rounds also advances R(b), even if R(b) was partially prewarmed by other tickets. Therefore this order costs at least 2h rounds.

This proves the directed lower bound 2h/(h+e), separately for both proof modes. The entire construction can be transposed back for a common-target conflict. One can also choose the **same graph** for both modes with d=(h−1)/2. Its mixed meeting at P₁ can occur two events sooner. The resulting lower bound in mixed mode is (2h−2)/(h+e), still approaching two.

### Finite domains and operational limits

For a fixed ID width take the largest admissible h that fits the available distinct labels. The supremum over a growing universe does not mean every bounded universe admits separation. Restrict the universe to labels 0 and 1. The incident-conflicting orders (0,1),(0,0),(1,0) and its reverse tie on every one of the 16 possible directed predicates, including loops, in both proof modes. The [finite controls](guarded.py) verify this counterexample.

A compressed representation preserving the charged, sorted event tapes preserves the result. Bypassing missing rows for free, changing successor order, inferring answers from an index, suppressing whole prefixes via a different proof family or pricing physical blocks instead of individual logical events requires a separate analysis. The construction proves a separation in cumulative paired work. It does not require that every individual pivot become more expensive.

## Verification inventory

The independent guard checks use fixed visible IDs, without embedding. The first cases use h=5 with consecutive labels starting at zero. The second cases use h=17 with consecutive labels ending at the maximum unsigned 64-bit integer. For each fixed menu, both orders are considered as candidates for the expensive direction.

| Check | Count | Coverage |
| --- | ---: | --- |
| Directed separation | 37,440 | 1,560 ordered conflicts × two sizes × two proof modes × six clocks |
| Dense menu | 300 | 25 pairs, e=7, h=9, no empty-role double charge |
| Shared geometry | 216 | One shape in both modes including diagonal roles and transposition |
| Online extrema | 1,944 | All three local service choices per gadget for four disjoint gadgets, both streams, modes and six clocks |
| Commuting comparison | 6,144 | Two-label graphs and complete menus with duplicate replay |

Of the 1,560 ordered conflicts, 780 involve a diagonal in the chosen conflicting pair and 780 have a common target. These categories overlap. For the online controls, the three local states are resolved before the midpoint or unresolved then served in either order. Interleavings of disjoint copies commute. The [recorded outputs](guarded.expected.json) also include the finite-domain and projection failures.
