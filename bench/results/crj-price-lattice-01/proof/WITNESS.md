# Unpaid coordinates and pure plans

The [chain theorem](README.md) covers all coordinates carrying a positive dual price. Two constructions show why extending the conclusion takes care. Both use disjoint forward and reverse regions. All demands are negative. The paired and meeting proof rules coincide because no arrivals can meet. For each demand at least one of its two searches must exhaust. Under positive delivery price a nonempty prefix short of exhaustion can be removed without losing a proof, so minimizers choose whole searches.

A root with one edge to a common hub costs two private events followed by the events at that hub and beyond. A hub followed by a path of $j$ edges contributes a common suffix of length $2j+1$, including the terminal list end. Reverse paths give the same counts in reverse orientation. All paths and hubs described as private have disjoint vertices.

The first construction consists of two stars. Add a single arc from the reverse hub to the forward hub. It changes neither inspected adjacency and gives a tree of diameter three. In the second construction connect the components by a tree of arcs directed from reverse components to forward components. A reverse search reads incoming lists and a forward search reads outgoing lists. No connector is inspected. [The fixed-count construction](DRAW.md) also gives every queried root a nonempty first list.

## Unpaid coordinates can encode CLIQUE

Start with $n$ forward roots, all pointing to one sink, and $n$ reverse roots, each reached from a common source. Each search exhausts in three events. Demand the $n$ matching pairs. Put $F=n+2$. Add $F$ forward roots with the same hub, each paired with two new reverse roots with the same reverse hub. Add one more reverse root paired with two new forward roots in the same manner.

At least $L=n+F+1$ searches must be bought. Equality requires taking all $F$ forward anchors, the one reverse anchor and one side of each matched pair. There are $2L$ private events and two shared cells. More searches increase both $U=C_1$ and $E=C_r$ since each extra search adds two private events and at most one shared cell can disappear. Any matching choices respecting further demands thus minimize the price $U+E$.

Write $x_i=1$ for the forward choice in pair $i$. A demand from forward root $i$ to reverse root $j$ imposes $x_j\le x_i$. Directed cycles of such requirements tie copies into groups. When $m$ matched pairs choose forward, the cost at cap $k$ is

$$
C_k=2L+\min(k,F+m)+\min(k,n+1-m).
$$

Choosing all matched pairs forward minimizes each cap since it gives the most unequal split with both sides positive. For $q>L$ searches, $C_k\ge 2q+\min(k,q)$, strictly above the all-forward value. The full game therefore has factor one and $U+E$ is a supporting price. Cap two already separates every other matched choice. The distinction matters here. We ask about **all price minimizers**, even when only one of them is a pure winner of the full game.

Take two independent groups of sizes two and three. The attainable $m$ are $0,2,3,5$. The full vectors have affine rank three because the three second differences at $F+2,F+3,F+5$ distinguish the last three points from the first. Any chain changes the purchases at most twice and has rank at most two. This counterexample survives positive prices at both endpoints and exact inspection.

For a general reduction, take a simple graph $G=(V,A)$ and an integer $3\le p<|V|$. Put $b=1+\max(|A|,\binom p2)$. Use a group of $b$ copies per vertex and one copy per edge, so $n=b|V|+|A|$. Each selected edge must select both endpoints. The value $m=bp+\binom p2$ occurs exactly when there is a $p$-clique. The large base fixes the vertex count, and the smaller part must include every possible edge on those vertices.

### Which lattice do three unpaid coordinates generate?

For this stronger claim assume $|A|\ge1$. Excluded trivial cases can be decided directly. Set $q=bp+\binom p2$ and $t=F+q$. The three caps $t-1,t,t+1$ lie strictly between 1 and the maximum root count $r=3n+5$. The linear form $\ell(z)=2z_2-z_1-z_3$ counts cells of multiplicity exactly $t$ on these coordinates. Only the forward shared cell can contribute.

