# Which individual answer ranks have an exact address?

We use the [complete-subject observation model](../join-prefix-coverage-01/README.md). The [prefix tests](INTERVALS.md) and [endpoint lemma](RANK.md) also admit a transposed rank sweep. We also give an independent first-slot computation and count addressable answers, including cases where the object is unknown.

## Model and criterion

A block has r nonempty subject rows with ordered lengths dᵢ. The block has m distinct object keys g, addressed in ascending physical key order, and n = Σdᵢ slots. Each g occurs c(g)>0 times. A filling is any binary matrix with these row and column sums, read left to right in each row as a sorted list of object keys. The only correlations between rows are their column counts. There are no anchors or forbidden subject-object pairs. Assume feasible margins.

For a target inner relation, w(g) is its known nonnegative integral degree at g, including zero for absent keys. A slot x with key F[x] emits w(F[x]) consecutive inner ordinals. Write W(x) for the mass in slots strictly before x. The total W(n) = Σ c(g)w(g) is invariant under the choice of filling. Thus routing to an entire block is exact. We use zero-based slots, ranks and ordinals and left-closed right-open answer intervals.

**Theorem.** Rank k < W(n) has the same address (x,j) under every filling if and only if

    W(x) is invariant, j = k − W(x), and 0 ≤ j < μ(x),
    where μ(x) = min{ w(g) : g occurs at x in some filling }.

Necessity follows from k = W(x) + j in every filling and from the occurrence of ordinal j in that slot. Sufficiency follows by direct substitution. Equal pairs require no assertion about the object label. For a certain cut x this gives the interval [W(x), W(x)+μ(x)). All such intervals are disjoint since each is a subset of the corresponding slot's range in any single filling. Therefore the exact number of addressable ranks is the sum of μ over certain cuts x < n. An uncertain cut contributes zero.

If a cut is uncertain then not every address is fixed. Otherwise one could count ranks with fixed owner before that cut and recover its mass. If every cut is certain, all addresses are fixed by subtraction. This justifies the all-cuts baseline and rules out full recovery in any additional block.

**Examples.** Two rows of length 1 and two labels of count 1 give words AB and BA. With weights 1 and 2, rank 0 has address (0,0) in both fillings even though the first key varies and W(1) is uncertain. Rank 2 always belongs to slot 1 but its ordinal varies between 1 and 0. With both weights 1, every address is fixed and neither key is fixed.

## Exact row projection from the transposed inequalities

For any row of length d let T denote its possible d-element set of objects. Sort all row lengths in nonincreasing order b₁,…,bᵣ and append bᵣ₊₁ = 0. Define

    Dₕ = Σ_g min(h,c(g)) − Σ_{i=1}^h bᵢ
    Cₕ = {g : c(g) ≤ h}
    Uₕ(d) = Dₕ + max(0, d − bₕ₊₁),       0 ≤ h ≤ r.

T is possible exactly when |T ∩ Cₕ| ≤ Uₕ(d) for every h. To see this, delete the specified row, reducing each chosen column by one. Among the remaining rows, the top h lengths have sum Σ_{i=1}^h bᵢ − max(0,d−bₕ₊₁), for h<r. The column capacity Σ min(h,c(g)) decreases by |T ∩ Cₕ|. Equal totals persist. Gale–Ryser on this residual matrix gives the claimed test, and h=r repeats |T|≤d. Feasibility ensures Dₕ≥0.

This family of quotas is nested. The maximum number of selected keys in a set X is

    ρ_d(X) = min_{0≤h≤r} ( Uₕ(d) + |X ∖ Cₕ| ).

Each term is an upper bound. Start with any feasible partial subset of X and extend it within X until maximal. Each element still missing from X must be blocked by some tight quota. The largest tight set then contains every missing element and witnesses equality. The empty constraint h=0 covers the case of no missing elements. Applying the same argument to all labels extends the partial subset to d, since a d-set exists. We may therefore require any feasible singleton g∈X at the start of this construction.

For a key g possible in this row, its earliest and latest possible zero-based positions are

    ℓᵢ(g) = dᵢ − ρ_{dᵢ}({h : h ≥ g})
    uᵢ(g) = ρ_{dᵢ}({h : h ≤ g}) − 1.

The extremal sets can each include g by the singleton argument. We only need the two endpoints.

