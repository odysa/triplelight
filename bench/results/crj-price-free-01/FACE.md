# From an optimal price to a table of plans

## Finite model

Fix the predicate, deterministic breadth-first search orders, demands and proof rule. A plan retains a prefix of each forward and reverse search. Each pair needs its own endpoint certificate by arrival or exhaustion. The meeting rule also permits an interior meeting. Coincident seeds alone cannot certify a positive-length cycle. A negative pair needs exhaustion of an endpoint.

A delivered neighbor or list end, including an empty end, consumes one event. Its cell records direction, vertex and position. For multiplicities $m_c$, define
$$
 C_k=\sum_c\min(k,m_c),\qquad b_k=\min_{\text{plans}}C_k>0,\qquad
 \mu=\min_{\text{lotteries}}\max_k\mathbb E[C_k]/b_k .
$$
Discard free batches. The price is fixed before the draw. Use integer caps from 1 through the largest complete ownership $d$. Higher caps duplicate deliveries $E=C_d$. The first cap $U=C_1$ counts distinct cells. Every cap costs at most the complete work $B\le r(N+M)$ for $r$ roots in total, $N$ vertices and $M$ arcs. A common nondecreasing concave price starting at zero is a nonnegative sum of caps, by differencing successive slopes. Bounds at all caps imply the same ratio for any such sum since a sum of minima lower-bounds the minimum of the sum.

We ask for a table of $j=D$ equiprobable slots, or some $1\le j\le D$, attaining $\mu$ exactly. Repeated plans are allowed. A supporting price $w\ge0$, nonzero, satisfies $\min_z w^TC(z)=\mu w^Tb$ using exact floors $b$. Equality in this weighted bound forces every sampled plan to minimize that price and every paid cap ($w_k>0$) to have mean $\mu b_k$. Every unpaid cap still needs mean at most $\mu b_k$.

## The minimizing face

Use a supplied rational supporting price and a verified rational maximum flow. Include their encodings in the input size. In the positive residual graph force vertices reachable from the source onto its side and those reaching the sink onto the other side. Contract free strongly connected components. Keep the $f$ components containing purchases and preserve **all implications through auxiliaries**. A source indicator satisfies $x_i\le x_l$ whenever $i$ reaches $l$. Each closed assignment lifts by taking successors in the full graph. These are precisely minimum cuts since the outgoing residual capacity must vanish.

A reverse purchase has indicator $x_i$ and a forward purchase $1-x_i$. Use complete profiles or a verified final network with every frontier purchasable by any minimum cut resolved. Positions between required prefix lengths may be grouped with the next required purchase, retaining every owner occurrence. Truncation preserves the proof and never increases any cap, so every minimum-price plan retains its paid costs under truncation. Arbitrary unpaid equalities need not survive.

Each cap is submodular on closed sets. Capping a nonnegative owner count has diminishing returns. Complementing all indicators for forward cells exchanges intersection and union. The weighted sum is constant, so each paid cap has zero submodularity defect. Thus on this face
$$
 C_k(X)=c_k+\sum_{i\in X}\delta_{ik}\qquad(w_k>0).
$$
Indeed if $X$ permits adding $i$, compare $X$ with the closure of $\{i\}$ by modularity. The marginal equals that over the strict successors of $i$. One chain adding successors first gives all changes.

Let $t$ count components changing any paid coordinate and $u$ count unpaid coordinates after merging duplicates. A component outside the $t$ is neutral. On the paid index set $K$ the least positive $j$ with $j(\mu b_K-c)$ in the integer span of paid changes is the **period**. Summing changes proves necessity of membership. The admissible integer multipliers form a subgroup of the integers, so the period divides every feasible table size. The span omits count bounds and implications.

## Fixing selected components

Choose $a$ components containing the $t$ paid changes. A feasible assignment $S$ on them defines a state with extensions $\mathcal F_S$. All paid costs are constant there. Write
$$
 m_{Sk}=\min_{X\in\mathcal F_S}C_k(X).
$$
Call the state compatible when one closure attains all these minima. Compare the minimum of the sum of unpaid costs with the sum of their separate minima. Equality is necessary and sufficient, and a minimizing cut supplies the representative. In particular one varying unpaid cost per state suffices, even if a different cap varies in another state.

Fix the assigned bits by terminal implications and check consistency by reachability. Keep the residual order as hard arcs. For each forward cell place capacity $k$ from source to an auxiliary and unit arcs from there to its owner occurrences. Reverse these arcs and swap terminals for reverse cells. The best auxiliary placement charges exactly the capped count. Preserve repeated owners. For $q$ unit-weight caps hard capacity $1+qB$ suffices since a consistent state has a cut costing at most $qB$. Thus the tests use polynomial work per state.

## Why real neutral heights can suffice

