# How many fair bits does an optimal plan need?

The [fixed-law sampler](../sample/DERIVATION.md) minimizes the expected bit count for a given lottery. Here the sampler can choose **any lottery attaining the optimal price ratio**. We track the cost of sampling and the cost of representing the same law.

| Quantity | Meaning |
| --- | --- |
| $D$ | Fewest equiprobable slots implementing an optimal lottery, allowing repeated plans |
| $L_*$ | Least mean number of fresh fair bits for one optimal draw |
| $L_D$ | Least such mean among optimal lotteries implementable in $D$ slots |
| $D_{\mathrm{bits}}$ | Fewest slots implementing a lottery attaining $L_*$, or infinity if none is rational |

A sampler outputs a plan. It need never generate a slot index. Only the law must admit the stated slot count. Bits are independent and unbiased, with no saved state from earlier draws. Trees terminate almost surely and may use unbounded depth. We count bits, excluding algorithm size, computation, delay, and all costs of executing the plan.

* [One extra demand](FOUR.md) changes $L_*$ while preserving the paid lattice, the optimal ratio, minimum support and $D$. A degree-three tree family has $L_*=2$ but $D_{\mathrm{bits}}$ superpolynomial in graph size.
* [A chain of choices](SLOTS.md) has $L_*=2$ and $L_D\ge\lceil\log_2 D\rceil$. This gap requires freedom in the component marginals under the hypotheses below.

## Model and scope

Fix the graph, distinct demands, direction, BFS orders and proof rule. A plan buys prefixes of the forward and reverse searches. A returned posting or an end marker, including the end of an empty list, counts as one event. An address specifies the direction, vertex and position in its list. For $r$ bounding the number of roots per role and $m_c$ purchases at address $c$, define

$$
 C_k=\sum_c\min(k,m_c),\quad b_k=\min_{\text{feasible plans}} C_k>0,\quad
 \mu=\min_{\nu}\max_{1\le k\le r}\frac{\mathbb E_\nu C_k}{b_k}.
$$

The price is fixed independently of the draw. Each feasible law is a probability distribution on the finite set of plans. Throughout, optimal means attaining $\mu$ exactly. The examples have unreachable pairs with disjoint forward and reverse search regions. Each pair requires exhaustion of at least one of its own roots under either the paired or the meeting rule. They apply to logical prefix certificates. They make no claim about workload frequencies, elapsed time or the optimality of archived sampler inputs over all lotteries.

## A two-bit test

Take a nonzero, nonnegative supporting price with minimum weighted cost $\mu\sum_k w_k b_k$. Every optimal law uses only price minima and gives $\mathbb E C_k=\mu b_k$ on every paid cap ($w_k>0$), by equality in the weighted bound.

Use the [residual representation](../proof/README.md) of this face. A plan signature $z$ records source-side membership of each free component containing purchases. Its ones must be successor-closed, preserving implications through auxiliary components. Forward owners buy on the sink side, reverse owners on the source side. Include every purchase component, even a zero paid step. Each legal signature specifies a plan. Require a complete representation of supported plans, or a deterministic reduction to represented plans that preserves feasibility and never increases any cap. Such a reduction preserves the minima above by relabeling leaves, and the resulting signatures can be implemented as actual plans.

Assume **every optimal law fixes all component marginals** $p_j=\mathbb E z_j$. For instance, the paid costs are affine on this face, so full column rank of the paid changes suffices. The fixed marginals are rational by the finite rational linear program. Assume at least one is non-dyadic.

**Criterion.** $L_*=2$ exactly when binary expansions of the $p_j$ can be chosen so that their columns $z^{(i)}$ satisfy both conditions

1. Every column is a legal signature.
2. Every unpaid cap satisfies $\sum_{i\ge1}2^{-i} C_k(z^{(i)})\le\mu b_k$.

If all caps are affine on this face, the second condition follows from the fixed marginals. With only a subset of marginals fixed, their digits alone give necessary conditions for a completion. A lattice basis or multiset of nonzero steps alone cannot establish legality.

**Proof.** At depth $t$ let $u_t$ be the number of unfinished prefixes of a sampling tree. If any $u_t=0$, every output event has dyadic probability, impossible here. Thus the expected depth $\sum_{t\ge0}u_t2^{-t}$ is at least two. Equality forces one unfinished prefix at every depth. Its two children give one terminal label at the next depth and one continuing prefix. The terminal labels have successive masses $2^{-i}$ and so give exactly the expansions in the test. Conversely, stop on the first one and return the corresponding column. The column sums give the fixed marginals, hence the required paid means, and the second condition covers the remaining caps.

All non-dyadic coordinates have unique digits. Interior dyadics allow both expansions, ending in zeros or ones. For zero and one take constant digits. For a common denominator $2^h d$ with odd $d>1$, after $h$ digits the columns repeat with a period dividing the least $T>0$ with $d\mid 2^T-1$, by binary long division. Checking the prefix and one period with a geometric tail sum is finite. A successful law has denominator dividing $2^h(2^T-1)$. This test can be expensive. If every coordinate is non-dyadic the aggregated signature law attaining two is unique whenever it exists.

