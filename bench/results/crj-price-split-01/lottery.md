# A linear program for a price-blind lottery on a known graph

**Scope.** Fix the complete prefix menus, oriented occurrence keys and graph. Let an opponent choose independent normalized nondecreasing concave prices g_v, each flat after m copies. The schedule's distribution is public, but the realized price is fixed before the schedule is drawn. The comparator buys a feasible prefix allocation under these prices. It sees the graph and the prices. We minimize the ratio of expected cost to the comparator's optimum. The task is offline. A graph-aware lottery does not imply a randomized bound under hidden graph access.

Assume a finite graph and at least one demand not initially free, so the comparator's bill is positive. Remove all purchases beyond the last useful rank of each root. These cannot help any demand, and deleting them never increases a bill. We treat m as the smaller of the price cutoff and the largest possible same-key multiplicity. All occurrences of one position have the same orientation. That last condition drives both the representation of a lottery and the cut.

## One draw suffices

Use one real marginal x_i in [0,1] per prefix threshold i. Within a cursor these numbers are nonincreasing. Every maximal-false-cell constraint gives x_i+x_j≥1 for a forward i and reverse j. The purchase of each occurrence is the purchase of its corresponding prefix. Gaps between consecutive useful ranks can use the later threshold's variable.

Every lottery on feasible plans satisfies these constraints. Conversely, draw t uniformly in (0,1). Buy forward i if x_i≥t, reverse j if x_j>1−t. Prefixes stay closed. If forward i is skipped, then x_i<t and x_j≥1−x_i>1−t. All constraints hold on every draw. Midpoints between consecutive distinct values in {0,1}, forward x_i and reflected reverse 1−x_j give a finite lottery with interval lengths as probabilities. It has at most one more support point than the number of thresholds.

At key v write T_j(x_v) for the sum of the j largest incident marginals, padding by zeros. For an arbitrary lottery with the same x, min(k_v,j) dominates the number purchased from those particular j occurrences on every draw. Its expectation is at least T_j(x_v). Under the threshold draw the purchase events are nested at this key because the orientation is fixed. On each draw, all successes occur in an initial segment sorted by decreasing marginal. The lower bound is attained for every j on the same draw distribution. Decomposition into capped lines gives the same simultaneous minimum for every admissible tariff.

This is the Lovász extension for cardinality-based submodular charges. The prefix clauses are essential. A tariff that combined opposite roles could charge a positive amount for either of two complementary half-probability events. Their union would have probability one, exceeding their maximum individual marginal.

## The price choice and its comparator fit into one flow

Let u_v=T_1(x_v) and h_v=T_m(x_v). For a fixed comparison vector b and trial ratio R≥1, at key v consider

    E min(k_v,j) − R min(b_v,j).

Its increments are Pr[k_v≥j]−R for j≤b_v and Pr[k_v≥j] afterward. A maximum occurs at j=1 or j=m. Every normalized concave tariff is a convex combination of those two and the intermediate capped lines. Thus for the **worst independent assignment**, only the two endpoints are necessary. An endpoint can be different at every position. The total worst signed gap is

    ∑ h_v − min_b ∑ min(R b_v, R + h_v−u_v).

This uses h_v−u_v≤m−1≤R(m−1) when removing the cap from b_v in the first term. In particular, a position never used online still costs R in this comparison when it is used offline. See the [fixed-schedule oracle](ratio.md) for the complete cut construction.

## The linear program

Minimize R subject to the following.

* Require R≥1, 0≤x≤1 and the prefix and pair inequalities above.
* For every key v, require 0≤u_v≤1, x_i≤u_v on incident occurrences and u_v≤h_v≤m u_v. Introduce t_v∈[0,1] and one z_i≥0 per occurrence. Require z_i≥x_i−t_v and h_v≥m t_v+∑_{i at v} z_i.
* Use the [prefix network](ratio.md) with independent flow variables unrelated to the online marginal variables. Bound each occurrence arc by R and each key's hub arc by R+h_v−u_v. Satisfy flow conservation at internal vertices and send ∑ h_v units from source to sink. Flows are nonnegative. Hard implication arcs can have capacity equal to the total number of occurrences. This suffices because the target flow is at most that number at the exact epigraph values.

For exact marginals, the least admissible h_v is T_m. Indeed m t+∑ max(x_i−t,0) bounds every m-term sum and attains the largest at an mth largest marginal, or t=0 if there are fewer than m. The least u_v is the maximum marginal. Both exact choices jointly satisfy the constraints. The affine upper capacities therefore encode the maximum signed gap test by max-flow/min-cut. Feasible lotteries give feasible LP solutions at their true worst ratios.

Conversely, any epigraph overestimate only raises the cost assigned to every fixed endpoint scenario. More precisely, for b=0 the term is h_v and otherwise it is max(u_v−R,h_v−R min(b,m)). This is nondecreasing in both u_v and h_v. Even if the finite bound on implication flows limited a slack solution, every cut representing a feasible comparator still has capacity at least the target flow. Thus drawing from x with exact costs never exceeds an LP-feasible ratio. No equality constraint on a maximum and no product of variables is needed.

The LP has linear size in the explicit occurrence inventory and staircase clauses. Rational LP algorithms give an exact polynomial-time solution in that input size. This statement includes the price adversary, a feasible comparison network and a lottery over **all** feasible schedules. It does not bound the time to discover the menus. Keeping the graph unknown changes the information model.

## A price of determinism

