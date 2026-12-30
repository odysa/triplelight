# Short integral expressions and exact separation

Use the [fixed-purchase model](PROOF.md). A trade below means a signed checkerboard on four named positions, witnessed by some pair of binary realizations with the original statistics. The [context](CONTEXT.md) distinguishes this use of trades from earlier results.

## Short integral witnesses with a sharp leading constant

Let A and B be distinct completions agreeing on purchased lists, D = A − B and N = |supp D|. There is an expression for D using **at most N − 2 unit trades**, restricted simultaneously to changed endpoints and changed class blocks. Every term avoids the purchased vertices. This is a formal sum. Consecutive terms may be impossible in any single realization.

Within each block pair the positive and negative entries of D arbitrarily. This is possible because each block total is zero. There are p = N/2 pairs overall. Each pair gives

    Eᵢⱼ − Eᵤᵥ = (Eᵢⱼ − Eᵤⱼ) + (Eᵤⱼ − Eᵤᵥ).

Drop zero parts. Record the first part as a directed arc u → i labeled j inside the row class. Record the second part as an arc v → j labeled u inside the column class. These graphs balance at every vertex by the individual margins. Partition each into cycles.

For a row cycle r₀ → r₁ → … → rₖ = r₀ with labels c₀,…,cₖ₋₁, its contribution is

    Σ over 1 ≤ t < k of
      E(rₜ,cₜ₋₁) − E(r₀,cₜ₋₁) − E(rₜ,cₜ) + E(r₀,cₜ).

The root terms telescope. Each nonzero rectangle joins two columns incident to this row class through changed blocks. If the columns have different classes, both blocks are partial. If they have the same class, the two arcs come from *different pairs in that same block*. The number of pairs there is bounded by both its original edge count and its hole count. Thus slack is at least two and this trade also has a binary witness. Apply the transpose to column cycles. No auxiliary unchanged block is needed.

Let q count pairs changing both indices and L count cycles on both sides. This uses at most p + q − L terms. If both directions occur, L ≥ 2 and p + q ≤ N. Otherwise q = 0 and p ≥ 2 because a nonzero binary difference with zero row and column sums changes at least four positions. The claimed bound follows. Pairing entries that share an index removes an arc. Minimizing q alone amounts to a maximum matching of such pairs within each block.

**Tight family.** For k ≥ 2 use k active classes on each side, size k each. Index row (g,t) and column (h,s) by 0,…,k−1. Place one edge in every active block (g,h), at t = h and s = g in A and at t = h+1 and s = g+1 modulo k in B. All active vertices have active degree one. To realize the classes by degrees alone, add k private classes per axis of size k. Connect each active class g fully to opposite private classes 0 through g inclusive, symmetrically on the other side. Leave every remaining block empty. Active degrees are 1+k(g+1) and private degrees k(k−p) at private index p. They are pairwise distinct on each axis.

Take W((g,t),(h,s)) = [t ≤ h] + [s ≤ g] on active positions, zero elsewhere. Brackets denote indicator functions. A trade fixing the row class cancels the second term, and nested threshold functions bound the first term's alternating difference in absolute value by one. The transpose gives the same bound. No trade touches padding. Every active edge in A contributes two. In B the first indicator is one only for h = k−1 and the second only for g = k−1. Hence F(A) − F(B) = 2k² − 2k, so any expression needs at least that many unit terms. Here N = 2k² and the construction uses k row cycles and k column cycles of length k, attaining the lower bound. The leading constant one cannot be reduced universally.

[short.py](short.py) checks this family for k = 2…5. On small exhaustive grids it also checks expression length and exact signed identity using trades independently observed in pairs of binary realizations. Its closed trails may pass through a nonroot vertex more than once. The telescoping identity still applies, and equal adjacent labels give a zero term.

**Consequence.** For a real score, if every admissible unread trade changes the score by at most ε in absolute value, any two distinct completions of a fixed transcript differ in score by at most (N − 2)ε. Replacing N by twice the remaining edge count gives a computable conservative bound when ambiguity exists. The same triangle-inequality argument works for a translation-invariant metric on the score group.

## Separation for arbitrary scores and for multiple products

For arbitrary fixed additive-group weights define a conflict by a nonzero alternating sum on an admissible rectangle. The original decision proof works verbatim. Give every vertex a fractional mass. The goal is a conflict of least total mass.

**Dense input.** For each left class g fix its cheapest row u. For a candidate column pair j,v, a bad pair of rows has unequal values Wᵢⱼ − Wᵢᵥ. At least one differs from the value at u, so replacing the other by u preserves badness at no higher cost. For each remaining row i scan the neighboring columns, labeling j by Wᵢⱼ − Wᵤⱼ. Seek the cheapest unequal-label pair by the two-minima scan described in the [product proof](PROOF.md), permitting same-class pairs only at slack at least two. Repeat transposed. This requires O(R+C+Σ n_g m_h) group operations and comparisons with partial-cell adjacency supplied. R,C count vertices and the sum is over partial cells. This is worst-case input optimal. In a single half-full square block of even side, every position occurs in an admissible trade. Changing any one entry of the all-zero score to a nonzero value creates a conflict.

**Small bilinear input.** Suppose Wᵢⱼ = T(aᵢ,bⱼ) over a field, T bilinear and possibly vector-valued, both inputs of dimension at most r for r ≥ 1. This covers a sum of products or a vector of r products over the rationals, including exact integer data. Per class and axis sort by mass. Keep the cheapest vector and then vectors increasing the affine span of those kept. This leaves at most r+1 per class. Recompute for each separation call.

A discarded aᵢ is an affine combination of retained vectors no more expensive than i. For a fixed other row u and fixed columns j,v the alternating score is affine in aᵢ. If nonzero at i, it is nonzero at one of those retained vectors. Such a replacement cannot equal u and preserves both classes and admissibility. Repeat for each discarded corner. Consequently the dense algorithm on the retained data gives the exact minimum for the original problem. Use exact field arithmetic. Rational affine dependence does not generally preserve scores in torsion groups.

For M total vertices, P partial cells, unit-cost field operations and O(r) work per score or equality test as in dot products, the work per separation is O(M log M + r²M + r³P) with incremental elimination. This is independent of expanded block areas. Arbitrary bilinear maps must additionally charge their evaluation cost. The same split-cover threshold argument then applies to these conflicts. None of these operation counts is a latency estimate.

[separate_check.py](separate_check.py) compares both procedures with enumeration of all candidate rectangles. It includes a score modulo six for the dense version and integer dot products and vectors of products for the affine version. These finite checks concern candidate masses. They do not solve the covering LP.