**Implementation.** Keep Eₕ = Dₕ + |X ∖ Cₕ| in a lazy segment tree. Inserting a key with column count c increases all entries h<c by one. Maintain minima of both Eₕ and Eₕ−bₕ₊₁. Let k be the number of rows of length at least d. The rank is the smaller of min_{h<k} Eₕ and d + min_{h≥k}(Eₕ−bₕ₊₁). Two sweeps in opposite key orders compute every requested bound on the entire block, without per-band flow or sorting individual row supports. The binary matrix itself is never an input to these computations.

## From row projections to all certain cuts

For completeness this section summarizes the exact guard result proved in [the interval proof, §§1–5](INTERVALS.md). Sort objects by descending count, breaking ties by physical key. At a tight k, the sum of the top k counts equals Σᵢ min(k,dᵢ), so each row attains its own upper bound. Rows with degree equal to a tight k are completely fixed. Include the trivial tight cut at 0.

Between consecutive tight cuts a,b with b−a>1, the active rows satisfy a<dᵢ<b. They must take all a preceding labels A and dᵢ−a variables from the band V of b−a labels. Other rows take either all of V or none. These independent bands comprise the remaining freedom. Every variable can be present or absent in each active row. Write f,z for the first and last active row in physical order, Lᵢ for the number of slots before row i, and g₋,g₊ for the least and greatest *physical keys* in V.

The guard theorem uses two facts. First, for any two active rows the graph of variable pairs that can be exchanged by a checkerboard switch on those two rows in some filling is connected. Hence any unequal variable weights give a switch across f,z that changes all intervening prefix masses. Second, a prefix in a single active row has invariant mass precisely when all variables that may enter its prefix and all forced labels whose prefix membership can change have a common weight. Reversing the key order gives the suffix version. The proof uses the connected exchange graph at an extremal feasible row and accounts for forced labels displaced by a variable. Consequently all certain cuts are captured by the following equality tests. Ranges refer to inclusive cuts.

| Keys required to have equal weights | Range |
|---|---|
| g₋, g for g∈V | [L_f + ℓ_f(g) + 1, L_z] |
| g₊, g for g∈V | [L_z, L_z + u_z(g)] |
| h∈A, g₋ for active i≠z, and h∈A, g₊ for i=z | [Lᵢ + ℓᵢ(h) + 1, Lᵢ + uᵢ(h)] |

Omit empty ranges and self-equalities. The number of tests is at most n+m. Each variable occurs in at least one active slot and induces at most two records. Every forced occurrence contributes at most one. For any fixed cut x, the graph Gₓ on all labels with these active edges gives a universal equivalence. W(x) is certain exactly when the weight assignment is constant on each component of Gₓ.

A key is fixed at x exactly in a row of fixed degree set, or at a mandatory occurrence with ℓᵢ(h)=uᵢ(h). No variable in an active row can be fixed, since it may be absent. A representative word built by filling each successive row with the highest residual column counts, then sorting that row by physical key, supplies a possible label for each slot. This construction is feasible by bipartite Havel–Hakimi. Indeed, if a selected label is missing from the current row and a lower-priority unselected one is present, a remaining row contains the former without the latter by the counts. A two-row switch repairs this choice and leaves the other choices for the current row intact. A representative key may only be disclosed if the slot is fixed, and a representative prefix only at a certain cut.

## The first uncertain cut in each run

Evaluate all violated tests via difference arrays. If x and x+1 are both certain, μ(x) = W(x+1)−W(x). If x is certain and x+1 is uncertain, use [the endpoint-color lemma](RANK.md). Store the minimum weight seen at either end of a violated test beginning at x+1. This is exactly μ(x).

To see why, let S be the possible keys at x. For **every** hypothetical weight assignment, certainty at both cuts is equivalent to certainty at x and a common weight on S, by taking the difference. Therefore Gₓ ∪ Gₓ₊₁ and Gₓ with a clique added on S give the same component partition. A binary coloring distinguishes any two different partitions. Contract the components of Gₓ, which are monochromatic for the current weights. The only nontrivial component remaining consists of the classes meeting S, and at least two colors occur there. Each such color meets a violated edge along a path to another color. Every violated edge in this union must start at x+1 since x is certain. This proves equality of the endpoint **weight set** and the support weight set. An equality endpoint need not itself be a possible label at x.

The solver retains a representative prefix per slot for this offline audit. For rank k in range, binary search the greatest representative prefix ≤k to obtain a candidate x. Any universal address must agree with this representative. Return (x,k−W(x)) only after checking the criterion. The search handles zero weights by taking the last such prefix. It never publishes a possible key in place of a known key.

## Independent exact first-slot test