Give each component a nondecreasing source count $0\le h_i\le j$ along implications, including terminal counts $j,0$. Use purchase counts $h_i$ for reverse owners and $j-h_i$ for forward owners. Let $G_k(h)$ sum the $k$ largest counts per cell, padding by zeros. For cell counts $q_e$ this sum per cell is $\min_{s\ge0}(ks+\sum_e(q_e-s)_+)$ by taking a padded $k$th largest count. Linear upper bounds use auxiliary variables at least zero and at least $q_e-s$.

Require $G_k(h)\le j\mu b_k$ at every cap. Paid equalities $jc_k+\sum_i h_i\delta_{ik}=j\mu b_k$ may also be included. Only selected heights and $j$ must be integral. Necessity follows because purchases among any fixed $k$ owners on each draw number at most the capped total.

**If every state is compatible, these constraints suffice.** Threshold at $0<\theta\le j$ to obtain closed sets $X(\theta)=\{i:h_i\ge\theta\}$. Each cell has a single role. Its owner purchase intervals are nested, all starting at zero or ending at $j$ up to boundary points. The interval with at least $l$ active owners has length equal to the $l$th largest count. Summing over $l=1,\ldots,k$ gives
$$
 G_k(h)=\int_0^j C_k(X(\theta))\,d\theta.
$$
The selected heights partition $(0,j]$ into at most $a+1$ fixed-state intervals of integer length. Replace each interval by that many copies of the common minimizing representative. This preserves paid means and can only lower other costs. The result need not retain unselected heights or even remain nested.

When $u=1$, another proof adds one common uniform shift in $[0,1)$ to all heights and rounds down. This preserves implications, fixed integer heights and each expected height. Rankings within a cell are preserved up to ties, so the expected largest-count sum is unchanged. Some shift meets the single unpaid bound. With two caps the successful shifts can be [disjoint](SMALL.md).

## Fixed-dimensional algorithm

Enumerate at most $a!$ orders of the selected components, successors first. Each gives a chain $S_0,\ldots,S_a$ adding one at a time. Every nested sequence extends to one, breaking ties topologically. Solve for integer counts
$$
 n_i\ge0,\qquad j=\sum_i n_i,\qquad
 \sum_i n_i m_{S_i k}\le j\mu b_k\quad\text{for all }k,
$$
with the desired equality or range on $j$. Thresholding any feasible schedule supplies these counts. Common representatives realize the converse. With at most $2^a$ compatibility tests and $a+1$ integer variables per chain, Lenstra's theorem gives time $g(a)$ times a polynomial in input size and $\log(D+1)$.

For $\mu=1$, minimizing the sum of all caps finds a common floor minimizer and one slot suffices. Otherwise at least two distinct functions must be paid, as one alone certifies only one. Thus $d\le3$ permits $a=t$.

### Reducing the set of rows that need common representatives

The smallest context permitting addition of $i$ consists of its strict successors. The largest excludes $i$ and its strict predecessors. Submodularity bounds every marginal between these two. If both changes vanish, that bit cannot affect the cap. Extensions agreeing on the remaining bits connect through intersections and one-bit moves. Hence adding all potentially affecting bits for all but one unpaid row to the selected set is sufficient. The test also works after propagating pins.

For a fixed chain take the relaxation $\sum p_i=1$, $p_i\ge0$, $\sum_i p_i m_{S_i k}\le\mu b_k$ for every cap. Infeasibility excludes the chain. For each state compute $U_{Sk}\ge\max_{\mathcal F_S}C_k$, for instance by counting forward owners on the smallest extension and reverse owners on the largest. Alternatively add to the smallest extension's cost the positive parts of the largest permitted individual changes. If $\max_p\sum_i p_i U_{S_i k}\le\mu b_k$, any representatives are safe for this cap. Keep **every** lower-bound constraint in the count program. Only the other caps still require simultaneous minimization.

## Exact certificates and NP membership

For every maximal false entry $(i-1,j-1)$ of a pair's monotone certification table require forward purchase $i$ or reverse purchase $j$ by a hard forward-to-reverse arc. Every false entry lies below a maximal one. Prefix arcs run earlier to later for forward searches and later to earlier for reverse. The same cap gadgets give exact floors on this network.

Normalize $w^Tb=1$ and maximize flow jointly with nonnegative weights, scaling finite capacities by $w_k$. Hard capacity $B+1$ suffices as $\sum w_k\le1$. Max-flow min-cut and finite minimax give $\mu$ by polynomial rational linear programming. Full profiles, certification tables and networks have polynomial size in the explicit graph and demands. Binary integer heights for every position certify a table by the threshold identity, even for binary $D$. Membership needs no supplied price face. Conditions on every optimal dual in the reductions are promises satisfied by those instances.
