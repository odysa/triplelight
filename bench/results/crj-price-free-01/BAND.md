# Two unpaid constraints can hide an integer choice

With only one neutral component, the ratio between the required slot count and the relaxed count can grow linearly in complete deliveries. With many neutral components, even a feasible point of the full cost lattice need not give an integer schedule. This construction uses dense demand products so that a single paid probability can also distinguish minimum support two from three. The [matched construction](MATCHED.md) addresses sparse demands.

## A four-cap construction

Use the [four-root sides and complete demand products](SMALL.md). Use positive integer parameters with $a,r,p,q$ even.

| Type | Forward histogram | Reverse histogram | Difference |
|---|---|---|---|
| Paid candidate $(a,r)$ | $(8,a+2,2,r+1)$ | $(8+2a,2,r+2,1)$ | $(a,0,0,-r)$ |
| Neutral weight $n$ | $(8+pn,2,2+(p+2q)n,1)$ | $(8,2+(2p+q)n,2,1+qn)$ | $(0,pn,-qn,0)$ |

A demand from a forward root of neutral block $i$ to a reverse root of neutral block $j$ imposes $z_i\le z_j$ on the reverse bits of each draw. Both constant neutral assignments remain legal. Write $y_i=\mathbb E z_i$.

Let $h$ be the total number of blocks, $A=\sum a$, $R=\sum r$ and $N=\sum n$. Choose the least $L\equiv h\bmod 2$ satisfying

$$
2L\ge8h+pN,\qquad 2L\ge 2h+A+qN,\qquad
2L\ge2h+R+pN,\qquad L\ge h+qN.
$$

Add the same padding to both sides of the first block. Its histogram is

$$
(2L-8h-pN,\ 2L-2h-A-qN,\ 2L-2h-R-pN,\ L-h-qN).
$$

All added entries are even and nonnegative. The padded forward histogram is $(2L,2L-qN,2L+2qN-R,L+R-qN)$. Substitution gives the all-forward vector $o=b+(0,0,qN,R)$ and global floors $b=L(7,12,15,16)$. These floors are attained separately by choosing each type uniformly in its favorable direction. Every cover contains a whole side of every block. Extra purchases to repair implications cannot reduce the independent floors and strictly increase any price containing $E$.

A side with $U$ cells has $(U+1)/2$ vertices, since each vertex but the terminal one contributes two events. The two binary connectors add $2(h-1)$ vertices. Summing over sides gives $V=7L+A/2+3h-2$ vertices, $V-1$ arcs, $8h$ roots and $B=32L+R$ complete deliveries.

Write $s=\sum n_i y_i$ for expected selected neutral weight. We will fix $\mu=1+2c/L$ for a positive integer $c$. The unpaid constraints are precisely

$$
N-\frac{30c}{q}\ \le\ s\ \le\ \frac{24c}{p}. \tag{1}
$$

All four targets $\mu b$ are integers. The switches are whole-side choices on the minimizing face. In a projected residual order, tied blocks with no forced equivalence give distinct free purchase classes. All milestones in one tied block switch together, and closed choices distinguish different blocks of an acyclic implication system. Any implication through auxiliary vertices is already reflected by the realized assignments.

### Interior version

Use one paid candidate $(14cD,32cD/(D-1))$ for $D\ge2$ with $D-1$ dividing $c$. Price $16U+7(D-1)E$ ties both sides. Dividing the common price by its floor-weighted denominator gives $\mu$. Equality forces reverse probability $1/D$. Whenever (1) contains a value in $[0,N]$, mixing all and no neutral choices realizes that value. We may draw the paid choice independently of the neutral assignments. Thus the dual bound is exact. At $D$ draws the required paid height is one. When the constructed optimal law has strict slack in both middle rows, every optimal price gives them zero weight. Both paid orientations occur, forcing $w_U/w_E=16/[7(D-1)]$ and paid period $D$. Nonempty intersection of (1) with $[0,N]$ alone would not guarantee this all-price conclusion.

### Endpoint version

