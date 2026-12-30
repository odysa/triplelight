# Compact cuts and exact lower bounds for unfinished searches

The following are algorithmic consequences of the [full-list theorem](THEOREM.md). They use ordinary minimum cuts, primal-dual covering and bounded branching. The work specific to this model is extracting a violated page constraint from an unread matrix without enumerating its fillings or page products.

## Bipartite pricing without the page Cartesian product

At a fixed additive pivot every nonzero alternating sum requires one of two lists. With disjoint orientations the page graph can be replaced by the following network. All unlabeled middle arcs have capacity M greater than the sum of all finite prices.

    source
      │ price(p)
      ▼
    row page p
      │ for each row i requiring p
      ▼
    row i
      │ for each conflict (i,j)
      ▼
    column j
      │ for each column j requiring q
      ▼
    column page q
      │ price(q)
      ▼
    sink

Buy row pages on the sink side and column pages on the source side of a minimum cut. An unpaid row page forces every dependent row to the source side. That forces all conflicting columns and their pages to the source side, making those column pages paid. Conversely, for any feasible purchase put unpaid row pages on the source side and propagate across all middle arcs. No unpaid column page can be reached. Choose the sides of the remaining page vertices to match the purchase. This yields a cut of the same price. With T list-page incidences, P pages and D conflicts, the construction uses O(P+T+D) arcs. It avoids the sum of pairwise page-set products. It does not eliminate dense D.

## Global four-page obligations

The necessity proof also works in reverse as a separation procedure. A page set is sufficient for the whole scalar if and only if every feasible switch with nonzero alternating weight has at least one of its four complete lists available. Necessity follows from two indistinguishable fillings. For sufficiency the absence of such a switch in each unprobed rectangle implies additivity or a one-defect corner.

Fix one such switch on lists ℓ₁ through ℓ₄. For every choice of one page from each P(ℓᵢ), make an edge containing the distinct pages chosen. A purchase set must hit that edge. If it misses an edge, all four lists are incomplete. If all four are incomplete, choose a missing page from each and obtain a missed edge. A zero-page list is automatically supplied and the corresponding Cartesian product is empty. Thus the global problem is exactly weighted hitting set with edges of size at most four. Sharing, multiple pieces and loops do not invalidate this equivalence.

### Find one violated edge

Grant every list whose fixed page set is fully covered. Inspect each remaining rectangle as in the theorem. If its extremes admit no switch, skip it. If it is additive, skip it. Otherwise obtain an additive-pivot conflict on rows r,i and columns c,j. Its particular two-by-two switch need not itself be feasible.

The extreme switch gives a row graph in which each other row reaches one of the two extreme rows using the two extreme columns. Connect r to i by a path of at most three such row edges. For each path edge, its own column graph is spanned by the two extreme columns, so connect c to j in at most three column edges. The alternating sum on the original conflict telescopes along the row path and then along the corresponding column paths. At least one of the at most nine resulting feasible switches has a nonzero alternating sum. For each of its four lists choose any missing page. Their distinct identifiers give the violated edge. No matrix filling or page product has to be generated. The procedure only requires the sorted margins, the public scores, the list-page sets and the current purchase state.

This is a certificate of invalidity for the fixed price model. A concrete counterexample matrix can also be produced using the residual flow construction and installing the two diagonals separately.

### Deterministic approximation with a checkable bound

Give every page a remaining capacity equal to its price. Initially purchase all zero-price pages. While there is a violated edge, choose one by the procedure above, raise its dual weight by the minimum remaining capacity of its pages, subtract that amount from each page's capacity in the edge, and buy all newly tight pages. A repeated page occurs once in this operation. At least one page is added per step.

Let D be the sum of the recorded dual weights. The charge accumulated on a page never exceeds its price. Every feasible plan must hit every recorded edge. Summing over any feasible plan therefore proves D is a lower bound. All purchased pages are tight, so their total price is at most 4D. The resulting plan is exact for the score. Only its cost is approximate. Recording the switch addresses, chosen pages and dual increments makes the lower bound independently checkable. Removing redundant purchases afterward can improve the plan while preserving the bound. Without removal, a lone switch with four private unit pages buys all four on a tie while the optimum is one.

The same violated edge supports an exact search. Branch on buying each of its at most four pages. With a unit-price budget K the tree has depth at most K once free pages are granted. Weighted branch-and-bound may use any feasible dual lower bound for the remaining problem. A rejected branch must retain its proof. These guarantees concern modeled page price. Runtime and I/O still require separate measurement.

### Multiple fixed linear targets

If all scores must be returned exactly on the same probes, a switch conflicts when any coordinate has nonzero alternating weight. Apply the connectivity argument to each coordinate. Each remaining rectangle must be switch-free or additive in every coordinate. The same pivot can be used for every coordinate, with the union of conflicts. The page reductions and bound therefore also hold for this static vector objective.
