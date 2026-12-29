# The number of equally likely draws can be quadratic

**Claim.** In the [rooted posting-price game](../../crj-price-game-01/GAME.md), a batch of 14 demands on an acyclic graph can have all of the following properties.

* The optimal ratio is $13/12$. A distribution on three plans attains it.
* Every required expected cap count is integral. Each coordinate by itself has period one. Both independent changes of workload are primitive integer vectors.
* An optimal lottery implemented by $D$ equally likely draws with repetition exists exactly when $25j^2-1$ divides $D$. The graph has $174j+45$ vertices and $174j+41$ arcs.

Here $j$ is any even integer at least four with $j\not\equiv 2 \pmod 3$. Thus an implementation restricted to a fixed number of fair bits cannot realize an exact optimum on this family. The statement concerns a fixed list of equiprobable draws. Variable-length sampling falls outside the restriction.

## Model

A plan buys prefixes of rooted forward and reverse traversals. Each delivery consumes one oriented posting cell. A cell delivered $m$ times contributes $\min(k,m)$ to $C_k$. Write $b_k=\min C_k$ over feasible plans. The objective is to minimize $\max_k \mathbb E[C_k]/b_k$. These caps cover nondecreasing concave prices with zero intercept. We use positive-length reachability, one predicate and fixed FIFO order.

All queried pairs are in different weak components. A demand is decided by exhausting either root. Every optimum of a price with a positive linear term uses whole streams or empty streams. Removing any nonempty proper prefix would preserve feasibility and strictly improve that price. For the individual cap minima removal is weakly improving. In each complete bipartite demand block, a cover must include all forward or all reverse roots. At a positive linear price it uses exactly one side.

Our largest cell multiplicity is three. We write workload triples for caps $1,2,11$. Every cap from three to eleven agrees with the last coordinate. This also lets us distribute the linear weight equally across all nine of these caps.

## Building the graph

Set $t=5j$. Count one cell for each outgoing edge answer and one end marker for each visited vertex. Reverse edges use separate addresses. The [generator](coupled.py) builds three disjoint blocks. Every forward and reverse component has a fresh set of vertices.

| Block | Forward roots | Reverse roots | Private forward cells | Forward cells of multiplicity two | Forward cells of multiplicity three | Reverse stream lengths |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| A | 3 | 2 | 6 | $9t$ | 3 | $3,11t+7$ |
| B | 3 | 1 | 6 | 9 | $3t$ | $4t+17$ |
| Background | 5 | 1 | $a=3j+3$ | $b=21j-39$ | $c=36j+36$ | $a+2b+3c+2$ |

The multiplicities describe the choice of every forward root of the block. In A and B, two roots enter a shared directed segment and then a shared tail. A third root enters the tail directly. The three entering edges and three private end markers give six private events. The background uses separate tails with two and three entering roots. A private path on one of those roots raises the number of private events from ten to $a$. All reverse streams are disjoint paths.

A tail of $h$ vertices contributes $2h-1$ events. A segment of $h$ new vertices leading to an existing vertex contributes $2h$. A forward chord skipping one vertex adds one delivery without changing reachability. The generated graphs use four such chords in total. They are acyclic and every demand crosses two disconnected components. Counting vertices in A, B and the background gives $10t+11$, $7t/2+16$ and $(213j+36)/2$ respectively. There are eight weak components. Adding the four chords to the forest gives the stated arc count.

## Supporting price and exact target

Use $w=(7,1,1)$. Equivalently, all eleven cap weights may be strictly positive with values $(63,9,1,1,1,1,1,1,1,1,1)$. This scales every charge by nine. The background must take its forward side since its reverse stream costs more at every cap.

Taking all forward roots costs

$$
o=(12t+24,\ 24t+36,\ 27t+39)+(a+b+c,\ a+2b+2c,\ a+2b+3c).
$$

Replacing the forward side in A or B by its reverse side changes the workload by

$$
x=(2t+1,-7t-2,-7t-5),\qquad
y=(t+2,-2t-7,-5t-7).
$$

Both changes have zero dot product with $w$. The **entire** minimizing set of workloads is $o,o+x,o+y,o+x+y$. Each change is primitive. In fact the gcd of the two changes on each single coordinate is one. The three gcds divide $3,45,24$ respectively. Since $t=5j$ is even and $t\not\equiv1\pmod 3$, no factor two, three or five survives.

Taking coordinate minima gives $b=12g$ with

$$
g=(10j+2,\ 16j+2,\ 19j+5).
$$

Define $T=13g$. The supporting cost $w\cdot o=w\cdot T$ implies a ratio of at least $13/12$ for every lottery. Equality requires support entirely on price minima and equality at each positively weighted cap. In particular the expected workload must be $T$.

## Why a small support still needs many equal draws

Write $\alpha,\beta$ for the marginal probabilities of taking the reverse sides of A and B. Correlation between these decisions is allowed. Solving $o+\alpha x+\beta y=T$ gives

$$
r=3j+1,\quad s=4j,\quad P=t^2-1,\quad u=tr-s,\quad v=ts-r,
\qquad (\alpha,\beta)=(u/P,v/P).
$$

For a direct check, $x=t(2,-7,-7)+(1,-2,-5)$ and $y=(2,-7,-7)+t(1,-2,-5)$. The required displacement equals $r(2,-7,-7)+s(1,-2,-5)$. The first two coordinates of $x,y$ have determinant $3P$, so these marginals are unique. Using copies $(0,P-v,P-u,u+v-P)$ of the four workloads realizes the target. All counts are nonnegative. For example $P-v=5j^2+3j$, $P-u=10j^2-j-1$, and $u+v-P=10j^2-2j$.

Now $u=j(15j+1)$. It is coprime to $t-1=5j-1$ since $(15j+1)-3(5j-1)=4$ and $5j-1$ is odd. The same argument with $(15j+1)-3(5j+1)=-2$ proves coprimality to $t+1$. The factor $j$ is coprime to both. Thus $\alpha$ has denominator exactly $P$. Every equal-draw implementation requires $P\mid D$, and repeating the construction suffices for all such $D$.

## Matching upper bound in this regime

Suppose there are at most $B$ deliveries across the complete streams, three effective cap coordinates and a strictly positive supporting price fixing an integral optimal target. All supported workloads lie in a plane with integer coordinates between zero and $B$. Any point in their convex hull is a mixture of at most three affinely independent workloads. This follows by eliminating an affine dependence from any larger mixture, moving along the dependence until one probability vanishes.

For three workloads, project onto any two axes with a nonzero difference determinant. Cramer's rule gives a common probability denominator bounded by its absolute value, at most $2B^2$. For a segment a nonconstant axis suffices and gives the bound $B$. A single workload requires one draw. With a constant number of roots, $B=O(|V|+|E|)$ because each BFS visits each vertex and edge at most once. The family reaches the resulting quadratic order. This upper bound assumes three effective coordinates and an integral target. Higher-dimensional faces and additional inequalities require separate analysis.

## Finite checks

The [report](report.json) includes two fully generated instances. At $j=4$ the graph has 741 vertices. The coordinate minima are $(504,792,972)$, the target is $(546,858,1053)$ and the minimum number of equal draws is 399. At $j=6$ the minimum is 899. Both were checked by endpoint enumeration, the two extraction algorithms, the original exact game solver and a direct search over marginal counts through the first attainable draw count. The direct search fixes the first marginal count and uses cap one to determine the only possible second count. The formula checks on 333 parameter values are separate from those two graph runs.

The construction proves an exact arithmetic limitation. It gives no lower bound on the cost of a near-optimal randomized strategy or on elapsed time.
