# Where a coarser reverse index can still answer a single ordinal

Fix a block of PSO slots. Write w_g for the nonnegative inner degree of object g. A user asks for one output rank r. A count at either end of the block costs no information about the precise inverse coordinates. Prefix cuts *inside* the block can be uncertain.

An exact address means a slot i and the local ordinal k, without claiming to know either endpoint. In any witness take i with W(i) ≤ r < W(i+1), and k = r − W(i). These two integers work for all completions if and only if

1. W(i) has the same value in every completion.
2. The minimum possible weight of the object at i strictly exceeds k.

The first condition follows by subtracting k from r. With the same prefix, the second is exactly the condition for this occurrence to cover r. For a negative or out-of-range rank the common block total settles the request. Unknown labels at the owner still have to be resolved to return bindings.

This is weaker than requiring every prefix to be fixed. For singleton runs containing one a and one b in unknown order with weights 10 and 11, the first ten ranks always use the first slot and the same local ordinals. Neither possible assignment is ruled out. The prefix ending at the next slot can still be 10 or 11.

## Forward labels only

When the only precise disclosures are forward slots, the eligible labels of each residual gap form an interval. For **any fixed cut**, including one strictly inside a gap, there is a partition of labels such that the cut mass is invariant exactly for weights constant on its classes. The partition can depend on the cut. This statement also holds for any collection of cuts by joining the equivalences.

To prove this, direct the incidence graph from gaps to labels for used incidences and back for unused incidences. A difference of two completions is a circulation decomposable into simple directed cycles. Every undirected cycle of length greater than four has a chord. Indeed the smallest label on a cycle has two adjacent gaps. Each gap connects to a second label. Those two labels are distinct on a longer simple cycle. Whichever gap reaches farther also admits the nearer one by the interval property. A chord of a directed cycle closes a smaller directed cycle in one direction. Flip this smaller cycle, including the chord. The reversed chord now closes a cycle on the other side. Flip that cycle too. Induction reduces the change to four-cycle switches, using feasible matrices throughout.

A switch exchanges two labels across two rows. The prefix contains two full rows, no part of either, some full rows alone, or part of one row. After a change to a single row, the first k entries of that sorted row either keep their membership or replace one label with one other label. If the other switched row is fully included, use the complement suffix, since the grand total is fixed. In every case a change in W is a single difference of two label weights. Equate these two labels for each such switch that can be made in **any** feasible completion. This proves the claim without assuming that the four-cycles currently flippable in a witness suffice.

## Exact inverse coordinates change the type of test

For one cut this partition claim fails after disclosing partial posting ordinals. In fact **any equality of sums over two disjoint sets of k labels each** can be the entire condition at a single cut. This is possible even with only one hidden position per subject.

Let x1 < ... < x(2k) be the 2k labels, alternating between the left and right sets. Give each label one undisclosed occurrence. Insert additional marker labels between consecutive x values. Every occurrence of a marker is disclosed. Arrange the subjects as follows.

* First use k rows that can choose one of the pairs (x1,x2), (x3,x4), ..., (x(2k−1),x(2k)). Retain the cut after these rows.
* Next use k−1 rows with pairs (x2,x3), (x4,x5), ..., (x(2k−2),x(2k−1)). To delimit each pair in either group, place a visible marker immediately outside the pair on each available side. Interior marker supplies are exhausted by their visible occurrences. The order of each row leaves precisely one vacant slot.
* In a new fully disclosed row list x2 through x(2k−1) in order, each with its posting ordinal equal to one, counting from zero. These occurrences are in addition to the one undisclosed copy per label. They force those hidden copies to occur before this row.
* A final singleton can therefore contain only x1 or x(2k).

For k≥2 the residual bipartite graph on positive supplies is a single cycle. Its two perfect matchings put respectively all odd and all even x labels above the cut. Marker contributions are identical. Consequently W at the cut is fixed precisely when the two requested sums agree. For k=2 the degree vector (1,2,4,3) works with all four weights distinct. Changing only the first weight to 5 breaks certainty while preserving the partition into equal weights. No test based only on label equalities suffices here. The markers may themselves all be ranked because their order is fixed.

The two conclusions concern a specified cut. Requiring *every* prefix to be invariant still reduces to equality of slot weights even with arbitrary eligibility. Conditioning on a single cut allows the changes at earlier positions to cancel.

## Decision algorithm with a witness

For general disclosures, divide the residual supply of an object at each known inverse ordinal. The fully visible anchor is fixed to the piece ending there. In every other gap its eligible copy is determined by the gap's position. The known rank fixes each piece's supply by subtraction. A forward-only disclosure contributes a singleton row. The resulting assignment model preserves slot order and the set of possible ordered weights. See [the global certificate](README.md) for the underlying proof.

Take a slot whose prefix we want. Loop over possible occupants g. In the slot's gap t of size h and local position j, replace that gap by three gaps.

* The j earlier places must take distinct labels strictly below g.
* The next place takes g.
* The h−j−1 later places take larger labels.

Reuse all chosen incidences of the original filling outside t. There are h free units. Repair the three new rows by unit augmentations from unfilled gaps through unchosen arcs to labels and back through chosen arcs to other gaps, stopping at a free unit of supply. If no path exists, the reachable cut certifies infeasibility, as in bipartite flow. Equivalently any feasible difference from this partial assignment contains such a path from the deficient row. This constructs a witness for a proposed occupant using at most h augmentations.

The prefix is now the sum over **whole** earlier gaps. For each flexible incidence between gap u and label x set the price to w(x) if u is earlier, zero otherwise. Ask for potentials satisfying

    potential(x) − potential(u) = price(u,x).

They exist iff the price of the prefix is fixed in this branch. If they exist the change around every residual cycle telescopes. If they fail, some signed cycle sum is nonzero. Within the strongly connected components the directed cycles span the signed circulations, so some directed cycle has nonzero sum and flipping it is a valid counterexample. Ignore edges between components because they cannot change. This is the classical linear-invariance step, applied after the order statistic has been isolated.

Fail when any feasible branch has variable cost or two branches have distinct costs. Otherwise the common prefix and the smallest occupant weight give the exact interval of ranks determinable at the requested address. For a target rank we need only inspect the slot selected by one witness. With N the explicit incidence graph size including vertices and d the eligible label count of this gap, time is O(d (h+1) N) after constructing the domains. Space is O(N). One filling, the split supplies and the query weights must be available. The Python program is a finite reference and performs no I/O benchmarks. In particular it cannot replace an online rank directory at these costs.

## Verification

[ordinal_test.py](ordinal_test.py) enumerates complete fillings, groups them by observed data, and checks the interval at each position by direct simultaneous comparison. The three panels test every ambiguous class of the ranked suite, plus every 127th group if a singleton. They use increasing, repeated and zero weights and add the cancellation vector on four labels. The constructed cancellation family runs from k=2 through 16.
