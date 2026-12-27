# How many plans does the planner actually need?

For every fixed plateau m≥2 the worst additive loss from limiting the [optimal offline lottery](lottery.md) to at most k arbitrary plans is **Θ(1/k)**. The lower bound uses unit first prices, at most two roots visiting a position, negative reachability and ordinary FIFO traversals. Its graph is explicit, including the private entrances and terminating replies. Arbitrary mixing probabilities are permitted. The random draw occurs after prices are fixed. This theorem does not count bits of randomness or bound online running time.

**Upper bound.** Take an optimal threshold lottery and replace its uniform real threshold by a uniform draw from j/(k+1), j=1,…,k. Keep forward ≥ and reverse > at complementary thresholds. Each new marginal is at most (1+1/k) times its original value, directly by counting grid points. Purchase events at each oriented key remain nested. The expected capped costs are sums of largest marginals. Hence for every price assignment the expected bill rises by a factor at most 1+1/k. The loss in ratio is at most (m+1)/(2k) by the full-lottery guarantee. The multiplicative statement itself needs no fixed m. For m=1 all prices are known and one plan suffices.

## Realizing a finite lower bound without weights

Let k≥1 and n=2(k+1). Use i=1,…,n, R=6/5 and

    q_i = 13/25 − (i−1)/(25(n−1)),
    X = 900(n−1),     U = X/R = 750(n−1),
    L = X+4,           D = n(74n−84).

All groups have disjoint vertex sets. A single role root with a deterministic bill P follows its own directed path for P replies. Use (P−1)/2 edges when P is odd. When P is even, use (P−2)/2 edges and add a self-loop to the terminal vertex. Each edge costs one reply and every visited vertex one final END. Reverse all edges for a reverse role. A **double** consists of two distinct roots with one private edge each to the start of a common path for X more replies. Each private entrance uses two replies at a different key sequence. When both roots exhaust, the total charge is L+Xβ, with β∈[0,1] the average second price of the X common keys. All values in this interval are possible, independently across doubles.

Each group i has the following two choices. Zero means buying the whole reverse side, one the whole forward side.

| Coordinate | Choice zero | Choice one |
|---|---|---|
| x_i | double L+Xβ_i | single L+U(1−q_i) |
| y_i | single L+U q_i | double L+Xη_i |

All displayed lengths are positive integers, because U q_i=390(n−1)−30(i−1). Add one separate pair with two single sides of length D, providing unavoidable cost D. This absorbs the private entrance terms exactly. Summing the arithmetic progression and its squares gives

    ∑ q_i(1−q_i) = n/4 − n(n+1)/(7500(n−1)),
    D = 10U ∑ q_i(1−q_i) − 2nL.

Demand every local forward–reverse pair for each x coordinate. Demand every pair from either forward y_i root to every reverse root of either type in groups j≥i. Add the separate pair. These demands use O(n) suffix descriptors and the graph has O(n²) edges. All pairs are negative. Only exhaustions can answer them, also with meeting enabled.

Every plan dominates a binary plan obeying

    x_i ≤ y_i,     y_1 ≥ y_2 ≥ … ≥ y_n.

Indeed mark x_j as one whenever a reverse x_j search was not exhausted. Mark y_i as one whenever at least one reverse search anywhere from group i onward was not exhausted. Every marked forward side had to be exhausted by the demands. Each unmarked reverse side was exhausted already. Project the separate pair to one completed side, with the same cost D in either orientation. Conversely, the binary inequalities imply all demanded pairs are covered. Projection preserves the support cap and can only reduce charges. A position on a common path is either bought twice or never in a projected plan. The two prices at such a position suffice for any m≥2.

## Signed comparison at the exact optimum

Use one threshold for both coordinates, setting x_i=y_i=1 when the threshold is at most q_i. Every draw obeys the binary inequalities. Compare a general lottery with marginals p_i=Pr[x_i=1] and r_i=Pr[y_i=1] against a fixed feasible binary comparator with bits c_i,d_i for x_i,y_i. For its signed gap at R take the high price for each double skipped by the comparator, and low for each purchased one. Each coefficient has the required sign, because R≥1. All assignments used are independent choices of admissible prices.

Suppress i and set E=(1−R)L+U q(1−q). Direct subtraction gives the two signed terms at the worst assignment

    x: E + X [(1−q)/R − c] (p−q),
    y: E + X [1−d−q/R] (r−q).

For example the x double is charged its extra X exactly when c=1. The contribution from this extra price to the difference is then X(1−p). For the threshold lottery both variable parts vanish. The sum of the constants 2∑ E plus (1−R)D is zero by the formula for D. Thus the threshold lottery achieves ratio at most R simultaneously against all feasible comparators and their prices.

For the reverse inequality two comparator plans suffice as a proof device. Set θ=8/15. With probability θ set all d_i to one and c_i=[p_i<q_i]. Otherwise set all bits to zero. Both plans are feasible. Set each price as above for the selected comparator, without observing a draw from the tested lottery. The two possible price assignments can depend on the public distribution.

Set A_i=1−θ−q_i/R and B_i=2θ−1−(1−2q_i)/R. Both are at least 1/30. If r_i≥q_i, the expected x term beyond E is nonnegative for either sign of p_i−q_i. The y term beyond E is X A_i(r_i−q_i). If r_i<q_i, then p_i≤r_i<q_i. Replacing p_i by r_i can only reduce the expected x term, since (1−q_i)/R−θ<0. The resulting total beyond 2E is X B_i(q_i−r_i). Summing and adding the constant pair, the expected signed gap is at least

    (X/30) ∑ |r_i−q_i|.

Some fixed assignment therefore gives a nonnegative gap. This proves that the unrestricted optimum is exactly R. Equality requires p_i=r_i=q_i at all i. Thus the two bits agree almost surely and the ordered y bits force exactly n+1 distinct projected plans at the optimum, ignoring the interchangeable separate pair.

## Limited support

With at most k plans, the ordered y bits allow at most k+1 different r_i levels. With s levels, grouping consecutive indices of equal r_i into s blocks yields total absolute error at least (n−s)/(25(n−1)). For a block of l≥2 indices, use the distance between the first and last q, and the triangle inequality. As n=2(k+1), the signed gap forced above is at least Xn/[1500(n−1)].

The expected comparator bill at the two assigned prices is at most

    D + 2nL + U ∑ [θ(1−q_i)+(1−θ)q_i] ≤ 3nU = 5nX/2,

using ∑ q_i=n/2 and q_i(1−q_i)≤1/4. Therefore some assignment gives a ratio at least

    6/5 + 1/[3750(n−1)].

Indeed if both signed gaps were smaller than the stated increment times their respective comparator bills, their weighted sum would contradict the lower bound. Under each assignment the actual optimum can only cost less.

This gives the claimed lower order even with arbitrary plan weights. [A nested family](support.md) with the same exact support requirement has a smaller Θ(1/k²) penalty. In this construction the independently selectable x bits let the comparator expose absolute errors at many y cutoffs at once. The ordered y choices still restrict the number of probabilities a lottery can represent.

[Executable checks](levels.mjs) test the physical counts, projection, payoff and integer identities. [Afiouni et al.](https://ojs.aaai.org/index.php/AAAI/article/download/33474/35629) analyze support-constrained strategies in general games. Our conclusion is for this prefix problem, with a graph-specific lower bound. It makes no claim of priority for the study of limited-support games.
