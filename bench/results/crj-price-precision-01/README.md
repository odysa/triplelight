# How many equal slots does an exact lottery need?

On a path with eight unreachable requests, inserting one vertex changes the shortest optimal uniform table from **77 to 351,505 slots**. Two distinct plans still suffice.

| [Path with two caps](PATH.md#two-caps), $t=77$ | Original | One subdivision |
|---|---:|---:|
| Vertices | 4,067 | 4,068 |
| Complete deliveries $B$ | 11,392 | 11,394 |
| Optimal ratio | $41/39$ | $4799/4565$ |
| Denominator $q$ of the optimal mean | 1 | 4,565 |
| Minimum equal slots $D$ | 77 | 351,505 |

In both cases a reverse choice adds 462 distinct addresses and saves 462 deliveries. Equalizing the two ratios requires reverse probability $32/77$ before the change and $146094/351505$ afterwards. These fractions are reduced. The mean costs after the change lose a factor of 77 from the second denominator because the step is a multiple of 77.

An equal-slot table draws uniformly from a list of feasible plans with repetitions. Define $D$ by minimizing its length over **all** optimal lotteries. For a prescribed rational optimal mean cost vector $y$, let $D(y)$ minimize the length over all lotteries with that mean. Let $q$ be the least common denominator of the raw coordinates of $y$. In particular $q\mid D(y)$. Support counts distinct plans with positive probability.

## Sharp exponents at fixed effective cap count

For each fixed $d\ge2$ the following powers of $B$ are sharp.

| Target | Universal upper bound | Attained order |
|---|---:|---:|
| Some optimum | $B^d/(2d!)$ | $\Theta_d(B^d)$ |
| Some optimum when an integral optimal mean exists | $B^{d-1}/(2d!)$ | $\Theta_d(B^{d-1})$ |
| A specified rational optimal mean | $qB^{d-1}/(2d!)$ | $\Theta_d(qB^{d-1})$ for each fixed $0\le\rho\le1$ with $q=\Theta_d(B^\rho)$ |

The [upper bounds](BOUNDS.md) allow reachable requests and zero price coefficients. Some optimal law always uses at most $d$ plans. For $d=1$ one cheapest plan suffices. The bounds govern table lengths. A cumulative representation can be much smaller.

* [Oriented paths](PATH.md) attain all three rows with a perfect matching of unreachable requests on the designated roots. One edge subdivision moves between the first two orders. Selected longer extensions give the intermediate exponents. The constants can depend on $d$ and the fixed exponent. An order holds under every sufficiently large **upper budget** on complete deliveries, without requiring a graph at each exact integer budget.
* [Changing the subdivision count](GUARDS.md) leaves the minimum support at $d$ for every sufficiently large admissible parameter, uniformly across all allowed subdivisions. Arithmetic cancellations can still change the order of $D$.
* [Degree-three trees](POWER.md) attain the two extreme orders with only $d(d-1)$ matched pairs. They also show why the denominator of a particular joint law can exceed $D$.
* [One fixed tree](FIXED.md) at each $d\ge3$ realizes every positive integer $q$ as a mean denominator, and irrational optimal means as well. Three is the first dimension allowing this. Even two integral means on the same tree can require different table lengths.

The third row gives selected witnesses for each exponent. It places no universal upper bound on $q$ in terms of $B$. They do not determine the optimal leading constants or joint asymptotics as $d$ grows.

## Rooted price game

Fix a directed graph, one predicate, ordered posting lists, distinct requests and a proof rule. Each distinct source has a forward breadth-first search. Each distinct target has a reverse search. A complete search delivers each inspected neighbor and one end marker per visited list. A posting address specifies role, list and position, including the end marker. Each search scans any reached list once. Different roots share work exactly when they use the same oriented address.

A plan retains a prefix of each root's fixed search. Every demand must be proved by its designated endpoints. The one-sided rule accepts a discovery of the opposite endpoint or exhaustion. The meeting rule also permits a common interior discovery. Coincident seeds alone do not prove a positive-length path. For a negative pair at least one endpoint must exhaust. A pair cannot borrow another root's proof even when searches pass through other same-role seeds. Omit free demands and unused roots and skip an all-free instance.

Let $B$ be the sum of **complete** stream lengths over both roles, including alternatives never used. Let $d$ be the largest number of complete streams containing any one oriented address. For a plan $z$ write $m_c(z)$ for the number of purchases at address $c$ and set
$$
 C_k(z)=\sum_c\min(k,m_c(z)),\qquad b_k=\min_{z\ \mathrm{feasible}} C_k(z)>0 .
$$
Cap one counts distinct addresses and cap $d$ counts deliveries. Higher caps coincide with $d$. Every consecutive pair through $d$ is distinct on the feasible plan buying all streams. Thus $d$ counts effective caps and can be much smaller than the number of roots per direction. The number of binding constraints can also differ from $d$.

Minimize $v=\max_{k\le d}\mathbb E C_k/b_k$. This covers every nonzero nondecreasing concave price with zero intercept fixed before the draw. Such a price is a nonnegative combination of caps by differencing successive increments, padding the next increment with zero. The minimum of a weighted sum is at least the sum of the weighted minima. The game uses **exact** cap minima.

## Prices and equality

For any nonzero $w\ge0$ we have
$$
v\ge\frac{\min_z w^T C(z)}{w^Tb}.
$$
Equality requires every draw of positive probability to minimize that price, and $y_k=vb_k$ whenever $w_k>0$. A zero price leaves only $y_k\le vb_k$. A supporting price giving equality exists by finite linear programming duality. The primal minimizes $v$ over probabilities summing to one with mean at most $vb$. The dual maximizes $\lambda$ with $w\ge0$, $w^Tb=1$ and $w^TC(z)\ge\lambda$ for every plan.

Our constructions have disjoint searched regions across roles and blocks. Removing superfluous purchases preserves negative proofs and weakly improves all caps. It strictly improves a price positive on deliveries. The minimum-price cost vectors in the examples have the form $o+Xx$ for **all** binary choices $x$, with independent columns of $X$. Given a mean $y=o+X\alpha$ on that face, independence of the columns pins the reverse probabilities $\alpha$. An equal-slot implementation of size $n$ requires integral $n\alpha_i$. Conversely choose reverse on the first $n\alpha_i$ slots in block $i$. Sorting these thresholds realizes the mean with at most one more plan than the number of switches. Hence the minimum over couplings is the least common denominator of the marginals. This sufficiency uses the availability of every corner. It need not hold on [arbitrary price faces](../crj-price-lattice-01/proof/DRAW.md).

When $w>0$ and there are $d-1$ independent switches with strictly interior marginals, every effective cap matters. The columns span $w^\perp$. Decrease each retained coordinate a little and increase the omitted one to balance the price. The new marginals remain feasible. Removing **all copies** of the omitted cap therefore strictly improves the optimum.

## Reproduction and scope

~~~sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh
~~~

[Offline checks and provenance](CHECKS.md) distinguish literal traversals, compressed arithmetic and unbounded proofs. The constructions extend the questions in the [price game](../crj-price-game-01/GAME.md) and the [three-cap integral example](../crj-price-lattice-01/small/QUADRATIC.md). They measure logical posting charges. They make no claim about engine time, online decisions, memory, random-bit consumption, positive-only workloads or unrestricted proof rules.
