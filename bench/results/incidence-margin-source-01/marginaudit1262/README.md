# Independent audit of full-list plans from binary margins

[The argument audit](REVIEW.md) covers the proof, a strict-drop simplification, the one-exception identity, and a separating low-corner family. The oracle and the proposed planner have separate implementations.

## Running the checks

Keep the pinned current planner at ../margin1261/plan.py. The historical first.py is an unchanged local snapshot. The two SHA-256 values are checked by implementation.py. The runner accepts no data files and uses only Python's standard library. It writes one canonical JSON line on success and raises on any mismatch.

~~~sh
python3.12 -IBS -Werror verify.py tiny
python3.12 -IBS -Werror examples.py
python3.12 -IBS -Werror verify.py 4x4
python3.12 -IBS -Werror verify.py family
python3.12 -IBS -Werror verify.py full
MARGIN_REVISION=first python3.12 -IBS -Werror verify.py full
~~~

Use a fresh destination for each saved result. A second interpreter such as Python 3.14 can independently regenerate and compare the current output. Across historical revisions compare the mathematical signature, since the planner identity field changes.

* tiny includes all dimensions from zero through two, plus structural tests at coincident and overlapping blocking thresholds.
* MxN checks a single grid, with M+N at most eight.
* family checks the original high-corner examples for parameters two through five, retaining every filling, probe mask and the actual degree messages. The reported witness is a probe mask, with the first m bits indicating selected rows and the next n bits selected columns.
* full checks every grid from 0×0 through 4×4, also 2×5, 3×5 and the transposes, then family. The boundary t=2 family repeats one 4×4 margin class as a named check. The grid count labeled_matrices excludes the named family checks. The other coverage counters include them.
* examples.py checks the separate low family for t=3 through 9 by explicit constructions, plus a run-compressed t=10^35 planner check. It independently tests the smaller low example by projections.

## Independence and coverage

1. observations.py enumerates all binary matrices for each exhaustive grid and retains all realizations whose two margin vectors are nonincreasing. It never quotients out equal-degree rows within a margin class. The number of labeled matrices restored by permuting the two margin vectors is checked against 2^(mn). Larger named cases instead fill row subsets recursively against remaining column counts.
2. Every subset of full lists is projected explicitly on every retained matrix. A response bucket is the collection of matrices returning precisely the same selected row and column contents. Replacing unobserved cells by zeros is unambiguous within a fixed mask. A bit set records all masks for which a particular pair shares a bucket. For numeric messages the oracle directly evaluates the requested products on the original edges and marks exactly the masks having an unequal-answer pair in a bucket.
3. On the exhaustive grids, all assignments from {−1,0,1} are checked. All equality partitions on either axis are also tested symbolically. For each partition pair and filling, aggregate the edge counts by the two message classes. Equal class-count arrays throughout a bucket imply equal answers for every assignment. Conversely, if two actual arrays in a bucket differ by a nonzero four-corner contrast of magnitude z, their answer difference is z times the product of the two distinct class-value differences. This certifies failure for **every** assignment realizing those ties. An unresolved mask, where unequal arrays occur without a sufficient contrast witness anywhere, is an error. The oracle assumes no necessity of such witnesses. It uses no cut, threshold, interchange existence test or candidate formula.
4. proposal.py derives candidate sets from the margin cuts separately. The admissible probe masks are predicted as the intersection, over independent pieces, of the upward closures of local options. Both the full threshold formula with ties and the strict-drop reduction are compared bit for bit with the observation oracle. Equality proves exactness of the minimum for every nonnegative price vector on these instances. Each safe mask contains an admitted canonical plan and supersets cannot lower cost. Conversely, assigning price zero on an arbitrary safe mask and one outside it would expose any missing subset witness.
5. As a direct pricing check, every binary fee vector on the exhaustive grids is minimized by scanning the fee-sorted masks against observation truth. The canonical choice must be the same cheapest, numerically least mask. Identical cost problems reuse the same solution. The binary_minimizers counter includes that logical reuse. Three further tariffs use degrees, orientation-dependent prices and a mixture of zero and very large integer prices. The independent decoder checks class-count recovery for all combinations of canonical local choices through six lists and for the degree-priced witness on larger cases.
6. implementation.py checks the supplied run-length planner against the independent optimal joint and single-direction prices. It verifies actual list selection, cost, forced ranks and coverage with the three additional tariffs and every tested tie partition. It also tests all binary tariffs through four lists. Orders are permuted and equal adjacent bands compressed. Bounded infeasible sorted pairs must be rejected. Two large compressed cases use a scale of 10^45+1.
7. interchanges.py independently compares actual local 2×2 patterns, the residual cut inequality over every row subset, the original threshold rule and the strict-drop version. It tests both orientations, every induced pair graph, all tied extreme choices, both one-exception bounds and the Cartesian product cardinality of distinct local fillings.

The signature commits to the sorted-margin trial order, each tie pattern, the oracle's mask truth and three canonical price witnesses. The full integer and price claims concern only the enumerated sizes. General validity rests on the proof.
