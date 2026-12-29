# Two unpriced caps on small trees

In the [table problem](FACE.md) a single unpriced cap permits rounding. Here the successful roundings for two unpriced caps are disjoint. The price is positive on $U=C_1$ and $E=C_4$ only. Every cap is affine on the minimizing face. The examples isolate an integer constraint on a neutral component even after all paid counts have been fixed.

## Realizing the examples

Each block has four forward and four reverse roots. Demand the full $4\times4$ product. A side is specified by the histogram $h$ of posting cells with multiplicities one through four. Its curve has coordinates

$$
C_k(h)=\sum_{i=1}^{4} h_i\min(i,k),\qquad E=C_4,\quad U=C_1.
$$

Every $k\ge4$ repeats $E$ even if all roots are bought. Charge one event per neighbor and one per list end. For even $h_1\ge8$, positive even $h_2,h_3$ and positive odd $h_4$, give private starts $h_1-6,2,2,2$ events. Two starts merge into a segment of $h_2/2$ vertices, then meet the third before a segment of $h_3/2$ vertices. The fourth joins at a terminal path of $(h_4+1)/2$ vertices. Reverse the arcs for a reverse side. No cell belongs to two sides.

Make one start per forward component a leaf of an outward full binary tree. Make one start per reverse component a leaf of an inward full binary tree. Direct one arc from the outward center to the inward center. No connector is traversed. All first lists are nonempty. The resulting graph is an orientation of a simple tree with maximum undirected degree three. Every demand is unreachable under both paired and meeting rules. One endpoint must exhaust. Therefore a complete product requires a whole side, and positive weight on $E$ strictly excludes extra events. Every price minimum uses one full side per block. Use 0 for forward and 1 for reverse, so a switch height is the number of reverse draws.

## A 45-vertex tree with an interior paid height

| Block | Forward histogram | Reverse histogram | Change in $(U,C_2,C_3,E)$ |
|---|---|---|---|
| Paid | $(8,4,4,3)$ | $(12,2,6,1)$ | $(2,0,0,-2)$ |
| Neutral | $(10,2,8,1)$ | $(8,8,2,3)$ | $(0,2,-2,0)$ |

With reverse probabilities $x,y$, the mean is $(40+2x,62+2y,78-2y,82-2x)$. The single-cap floors are $b=(40,62,76,80)$. All four corners minimize $U+E=122$. Consequently $\mu\ge122/120=61/60$. Equality requires $x=1/3$ and the two unpaid upper bounds give

$$
\frac{11}{30}\le y\le\frac{31}{60}.
$$

Taking $y=1/2$ strictly satisfies both. Thus this price certifies the exact optimum and any optimal dual must leave both middle caps unpaid. Since both paid choices occur in an optimal law, the aggregate endpoint prices must be equal. All optimal duals give the same face.

For $D=3$ the paid height is **one**. The neutral height must lie in $[11/10,31/20]$, which contains $3/2$ and no integer. Even replacing each unpaid total budget by its integer floor permits height $3/2$, giving totals $(122,189,231,244)$. The paid equalities alone force $3\mid D$. At six draws take paid height two and neutral height three. This is the minimum. There are 32 demands and 961 feasible whole-root selections. Among the six three-draw multisets meeting the paid equalities, three satisfy cap two alone and the other three satisfy cap three alone.

## An 83-vertex tree with period one

| Block | Forward histogram | Reverse histogram | Change |
|---|---|---|---|
| Forced | $(12,4,2,5)$ | $(16,2,6,1)$ | $(2,0,0,-4)$ |
| Paid | $(8,6,2,5)$ | $(16,2,6,1)$ | $(4,0,0,-4)$ |
| Neutral | $(12,2,14,1)$ | $(8,14,2,5)$ | $(0,4,-4,0)$ |

Here $U+E$ forces the first block reverse and leaves the other two choices free. The face has mean $(75+4x,114+4y,143-4y,150-4x)$ with $x,y$ for the last two blocks. The global floors are $(73,114,139,146)$. The price lower bound is $225/219=75/73$. It is attained precisely when $x=0$ and $7/146\le y\le57/73$. The paid target is already a plan's endpoint vector. At one draw the paid height zero and neutral height $1/2$ give integral mean $(75,116,141,150)$ with strict unpaid slack. Neither integer neutral height works. Two draws attain the optimum.

The price projection can even be constant. At price $3U+2E$ the first block is still forced reverse, the second is forced forward, and the neutral switch remains free. The same optimal law certifies this dual. The failure is genuinely due to the two unpaid caps.

[The graph check](checks/check.py) enumerates the directed posting cells and feasible whole-root choices. The [report](checks/report.json) includes the accepted multisets by cap. On these faces all purchase milestones within a tied block switch together. Independent block choices separate the tied blocks, identifying exactly the free purchase components without needing a flow reconstruction. The [larger family](BAND.md) removes the objection that testing the lattice on every coordinate would suffice.
