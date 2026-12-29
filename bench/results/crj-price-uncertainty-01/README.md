# What if a hit in the posting cache still costs work?

Two forward searches can reuse the same list entry. One lookup can therefore advance two cursors. Minimizing lookups and minimizing cursor steps can require different plans.

**On WDBench query 133, every randomized offline plan costs at least 25.26% more than one of the two separate optima in expectation** under meeting certificates. This conclusion follows from three exact optimization results on the same demand and traces. It makes no prediction about elapsed time.

[Sharp bounds and tree construction](THEORY.md) · [Every price and batch](prices.tsv) · [Marginal formulation](MARGINALS.md) · [Scope and prior work](PRECEDENTS.md)

## From recorded cuts to a new inference

Let $E$ count neighbors and list ends delivered across all cursors and $U$ count the distinct oriented cells behind these events. For the fixed, retained-prefix model write $e=\min E$, $u=\min U$, and $J(p)=\min(E+pU)$. The minima can choose different plans. A candidate distribution has a single price-independent draw. Its largest expected ratio over nonnegative scalar prices is

$$
R=\max\{\mathbb{E}E/e,\ \mathbb{E}U/u\}.
$$

Both axes are available, and the sum of weighted minima is a lower bound on any weighted cost. For every $p\ge0$,

$$
R\geq J(p)/(e+pu).
$$

For query 133 with meetings the [individual optima](../crj-posting-oracle/wdbench.jsonl) are 2,155 deliveries and 173 cells. The [mixed optimum](../crj-posting-oracle/mixed/wdbench.jsonl) at $p=16$ is 6,167. Their combination gives $6{,}167/4{,}923>1.2526$. The denominator is an optimistic baseline unavailable as one plan.

The Python replay matches query, proof family, demand hash, trace hash, source and target counts, positives, pairs, rows and event optimum across the two archived files. It rejects an unresolved or inexact bound. These records are projections of earlier cuts. They support arithmetic checks without reconstructing private traces. The earlier report describes [their provenance and limits](https://github.com/odysa/triplelight/blob/76f65594c748b46f2fdf55487949f77fc8361a87/docs/crj-posting-oracle.md).

| Query | Rule | $e$ | $u$ | Best randomized scalar ratio, enclosed | One-plan upper bound |
|---|---|---:|---:|---:|---:|
| 234 | Both | 179 | 179 | 1 exactly | 1 |
| 133 | One-sided | 2,234 | 173 | [1.2329, 1.3144] | 1.5215 |
| 133 | Meeting | 2,155 | 173 | [1.2526, 1.3415] | 1.5773 |
| 143 | Meeting | 397,758 | 36,790 | [1.1656, 1.2357] | 1.4109 |

The displayed intervals round outward. The [exact fractions](prices.tsv) cover all ten selected batches under both proof families. In 18 out of 20 rows the sampled scalar optimum proves a strict conflict. Query 234 accounts for the two exceptions. Where $e=u$, an event minimizer attains both minima because $u\le U\le E$. No frequency estimate for the full corpus follows.

## Upper bounds with a finite set of observed prices

For a distribution over a finite set of plans, the optimal ratio $R^*$ equals $\sup_{p\ge0}J(p)/(e+pu)$, including the limiting axis. To see this, mix the two normalized costs with weights $\lambda$ and $1-\lambda$. By finite minimax, minimizing the larger expected coordinate equals maximizing the least weighted sum. Each weight with $\lambda>0$ is obtained from $p=e(1-\lambda)/(u\lambda)$. The remaining weight corresponds to the limiting axis. Equivalently, the first square centered at the origin meeting the convex hull of the normalized costs has a supporting line with nonnegative normal.

The archived cuts give $J$ at 0, 1, 4 and 16 as well as $u$. [The interval calculation](brackets.py) uses only these numbers and $r$, the larger endpoint count. For any minimizer $(U_i,E_i)$ at sampled price $p_i$ we know

$$
E_i=J_i-p_i U_i,\qquad u\le U_i\le E_i\le rU_i,\qquad
J_i+(p_j-p_i)U_i\ge J_j.
$$

These inequalities give integer lower and upper bounds $L_i,H_i$ on $U_i$ by rounding lower limits up and upper limits down. Thus $J(p)$ is at most $J_i+(p-p_i)L_i$ to the left of $p_i$ and at most $J_i+(p-p_i)H_i$ to the right. A cell minimizer gives another upper line $(r+p)u$. Take the minimum of these bounds at each price. Between breakpoints its ratio to $e+pu$ is a quotient of two affine functions with positive denominator and is monotone or constant. It suffices to check price samples, nonnegative line intersections and the limit one. This gives the reported randomized upper bound. The pure bound uses the best among $ru/e$ and the per-price guarantees $\max\{H_i/u,(J_i-p_iL_i)/e\}$.

A full cut oracle can instead compute the best randomized scalar ratio [exactly](THEORY.md). The intervals here avoid assuming access to unrecorded prices. Upper bounds in the table apply to the two axes and their nonnegative combinations. A general nonlinear price can cost more on the same instance.

## Reproduction

With Python 3.12 and Bash, run from this directory in a complete source tree.

~~~sh
set -euo pipefail
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror verify.py | cmp - report.json
(cd marginal && shasum -a 256 -c SHA256SUMS && python3.12 -IBS -Werror toy.py | cmp - toy.json && python3.12 -IBS -Werror verify.py | cmp - report.json)
python3.12 -IBS -Werror test_prices.py
python3.12 -IBS -Werror observed.py | cmp - prices.tsv
~~~

A standalone copy of this directory can instead pass the directory containing the original two files to the last command as its only argument. The verifier and test program need no external input. No timed execution occurs. The [marginal tests](marginal/README.md) exercise the cut and threshold rules on finite examples. The [price tests](test_prices.py) compare the bounds with direct two-point interpolation on 511 small cost frontiers under four choices of available prices.
