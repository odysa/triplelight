# A FIFO family where an optimal lottery needs many plans

The [price-blind planning LP](lottery.md) uses one random threshold. This does not mean a coin choosing between two traversals always suffices. Even with plateau 4 and unit first prices, a graph with 8n cursors can require **n+1 different plans** in every optimal lottery. On this family the best additive error with t plans is Θ(1/t²) for n≥4(t+1). These are offline statements about an oblivious price adversary.

## Graph and demand

Fix n≥1, Z=6n+3. In group i=1,…,n put four distinct sources and four distinct targets. The four forward searches each start with a private path of length one edge, then visit a common directed chain with Z+2i replies. For the four reverse searches use private paths of i+1 edges and a shared chain of Z−2i replies, reversing all edges. A private edge costs a neighbor and an END for its origin. A common chain of odd length X replies has (X−1)/2 edges and a final empty row. The chains of different groups and roles are disjoint. All prices are normalized at one, nondecreasing, concave and flat from four copies. Prices vary independently per oriented posting.

Demand every pair from a source in group i to a target in group h with h≤i. There are 8n(n+1) demands, expressible by 4n target prefixes if targets are ordered by group. Every answer is negative. For either the meeting or the two-endpoint rule the only possible witness is an exhaustion of at least one of the two roots.

The plan indexed by k=0,…,n exhausts all reverse roots in groups up to k and all forward roots afterward. Every feasible prefix plan dominates at least one such plan componentwise. Take k to be the last group in which some forward root was not exhausted, or zero if there was no such root. Its unsatisfied forward side forces all reverse roots through group k. The remaining forward roots are exhausted by definition. This deterministic projection never raises any cost or the number of plans used. It applies equally to a comparator.

## A square game with an explicit saddle

Against a fixed comparator plan j, charge the minimum price on its positions and the maximum on the others. This maximizes every plan's cost minus R times the comparator cost for R≥1, simultaneously. Whenever a position is used it has the same multiplicity in every projected plan that uses it. On shared positions the two charges are 1 and 4. Each private position costs one.

At low prices a forward group costs Z+2i+8 and a reverse group Z+6i+8. Taking forward when the comparator takes reverse costs an extra 3Z+2i. Taking reverse when it takes forward costs an extra 3Z−2i. Both are strictly positive, so j is a cheapest comparator for its own assignment. Its bill C_j and the excess W(k,j) of plan k over that bill are

    C_j = n(Z+8) + n(n+1) + 2j(j+1)
    W(k,j) = 3Z |k−j| + j(j+1) − k(k+1).

Hence a lottery of value R=1+γ or better exists exactly when it can make L_j=E_k W(k,j)−γ C_j nonpositive for all j.

Give adversary columns j=0,…,n the respective weights

    y = (3Z+2, 2, …, 2, 3Z−2n) / (6Z)

with n−1 interior entries. Group i uses reverse in a comparison with probability (3Z−2i)/(6Z), equalizing the two choices. Thus E_y W(k,j) is independent of k. Put

    γ = [∑_{i=1}^n (9Z²−4i²)/(6Z)] / E_y C_j.

Then ∑ y_j L_j=0 for every lottery. For this signed test no normalization by a random denominator is needed. In particular some column forces ratio at least 1+γ, and **every** optimal lottery attaining it must tie in every column. All y_j are positive. For the game whose entries are ratios, the adversary therefore uses probabilities π_j=y_j C_j/E_y C_j.

For later use write D=3Z, T=n(n+1), B=C_0 and G=E_y C_j. Summing the squares in the previous formulas gives G=B+T−2T/27 and

    γ = (Dn/2−T/27)/G = (484n+241)/(428n+698).

Write a=2γ−1. Consecutive differences satisfy

    L_j−L_{j−1} = 2D (Pr[k<j]−1/2) − 2a j.

All columns tie exactly when Pr[k<j]=1/2+a j/D for j=1,…,n. These values define a unique lottery with strictly positive mass at every k. Indeed 1/2<γ<3/2 from the displayed fraction, so 0<a<2 and even the final prescribed cumulative probability is below one. The tied columns have common excess zero, proving optimality. Projection shows that no unprojected lottery with fewer than n+1 plans works. This uniqueness claim concerns the projected game only.

