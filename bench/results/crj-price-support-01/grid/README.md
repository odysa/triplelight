# How many reachability plans must a lottery retain?

A planner knows the graph and requests. It must commit to a distribution over correct search prefixes before learning how much reuse will cost. A price is fixed before the random draw. Limiting **distinct plans** and limiting **equiprobable slots** have different effects.

Let $V$ be the best worst-case expected cost ratio. Write $V_s$ for the optimum with at most $s$ distinct plans and arbitrary probabilities. Write $V_{s,M}$ for the optimum with at most $s$ distinct plans assigned to exactly $M$ equally likely slots. Repetitions are allowed.

**Theorem.** For all positive integers $s,M$, over finite nonfree instances of unrestricted width,

$$
\sup \frac{V_s}{V}=1+\frac1s,
\qquad
\sup \frac{V_{s,M}}{V}=1+\frac{\lceil M/s\rceil}{M}.
$$

On **every finite nonfree instance** the two ratios are strictly below their respective suprema. Both suprema hold even on orientations of connected trees with maximum undirected degree three, one predicate and disjoint source and target sets. One family has only false requests. A second has only true requests, each with a unique path. Every edge is visible to some rooted search. Both additive losses $V_s-V$ and $V_{s,M}-V$ are unbounded for fixed budgets.