At $m=0$ the projected vector is $3L(1,1,1)$. Subtract it from each vector to get

$$
\Delta(m)=
\begin{cases}
(0,0,0) & m<q,\\
(-1,0,0) & m=q,\\
(-1,0,1)-(m-q)(1,1,1)&m>q.
\end{cases}
$$

Both $n$ and $n-1$ are attainable by selecting everything and then omitting one edge. Since $n-q\ge2$, their differences generate $(1,1,1)$ and $(-1,0,1)$, a basis of the integer kernel of $\ell$. The offset lies in that kernel. If there is a clique then $\Delta(q)$ has image one. Thus the affine lattice is exactly the integer plane $\ker\ell$ on no instances and exactly $\mathbb Z^3$ on yes instances. Each graph has $O(|V|^3)$ matched pairs, with polynomially many demands.

For a specified nonzero nonnegative rational cap price and three designated coordinates, each of the following decisions is NP-complete.

- Does some minimum-price plan have $\ell\ne0$?
- Do the projected vectors have affine rank three?
- Do they generate the entire integer affine lattice $\mathbb Z^3$?

The reduction gives hardness for each question. A weighted cut verifies any claimed minimizer in polynomial time. Four vectors suffice for full affine rank. For the last question fix one attainable offset and use differences from it. Full generation is equivalent by integer normal form to gcd one for the absolute determinants of triples of differences. A nonzero determinant has polynomial bit length, and every strict gcd decrease at least halves it. Thus polynomially many triples certify the answer. Universal vanishing of $\ell$ is correspondingly coNP-complete. Computing a generating set would decide these questions. In particular, an algorithm recovering the general all-cap lattice in polynomial time would imply P equals NP.

## A period of one can leave a hard witness problem

This second construction has a nontrivial game value and strictly positive weights on $U$ and $E$. Even when the target is integral and the period is one, deciding whether a single optimal plan exists can decide CLIQUE.

**A trade.** For a positive even integer $a$, make $2a+1$ forward roots pointing to one sink. Make $2a+1$ private reverse roots, of which $a/2$ have no predecessors and the rest have one private predecessor. Demand the complete bipartite product. The two price-minimizing ways to cover the block are all forward or all reverse. Their costs are

$$
C_k^{\rm f}=4a+2+\min(k,2a+1),\qquad
C_k^{\rm r}=5a+3.
$$

Relative to reverse, forward changes $(U,E)$ by $(-a,a)$. Extra purchases raise $E$. Across disjoint blocks impose $x_j\le x_i$ by demanding any forward root of block $i$ against any reverse root of block $j$. Every closed choice still attains the minimum of $U+E$.

**An exact weight requirement.** In the preceding clique construction replace the vertex weights by $2b$ and edge weights by $2$. Assume the graph has at least one edge, since the edgeless case is trivial. Call the sum of these small weights $W$ and the target $t=2(bp+\binom p2)$. Thus $0<t<W$. Add two independent blocks of weights $4W$ and $3W$. Let

$$
d=8W,\quad x=4W+t,\quad y=4W-t,\quad M=2d+1.
$$

The total weight is $d=x+y$. A choice of forward blocks with weight $x$ must include the $4W$ block and omit the $3W$ block. Omitting the first leaves at most $4W$, while including both already exceeds $x$. The remaining weight requirement is exactly the clique test.

**Fixing the target by extra demands.** Let $h$ be the number of blocks including the two large ones. Their all-reverse cost is $R=5d+3h$ at every cap. Add a disjoint background with forced endpoint costs

$$
A_U=yM+d-R,\qquad A_E=xM-R.
$$