Use candidates $(14c,18c)$ and $(32c,32c)$. Price $U+E$ forces the first reverse and ties the second, leaving one paid-changing class. The minimum is $23L+46c$ over the floor-weighted denominator $23L$. Equality forces the second forward. The paid heights $(j,0)$ work for **every** draw count $j$.

When (1) has a strictly feasible law the middle caps must have zero weight in every optimal dual. The two endpoint weights must both be positive, since $\mu>1$. Their ratio $w_U/w_E$ lies in $[1,9/7]$, exactly the prices for which the first reverse and the second forward are both minimizing choices. At either endpoint one candidate ties. In the open interval neither ties. The paid period is one for every such dual because the paid target is itself attained on a whole-side plan. Repeated copies of $E$ are combined throughout.

## Linear amplification with a single neutral switch

In the interior version take $D=2$, $c=m\ge3$, one neutral block of weight one, $p=48(m-1)$ and $q=60(m+1)$. The construction gives $L=60m+62$ and price $16U+7E$. The paid probability is $1/2$. The neutral probability must satisfy

$$
\frac12+\frac{1}{2(m+1)}\ \le\ y\ \le\ \frac12+\frac{1}{2(m-1)}.
$$

At two draws paid height one is integral, and neutral height $1+1/m$ lies strictly inside the required interval of heights. A single draw fails the paid probability, so the relaxed minimum is two. In any actual schedule its length $j$ is even, and a grid probability strictly above $1/2$ is at least $1/2+1/j$. Hence $j\ge2(m-1)$. Equality is attained by $m$ neutral and $m-1$ paid reverse choices. The graph always has 32 demands and 16 roots. The complete delivery count is $B=32L+64m=\Theta(m)$.

For the matching order bound, fix integer paid heights at $D$ and suppose only one neutral purchase height remains. Auxiliary-only steps can be projected away. Order constraints restrict that height to an interval with integer endpoints. Between adjacent integers all largest-count sums are affine in the height, with integer intercepts and integer slopes. Each slope has magnitude at most $B$. Intercepts may have order $DB$. Indeed every owner's purchase count is fixed or changes at unit speed, and the ranking changes only at integer heights. If every right-hand side is integral, a nonempty feasible interval on such a segment has an endpoint with denominator at most $B$. Multiplying all heights and $D$ by that denominator preserves feasibility by homogeneity, yielding an integer schedule. Thus amplification by a factor of order $B$ is possible and tight in this setting. This applies also to integer floor-tightened total budgets, since scaling preserves feasibility against the scaled original budgets. Exactly one free neutral height is being varied, with all others fixed at integers.

## Hardness transfer

Use the [CLIQUE encoding](MATCHED.md) with raw total $W$, target $\tau$ and requested count $D\ge1$. Adjust the two padding weights by the same $z\in\{0,\ldots,D-1\}$ so $D\mid 3W-\tau+z$. They become $3W-2\tau+z$ and $2W+z$, the second still requiring the first. The new total $P=2(3W-\tau+z)$ is divisible by $2D$. The first padding weight alone is again necessary at half the total, leaving exactly $\tau$ to the original choices.

Add a gate of weight $H=DP$ required by every inner choice. Implement all these weighted choices as **neutral** blocks. Total weight is $N=H+P$. A draw selects either zero or $H+u$ with $u$ an attainable inner weight between zero and $P$. The desired mean weight

$$
T=\frac{H+P/2}{D}=P+\frac{P}{2D}
$$

is integral by construction. Put $K=2D+1$, $X=KT+1$, $Y=K(N-T)+1$ and

$$
c=XY,\qquad p=24KY,\qquad q=30KX.
$$

Apply the endpoint version. Equation (1) becomes $T-1/K\le s\le T+1/K$. The all-or-none neutral law with probability $T/N$ is strictly feasible. The slacks before interior rescaling are $24Y$ and $30X$, so the optimal-price characterization above applies. At every $j$, the integer paid heights $(j,0)$ and real neutral heights $jT/N$ witness the relaxation.

Even the **full integer affine lattice** admits the continuous center. Its mean is

$$
(\mu b_1,\ b_2+pT,\ b_3+q(N-T),\ \mu b_4).
$$