For example, the best lottery using at most two plans costs less than $3V/2$ on every finite nonfree instance. With three equal slots the sharp factor rises to $5/3$. Four slots restore $3/2$. [A 23-vertex example](#a-finite-counterexample) shows that more slots can hurt even on a fixed graph.

## Model

Fix one adjacency order per directed list. For each source take its forward breadth-first search (BFS) trace and for each target its reverse trace. A delivery returns one neighbor or the end of a list, including an empty list. A posting address consists of the search direction, expanded vertex and previous neighbor, with a distinct start marker. Each root visits an address at most once. A plan retains one prefix length per root.

A request must be decided by its own two prefixes. Direct arrival or exhaustion suffices. The same results hold if compatible interior meetings also suffice, for either positive-length or reflexive closure. Decidability is monotone in both lengths. Discoveries from other requests cannot substitute for the required certificate. Sharing affects the price of deliveries.

Write $r$ for the larger root count by direction and $m_c(P)$ for the number of roots reading address $c$ in plan $P$. For feasible plans define

$$
 C_k(P)=\sum_c\min(k,m_c(P)),\qquad b_k=\min_P C_k(P),
 \qquad V=\min_p\max_{1\le k\le r}\frac{\mathbb E_p C_k}{b_k}.
$$

Exclude instances decidable with all prefixes empty, so every $b_k>0$. The restricted games keep the same denominators. The caps represent all common nonzero nondecreasing concave prices $f$ with $f(0)=0$. If $d_j=f(j)-f(j-1)$ and $d_{r+1}=0$, then $f(m)=\sum_k(d_k-d_{k+1})\min(k,m)$. The coefficients are nonnegative and the minimum of a sum is at least the sum of minima. Thus a bound for every cap holds against the optimum for each such price. Caps themselves are allowed prices.

## Upper bound and finite strictness

Take an optimal lottery. Let $x_e$ be the probability of retaining occurrence $e$. These probabilities decrease weakly along each trace. For every undecided pair of lengths $(a,b)$, feasibility requires the next forward or reverse occurrence, so $x_{a+1}^F+x_{b+1}^R\ge1$. An undecided pair cannot include an exhausted trace.

Choose positive masses $w_i$ summing to one. Use $s$ equal masses for the support bound. For the slot bound divide $M$ slots among $\min(s,M)$ groups whose sizes differ by at most one and divide the sizes by $M$. Let $\lambda=\max_i w_i$, $\alpha=1+\lambda$ and $P_i=\sum_{j\le i}w_j$, with $P_0=0$. Give mass $w_i$ to threshold $t_i=P_i/\alpha$. At threshold $t$ retain

$$
 \text{forward }e\iff x_e>t,\qquad
 \text{reverse }e\iff x_e\ge1-t.
$$

These are prefixes. Omitting both next occurrences would give a sum below one. Thus every threshold plan is feasible. Using two strict inequalities fails when the two probabilities and the threshold all equal $1/2$.

For any positive forward marginal $x$, the retained mass is **strictly** less than $\alpha x$ by the last included threshold. For a reverse marginal $x$ whose first included threshold is $t_i$, the retained mass is

$$
 1-P_{i-1}=1-\alpha t_i+w_i\le\alpha x.
$$

Empty selections cost zero. Within one address all occurrences have the same direction. Their selection sets are nested in marginal order, so the new expected cap-$k$ cost is the sum of the $k$ largest new marginals, padded with zeros. In the original lottery the sum of any $k$ marginals is at most the expected cap cost, by counting just those occurrences in each draw.

If any forward marginal is positive, its address gives strict inequality at every cap, since the largest marginal there is positive. Otherwise a request undecided at $(0,0)$ forces a reverse marginal of one. At that address the new largest marginal is $1<\alpha$ and again every cap is strict. A maximum of finitely many strict bounds is strict. This proves both upper bounds.

## Why legal trees approach the bounds

[The lower-bound construction](TREES.md) realizes a sequence of tests of cumulative probabilities. Each test has a dedicated range of cell multiplicities. At two cap prices that group dominates the separate optimum, exposing opposite tails of the lottery. The support restriction forces a missing split. The slot restriction instead forces integer counts into disjoint intervals. Both obstructions survive rounding to unweighted trees, including in the presence of interior meetings.

These are worst cases over widths. At fixed width $r$, at most $r$ plans with arbitrary probabilities attain $V$. Indeed maximizing $\sum_P y_P$ subject to $y\ge0$ and $\sum_P y_P C_k(P)\le b_k$ has value $1/V$ by scaling. A basic optimum has at most $r$ positive entries. This support bound gives no prescribed denominator.

## A finite counterexample

Use distinct sources $s_1,s_2$, targets $t_1,t_2$ and vertices $u,v$. Add $s_1\to u$ and $s_2\to u$, followed by a seven-edge path from $u$. From $v$ add an eleven-edge path to $t_1$ and one edge to $t_2$. Join the components by $s_2\to t_2$. All path interiors are fresh. Demand every cross pair except $(s_2,t_2)$, the only reachable pair.

Every feasible plan can be pruned to one of three exhaustion covers. A tree traversal of $e$ edges delivers $2e+1$ events including ends. The two forward searches share 15 addresses and the reverse searches share one. Directions are separate.

| Exhausted roots | Distinct addresses $C_1$ | Deliveries $C_2$ |
|---|---:|---:|
| Both sources | 21 | 36 |
| Both targets | 27 | 28 |
| $s_1,t_1$ | 40 | 40 |

The mixed cover is dominated. With mass $p$ on both sources and $1-p$ on both targets the ratio is $1+(2/7)\max(p,1-p)$. Hence $V=8/7$ at $p=1/2$. Both expected budgets $Vb_1=24$ and $Vb_2=32$ are integers. Nevertheless $V_{2,3}=25/21$ and $V_{2,2}=V_{2,4}=8/7$. Rounding the cap budgets alone misses the obstruction. Choosing the better of the two plans after learning the price would give ratio one.

**Slots and bits.** A fixed budget of $b$ independent fair bits gives $M=2^b$ slots. A procedure consuming at most $b$ fair bits can pad unused positions. Three equally likely slots cannot be sampled exactly with any fixed finite number of fair bits. Variable-length sampling, for example rejection, is a different constraint. A law fits exactly $M$ slots if and only if it has rational probabilities whose reduced common denominator divides $M$. If any slot count up to $M$ is allowed, the sharp factor is $1+1/\min(s,M)$ by the support lower bound and an equal grid of that size.

## Scope and precedents

This is an offline bound on certificate cost. It says nothing quantitative about elapsed time, memory, the cost of finding a best lottery, or an online scheduler. It requires one common price, fixed posting order and separate directional addresses. Seeing the sampled plan before pricing changes the objective.

* [Goel and Estrin, 2003, problems R1 and R2](https://web.stanford.edu/~ashishg/papers/aggregate.pdf#page=3) distinguish the two orders of expectation and maximization. [Goel and Post, 2009, LP (3) and Theorem 2.2](https://arxiv.org/pdf/0908.3740#page=4) use a sparse distribution over routing trees under uncertain concave costs.
* [Stanley, 1986, Corollary 1.3](https://math.mit.edu/~rstan/pubs/pubfiles/66.pdf) and [Hazan and Kale, 2009, Definitions 1–2](https://proceedings.neurips.cc/paper_files/paper/2009/file/f770b62bc8f42a0b66751fe636fc6eb0-Paper.pdf#page=3) give the order-polytope and common-threshold tools. [Berger and Xu, 2019, Theorem 5.4 and Corollary 5.7](https://www.math.ualberta.ca/~aberger/papers/best_finite_jtp.pdf#page=21) give optimal Kolmogorov approximation of a continuous law with prescribed weights or support. The scalar maximum-mass bound has this classical interpretation.
* [Lipton and Young, 1994, Definition 1 and Theorem 2](https://arxiv.org/pdf/cs/0205035#page=3) use uniform multisets. [Afiouni et al., 2025, Proposition 4](https://arxiv.org/pdf/2412.14337#page=3) already show nonmonotonicity for general games. [Orzech and Rinard, 2024 revision, Definitions 1–3](https://arxiv.org/pdf/2312.17364v3#page=2) study minimum common denominators.

For the scalar connection, the CDF $H$ of the thresholds satisfies $\alpha x-\lambda\le H(x^-)\le\alpha x$. The upper inequality bounds forward selection and the lower one bounds reverse selection. Clipping $\alpha x-\lambda/2$ to $[0,1]$ gives the CDF of a continuous uniform law on a shorter interval. The same bounds hold at right limits by continuity of the bounds. They put $H$ within Kolmogorov distance $\lambda/2$ of that law. A jump of mass $\lambda$ precludes a smaller error against any continuous law.

The tree construction enforces the scalar obstructions through aggregate cap costs against **all** competing prefix lotteries. This note makes no claim of literature priority.

## Reproduction

Run in this directory with Python 3.10 or newer and assertions enabled. The checks use only the standard library.

~~~sh
python3 -IBS -Werror verify.py | cmp - report.json
shasum -a 256 -c SHA256SUMS
~~~

[The checks](verify.py) and [exact report](report.json) use no external solver, network or database engine.

* For $1\le s\le7$ and $1\le M\le8$ the scalar tests enumerate 15,378 legal allocations on the specified cuts. The separated-scale calculations use 189 ideal games, including the arbitrary-mass cases.
* At one switch with $z_1=1/2$, $g=1$, $W=8192$, the checker builds both width-ten trees and scans every posting address in ascending and descending adjacency order. The measured excess of the split completions gives certified lower bounds on $V_1/V$ above $1.44$ on the all-negative instance and $1.16$ on the all-positive instance by [step 4](TREES.md#4-projection-completion-and-limits). Exact optima for those two trees remain undetermined here.
* A separate two-group example checks topology and projection only. A negative control removes the delay before the central edge at one switch and $W=16$. One search crosses after scanning only one of its 17 required subtree vertices. The counterexample above also has its own direct address scan.

Only small graphs are materialized. The asymptotic families are specified analytically.