Round at t=1/2. If d copies of a key are purchased, at least d marginals there are at least a half. Hence min(d,j)≤2T_j for every j. The deterministic result costs at most twice the optimal lottery under each tariff in the simultaneous domination argument. The ratio of the best deterministic worst-case guarantee to the optimal randomized one cannot be bounded by a constant smaller than two uniformly in m.

For the two [equal chains](bound.md) put N=2m−1, a=mX+2N and b=X+2N. Every deterministic allocation pays at least a under one assignment and the cheapest comparison costs b. Conversely, taking all forward has worst ratio a/b because its bill never exceeds a and a full low chain with N entrances is unavoidable as a cost floor. For a lottery take the uniform mixture of all forward and all reverse. For any assignment with pure bills A and B the comparator optimum is min(A,B), so the ratio is at most (a+b)/(2b).

No lottery improves this. The opponent can mix evenly between the two swapped role assignments. Any feasible deterministic plan costs at least a+b summed over the two scenarios. To see this, preserve one exhaustion per pair and discard additional work. Each split's cost is concave in the number of forward choices under either assignment. The sum has value a+b at both endpoints. The denominator b does not depend on the assignment. Averaging in either order proves optimality. The gap is 2a/(a+b), tending to 2m/(m+1) with long paths and then to two as m grows.

## Sharp value of the lottery under a marginal envelope

Let each realized tariff be concave. Scale by the known positive first price at each key. Suppose the marginal prices δ_i satisfy δ_1=1 and 0≤δ_i≤d_i with a known nonincreasing envelope d_1=1 and ∑ d_i≤B. Different keys may use different envelopes. In particular, a plateau from m gives B=m. The optimum offline lottery has ratio at most D=(1+B)/2. Optimizing the known upper envelope H gives deterministic guarantee B. The two bounds coincide for B=1, and the lottery improves the guarantee for B>1. For both guarantees we compare against the optimum at the realized prices.

**Proof.** Consider a zero-sum game. The row player buys a feasible allocation and the column player chooses both a tariff assignment and a feasible comparison allocation. The row player minimizes the difference between its bill and D times the comparison bill. With finitely many occurrences, each tariff has a polytope of possible values. It suffices to use the finite sets of extreme points because the difference is linear in those values. By the minimax theorem it suffices to give a response to each distribution over the column choices. The prices and comparator are allowed to be correlated.

For a fixed such distribution let p_i be the comparator's marginal probability of purchasing each occurrence. Define

    a(t) = D t / (B − (B−1)t)
    f(t) = a(t) for t≤1/2 and 1−a(1−t) otherwise.

The function f increases, is continuous at a half and satisfies f(1−t)=1−f(t). Convexity of a and a(1/2)=1/2 imply f≤a. Its derivative on either half is at most B/D≤D. Therefore x_i=f(p_i) preserves every prefix and pair inequality. Use the threshold lottery for these x, independently of the realized column choice.

At a key, sort occurrences by p_1≥p_2≥… and let I_i mark their purchase by the comparator. The lottery costs ∑ E[δ_i] f(p_i) in expectation, by nesting. The comparator pays at least ∑ δ_i I_i for each realization, as the largest b marginal prices occur first. This step uses concavity. For i≥2 use f(p_i)≤D to get

    E[δ_i(f(p_i) − D I_i)] ≤ d_i (1−p_i) f(p_i).

The bound uses no independence between δ and I. The term is nonpositive if I_i=1, and at most d_i f(p_i) otherwise. Choose z in [0,p_1] maximizing (1−z) f(z). The contribution to the expected difference at this key is at most

    f(p_1) − D p_1 + (B−1)(1−z)f(z)
    ≤ [B−(B−1)z] f(z) − D z ≤ 0.

The first inequality uses the Lipschitz bound between z and p_1, and the second uses f≤a. Restore the first-price units, sum over positions and apply minimax. This also works with a smaller arbitrary menu contained in the stated class. The linear program above specializes to the full plateau family.

**Sharpness.** Use the two common chains with N=m and X long, and mix equally between the two swapped roles. Set the higher charge to the envelope h, and the other to the unit first-touch price. If h(m)=B, the same split calculation forces expected ratio at least

    ((B+1) X + 4N) / (2 X + 4N).

The lower bound tends to (B+1)/2. For a plateau at m this needs only m possible visitors on each side. With N visitors and a larger posted cutoff, replace m by min(m,N) for the lottery bound. For a deterministic fixed-graph choice, N=2m−1 suffices on a matching. With a [complete product of demands](bound.md#a-hard-limit-on-visitors), N=m forces the full factor B.

## Relation to prior work

[Mastin, Jaillet and Chin](https://web.mit.edu/~jaillet/www/general/rand_mmr_final.pdf) study randomized minmax **additive** regret, including interval costs and comparator-dependent extremal scenarios. [Becker, Halffmann and Schöbel](https://arxiv.org/abs/2612.05257) consider reductions of uncertainty sets for minmax regret, including relative regret. The latter is a preprint. A generic generating-set argument for the normalized concave family retains all capped lines. The signed increment calculation above eliminates the interior ones even though marginals within a posting must be ordered.

Shared thresholds for submodular costs are standard. See [Bach, Proposition 4](https://arxiv.org/pdf/1511.00394#page=11). Concave cardinality gadgets are standard as well. See [Veldt, Benson and Kleinberg](https://www.jmlr.org/papers/volume24/22-0305/22-0305.pdf). The combination used here depends on the prefix clauses, the absence of cross-role charges and the two-price reduction. It provides a compact flow formulation on a fully known graph. These citations do not establish a priority claim.