To build it, set $J=A_E-A_U=2tM-d$. This is positive and even. Make two pairs of forward roots, with respective shared suffix lengths $J-1$ and $1$ at separate hubs. They contribute $J+8$ to $U$ and $2J+8$ to $E$. Supply the remaining $A_U-J-8$ units with isolated forward roots. This number is nonnegative since $2y-x=4W-3t>W$, $h\le W$ and $W\ge4$. Pair every background forward root with a single reverse root having a private path long enough to cost strictly more than $A_E$. All background forward searches together minimize every cap. Their charge is $A_E$ already at cap two. All sizes remain polynomial.

The endpoint minima are $yM$ and $xM$ because choosing all forward or all reverse in the trade blocks respects all implications. Their price sum has minimum $dM+d$. The dual lower bound is $1+1/M$. Equality requires the expected forward weight to be exactly $x$, giving the endpoint target $(y(M+1),x(M+1))$. Its difference from the vector with all trade blocks reversed is $(-x,x)$. The difference lattice is $2\mathbb Z(-1,1)$ because every weight is even and an edge block of weight two can be toggled once its endpoints are selected. Thus the period test always returns one.

**Checking every other cap.** Always choose the large $4W$ block forward and the $3W$ block reverse. For the small blocks use any distribution of feasible choices with expected forward weight $t$. Such a distribution always exists by mixing all forward with all reverse in proportions $t/W$ and $1-t/W$. If a clique exists one may instead use just its deterministic choice.

For $k\ge2$ let $z=k-1$. Lower bound $b_k$ by the background plus the sum of independent block minima. At weight $a$, the excess over this separate minimum is $(a-z)_+$ when choosing reverse and $\min(a,(z-a)_+)$ when choosing forward. The total expected excess has the following bounds.

- For $1\le z\le3W$ it is at most $3W-z+W<x$.
- For $3W\le z\le4W$ it is at most $W$.
- For $4W\le z<8W$ every small block has saturated, giving excess $z-4W+t\le x-1$.
- For $z\ge8W$ every block has saturated, so $b_k=xM$ and the excess is $x$.

In the first three ranges the bounds are at most $x-1$ and $b_k\ge xM-d$, so $b_k/M>x-1$. All cap ratios are at most $1+1/M$. At cap one equality follows from the target. This proves the stated game value and shows that a single optimal plan exists exactly when there is a clique. Otherwise the exhibited two-plan distribution suffices. The proof concerns support size here. The two probabilities need not be equal. The intermediate inequalities are strict since $M>d$. Every optimal cap dual therefore uses only $U$ and copies of $E$, with equal total weights on the two types by the tie between the two displayed plans. Every cap on this price face is an affine sum of block choices, including unpaid caps. Knowing all of those affine coefficients still leaves a hard choice of a feasible plan.

### Why the exact minima and the upper witness matter

At intermediate caps the independent block floor can be strictly below the true optimum, which can itself be below the minimum over closed block choices. With small weights two and eight, target two and the constraint $z_8\le z_2$, [the independent cover check](independent.py) obtains 6,699, 6,700 and 6,701 respectively at cap six. An extra one-event reverse exhaustion repairs an otherwise incompatible choice. The argument above uses the first quantity only as a lower bound.

Even exact endpoint expectations do not certify every cap for an arbitrary law. Take ten vertices with one edge and $p=3$. Then $W=82,t=30$. Choose all small blocks forward. Choose just one large block forward, the larger with probability $t/W$. Both endpoint targets hold. At cap 17 the independent minima are attained together with all small blocks reverse and both large blocks forward. The true minimum is 469,512, but the proposed expectation of 469,876 exceeds $469512\,(1314/1313)$. This is why the upper construction fixes the large orientations.

## Checks

The first reduction is exercised on actual rooted networks for all 64 labelled four-vertex graphs with $p=3$. The second reduction is checked by its formulas on the 63 nonempty graphs and by direct rooted cuts in two smaller examples of opposite feasibility with the same period. The four-vertex runs validate finite instances. The general claims use the arguments above. See [the full check inventory](CHECKS.md) and [the proof for any fixed draw count](DRAW.md).