At the block start W(0)=0 is free. The following reference computes μ(0) and the possible first labels from the margins without computing guards, a rank tree or a filling. For the first row d=d₁ give each label of frequency c a deadline

    δ(c) = min_{h≥c} Uₕ(d).

The constraints for a set T are equivalent to packing its unit jobs in slots 1,…,d before or at their deadlines. For the forward direction, if δ(c)≤t then c is at most the largest h with Uₕ(d)≤t. The corresponding quota bounds the number of such jobs by t. Sorting by deadline therefore gives a schedule. Conversely all labels of Cₕ have deadline at most Uₕ(d), imposing that quota. Deadline zero excludes a key.

Process keys in descending physical order. Accept a job in the latest free position at or before its deadline whenever possible. This attains maximum cardinality for every processed suffix. If position t is the first free one, all earlier assigned jobs have deadline <t because t was always free. Every rejected job must also have deadline <t. At most t−1 of these jobs together can be selected, and every job of deadline at least t has been accepted. If every position is full, capacity d is attained.

Stop at the first suffix filling d positions and let z be its smallest key. No feasible first label is larger than z. The suffix itself witnesses z. For each smaller key g with positive deadline, replacing the job in position 1 by g is feasible and leaves g smallest. Thus the first-slot support is precisely every g≤z with positive deadline. Its minimum weight, size-one status and, in that case, key independently check the general solver at every real and tiny block. Degree histograms give all deadlines in linear work. A predecessor structure with path halving fills the schedule.

## Exact key support at any slot, even with an uncertain starting cut

There is a second consequence of the transposed projection that concerns keys. It can be used independently of any weights. Put h₀ = max{h : Uₕ(d)=0}. The usable key list K for a row of length d is the increasing list of g with c(g)>h₀, precisely those allowed as a singleton by every quota. The extension argument shows each such key occurs in this row in some filling.

Build a feasible row B⁻ by visiting K in increasing order and accepting each key whenever the nested quotas allow. Do the same in decreasing order for B⁺, presenting both finished rows sorted in increasing order. For a zero-based position j the exact possible label set is

    Sⱼ = { g∈K : B⁻[j] ≤ g ≤ B⁺[j] }.

Indeed the greedy runs maximize the number of elements from every growing prefix or suffix by the tight-quota argument. Therefore B⁻ and B⁺ give simultaneous lower and upper bounds on every sorted key. For a key g in the displayed interval, B⁻ contains at least j+1 keys ≤g and B⁺ contains at least d−j keys ≥g. The singleton argument gives a feasible filling with g at position at least j and another with g at position at most j. Both have that same row-key incidence. Remove their common cells. The residual symmetric difference decomposes into alternating simple cycles since each vertex sees equal degrees of both colors. Flipping cycles one at a time stays feasible, preserves the common cell and moves the position of g by at most one on each step. Hence g can occur at j. This also gives a direct proof that a feasible key's positions in a row form an integer interval.

The filter c(g)>h₀ is essential. With row lengths (1,1,3) and counts (2,1,2), the first two positions may contain keys 0 and 2 in either order. The middle key 1 is consumed by the last row. This is an interval in K despite the gap in the unfiltered key order.

All rows of the same degree share the same conditional support pattern. For any such pattern, the two endpoints are monotone over j. Thus a sliding minimum over K gives every μ in that row with linear work once the two extreme rows are built. The extra work for many distinct degrees can outweigh this saving. The main Rust solver uses the guard endpoint method and independently checks the block's first slot by deadlines. The [separate finite implementation](support.py) tests this all-slot theorem by comparing exact key sets with exhaustive realizations.

## Scope and complexity

With r,m≤n and two weight coordinates, the main implementation uses O(n) words per block and O(n log(n+1)) work. The element count, guard count and representative work are input-sized. A further aligned scalar objective takes O(n+m) work to evaluate existing guards and prefixes. The current binary computes both objectives together. It retains reusable scratch arrays and uses one global dictionary of aligned degree pairs, plus per-target block buffers. The standalone census accepts trusted blocks up to 2²⁰ slots and weights up to 300,000,000, with checked source shape and application-specific totals. Prefixes fit in u64 under these limits.

This is a statement about physical ordinals under exactly the stated marginal information. It cannot recover an unknown object from its degree, decode an inner subject without that object's list, or promise a particular order to an unordered SPARQL query. Extra order constraints, RDF-specific restrictions, anchors, repeated edges and partial rows define different uncertainty sets.