## How much can restricting to the fewest slots cost?

For a finite law $\nu$ on labels $s$, Knuth–Yao gives

$$
 L(\nu)=\sum_{t\ge0} 2^{-t}\left(2^t-\sum_s \lfloor 2^t\nu_s\rfloor\right).
$$

Each floor bounds the number of resolved prefixes for its label, counting descendants of earlier leaves. The bounds are attained simultaneously by assigning at depth $t+1$ the increase over twice each previous floor. The total increase fits among the available children. A point mass can terminate at depth zero. The remaining mass tends to zero. This also proves attainment of $L_*$ in the abstract tree model. The series is a supremum of lower semicontinuous partial sums on the compact optimal polytope. We make no computability assumption for this existence argument. The successful digit tests and explicit examples here all yield rational laws.

Writing $H$ for Shannon entropy in bits, $H(\nu)\le L(\nu)<H(\nu)+2$. Leaf entropy equals expected depth and merging leaves can only lower it. For an atom of mass $x>0$, put $a=-\log_2 x$, $m=\lceil a\rceil$. Its contribution to the series of scaled fractional parts is below $mx+2^{1-m}\le (a+2)x$, since $v+2^{1-v}\le2$ for $0\le v=m-a\le1$ by convexity.

**Bound with fixed marginals.** Under the complete representation and uniqueness assumptions above, even with dyadic coordinates,

$$
 D=\operatorname{lcm}_j\operatorname{den}(p_j),\qquad L_D<L_*+3.
$$

Take the empty lcm as one. The divisibility lower bound is immediate from counting ones. To attain it, use the common thresholds $z_j(t)=\mathbf1[Dp_j\ge t]$ for $1\le t\le D$. These are closed by the implications. For each cell, owners' purchase times are nested since they have one role. Its cap-$k$ sum is the sum of the $k$ largest owner counts, padding by zeros. Every fractional schedule of the same total weight and owner counts pays at least this much, by counting just these owners. Thus thresholding preserves optimality.

Now take a bit-optimal law $\nu$. Keep $\lfloor D\nu_s\rfloor$ slots of each plan $s$. The residual weights sum to an integer $R$ in slot units, and all residual component counts are integral. Apply the same threshold construction just to the residual, with $R$ slots. Counts respect the implications because the residual is a nonnegative combination of legal plans. This completion cannot increase any cap.

Splitting every original atom into retained and residual mass increases entropy by at most one bit, by conditioning on its original label. Every positive residual piece has mass below $1/D$. Replacing these pieces by $R$ masses of $1/D$ of the same total mass can only lower their entropy contribution. Merging repeated plans can only lower it again. The completed law has entropy at most $H(\nu)+1$. Applying the two entropy bounds gives the claim. More generally the argument works whenever a bit-optimal law has integral component counts at $D$.

## Antecedents and replay

Knuth and Yao's *The Complexity of Nonuniform Random Number Generation* (1976) supplies the generating-tree method and entropy bounds. See [Saad et al., §2](https://proceedings.mlr.press/v108/saad20a/saad20a.pdf) and compare [Han and Hoshi's interval algorithm](https://doi.org/10.1109/18.556116). Minimizing entropy over couplings of fixed Bernoulli marginals is a related objective. The floor sum above measures exact single-draw bit cost and can differ from entropy even for a two-point law.

Support, equal-weight multisets and common denominators are established strategy measures. See [Lipton and Young, Definition 1](https://arxiv.org/pdf/cs/0205035#page=3) and [Orzech and Rinard, Definitions 1–3](https://arxiv.org/pdf/2312.17364v3#page=2). Orzech and Rinard study minimal denominators for equilibrium strategies, which specialize to optimal laws on a player's side of a zero-sum game. [Afiouni et al., Proposition 4](https://arxiv.org/pdf/2412.14337#page=3) discuss how slot restrictions can behave nonmonotonically.

Common thresholds use order-polytope and submodular extension ideas, as in [Stanley](https://math.mit.edu/~rstan/pubs/pubfiles/66.pdf) and [Hazan and Kale](https://proceedings.neurips.cc/paper_files/paper/2009/file/f770b62bc8f42a0b66751fe636fc6eb0-Paper.pdf#page=3). See also [the price-face antecedents](../proof/CHECKS.md). The question here is how these constraints interact on the same family of posting plans.

The [standalone checks](verify.py) use integer and rational arithmetic. Besides the graph and level checks, they exercise both expansions of $1/2$ under an implication with $1/3$. They also test residual rounding on the order $z_0\le z_1$ with $z_2$ free. They enumerate all 12-slot multisets, check the nontrivial reductions to the marginal denominator, and verify every cap for a cell in each role with three owners. Entropy comparisons use integer powers. These last checks operate on abstract component assignments.

Run from this directory with either interpreter. Checksums cover the local files only.

~~~sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror verify.py | cmp - report.json
python3.14 -IBS -Werror verify.py | cmp - report.json
~~~