For n=3 the exact value is 25725/13874. The four plan probabilities are proportional to 893718, 19656, 19656 and 815094. The best two-plan value is 51948/27828. The small middle masses are necessary for exactness.

## Cost of a finite plan budget

Let t be the number of allowed plans. Let δ be the increase in the worst ratio over 1+γ. We prove matching orders for this family.

For the lower bound put z_j=δ C_j−L_j and b=a+2δ. All z_j are nonnegative and ∑ y_j z_j=δ G. The centered second difference of z at j is 2b−2D Pr[k=j]. Partition [0,n] at the positive interior plan masses. There are at most t+1 gaps. On a gap of length l, all interior second differences are 2b.

The sum over each gap, counting endpoints at half weight, is at least b(l³−l)/12. Average the sequence with its reflection about the midpoint. Its weighted sum is unchanged. The symmetric sequence is a constant plus b times squared distance from the midpoint. The closest grid point is within 1/2, and the mean squared distance with these weights is (l²+2)/12. This proves the bound, including a unit gap. Since y_j≥1/D, convexity of the cube yields

    δ ≥ a [n³/(t+1)² − n] / (12 D G).

For n≥4(t+1) this is Ω(1/t²).

For an upper bound take t≥2 and h=ceil(n/(t−1)). Put grid points at multiples of h and append n if needed. Round k from the optimal lottery to its cell endpoints, preserving its conditional mean. The concave term −k(k+1) in W can only help. For column j the absolute value term is affine on every cell except possibly the one containing j in its strict interior. The chord error of an absolute value on that cell is at most h/2. Only strict interior plan masses change and each has mass a/D. The total increase in E W is at most D(h/2)h a/D≤h². Thus δ≤h²/B. For t=1, W≤Dn+T and C_j≥nZ give a constant upper bound.

### Matching leading term

Suppose t→∞ and n/t→∞. Place t−1 distinct even centers c_i at the nearest even integer to in/(t−2) for i=0,…,t−2, rounding the last downward. Define

    u_j = min_i (j−c_i)²,    H = ∑ y_j u_j,
    δ = a H/(G−2H),         b = a+2δ.

The end centers are 0 and n or n−1. Internal weights are 1/D. Between centers at distance l the sum of squared nearest distances is l³/12+O(l), by summing the squares of the integers through l/2. Thus H is asymptotic to n³/(12 D t²). The last endpoint has bounded contribution, negligible under n/t→∞. In particular H=o(G).

Allocate mass b(c_{i+1}−c_i)/D at each integer midpoint, and mass 1/2+b/(2D) at zero and 1/2−b(2c_{t−2}+1)/(2D) at n. These masses sum to one and are positive for sufficiently large n and t. This uses exactly t plans.

The centered second differences of b u equal 2b away from midpoints and 2b−2b(c_{i+1}−c_i) at each midpoint. They match those of z. At the boundary u_1−u_0=1 and z_1−z_0=2b−D(2 Pr[k=0]−1)=b. Thus z−b u is constant. Its weighted sum is δG−bH=0. This proves z=b u≥0. Combining with the lower bound gives the optimal additive loss

    δ_t ∼ a n³ / (12 D G t²).

The limit concerns this graph family, within the stated regime. The number of plans in a lottery and the number of unbiased bits needed to sample it are different questions.

## General instances

The preceding rate is a family result. The threshold representation gives a uniform guarantee on all instances. Sample uniformly from t grid points j/(t+1), j=1,…,t with the complementary endpoint convention in [the LP](lottery.md). Every purchase with marginal x has new probability at most (1+1/t)x on either role. The nested events and top-j representation give that same factor on cost for every admissible price. This is a multiplicative loss relative to the optimal lottery independent of graph size.

See [Afiouni et al.](https://ojs.aaai.org/index.php/AAAI/article/download/33474/35629) for general games with limited support and [Lipton and Young](https://www.cs.ucr.edu/~neal/publication/Lipton94Simple.pdf) for uniform small-support approximations. The graph-specific argument exploits the ordered comparator and the separate prices. The [control](terraces.mjs) enumerates all nonempty support restrictions through nine groups. Its independent witnesses for larger groups use the closed formulas. No timed RDF query improvement follows from these planning bounds.