The plan with no neutral switches has the same paid coordinates. An edge can be switched by itself once the gate and both endpoints are already selected. That unit change supplies the vector $(0,p,-q,0)$ as a difference of two actual price minima. The displayed mean is therefore in the joint affine lattice since $T$ is integral. This is a lattice point satisfying all upper bounds. It differs from $\mu b$, which lies outside the affine hull of price minimizers because it would require $s=T-1/K$ and $s=T+1/K$ simultaneously. Testing membership of the upper-bound vector would impose invalid equalities on unpaid caps.

For $1\le j\le2D$, the interval for total selected weight has radius $j/K<1$ about the integer $jT$. Thus the total must equal $jT$. The only candidates are $D$ and $2D$.

- For $j<D$ the target is positive and below $H$.
- For $D<j<2D$ the target lies strictly between $H+P$ and $2H$.
- At $j=D$, the total $H+P/2$ requires exactly one nonempty selection and its inner weight must be $P/2$. This is equivalent to a clique.
- At $j=2D$, the sum $2H+P$ is always attainable. Use one gate with no inner choices and one gate with all inner choices. Keep every other neutral selection empty.

For the excluded ranges use $(D-1)T=H-(D+1)P/(2D)$, $(D+1)T=H+P+(D+1)P/(2D)$ and $(2D-1)T=2H-P/(2D)$. At $D=1$ both ranges are empty. This proves the exact gap, including at-most budgets.

For the interior version fix $D\ge2$ and multiply $c,p,q$ by $D-1$ for integrality. The neutral band is unchanged. Both $D$ and $2D$ slots admit the required paid counts. The joint lattice argument now applies to totals at multiples of $D$, starting from the required mix of paid choices with no neutral switches. The paid period alone cannot decide feasibility.

### Size and support

Here $v,e$ count vertices and edges of the CLIQUE instance. There are $h=v+e+5$ blocks at the endpoint and $h=v+e+4$ in the interior. One demand per implication gives $16h+v+3e+3$ demands. These do not add arcs to the data tree. For fixed $D$, $N=O_D(v^3)$ and $V,B=O_D(N^2)$. For unary $D$, $P=O(v^3+D)$, $N=(D+1)P$, $X=O(N)$ and $Y=O(DN)$. Substitution bounds graph size by $O(D^2 N^2)$ at the endpoint and $O(D^3 N^2)$ in the interior, before identifier bit costs. No polynomial expansion in $\log D$ is claimed.

**Deciding whether an optimal lottery exists on at most two plans is NP-complete.** Hardness holds on the interior reduction's degree-three trees with unreachable demands. The minimum supports with arbitrary probabilities are two and three respectively, even for $D=2$.

For $D\ge2$ the interior law requires paid reverse probability $1/D$. Hence one plan cannot work. A two-plan optimum has one plan per orientation with probabilities $1/D,(D-1)/D$. It realizes a $D$-slot optimum and forces a clique.

Given a clique, take its gate and half-total witness once with paid reverse, and empty neutral choices $D-1$ times with paid forward. On any instance use the two nonempty selections at $2D$ slots, both with paid reverse, and repeat the empty selection with paid forward on the other $2D-2$ slots. This uses three plans. Both laws have the required paid probability and neutral mean.

For membership, guess two feasible prefix plans, compute the optimal ratio by the [flow LP](FACE.md) and check a single probability in $[0,1]$ against the rational linear cap inequalities. Thus a feasible-support approximation with factor strictly below $3/2$ would solve CLIQUE. The approximation statement assumes P differs from NP and requires returning a feasible lottery or a valid upper estimate.

The endpoint version with $D\ge2$ always has minimum unrestricted support two. The all-or-none law works, while the one-draw band excludes every plan. At the smallest exact slot count its minimum support is two for a clique and three otherwise. Indeed, in a no instance the $2D$-slot sum $2H+P$ requires exactly two nonempty draws because $H+P<2H+P<3H$. They must be distinct since repeating a single one would require inner weight $P/2$. The other slots are empty neutral choices.
