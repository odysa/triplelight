# A shorter arithmetic proof for the 20 records

Let $a$ be the minimum-source-set anchor on positive caps. Ignore zero increments and write $d_i$ for each individual remaining change. In this corpus only, the nonzero columns are independent. The counts by rank zero, one and two are 2, 16 and 2. Every price-minimizing plan has paid vector $a+\sum_i t_i d_i$ with $t_i\in\{0,1\}$, by the chain theorem. Every optimal law therefore has component means $p_i=\mathbb E[t_i]$ determined uniquely by

$$
 \sum_i d_i p_i=\mu b-a.
$$

For rank one divide a nonzero coordinate. For rank two invert the first two rows and check the remaining row. Every table of $M$ equal slots requires $M p_i$ to be integral. Thus $D_{\min}=\operatorname{lcm}_i\operatorname{den}(p_i)$ divides every feasible $M$, using one at rank zero. This direct argument needs no lattice normal form and does not assume any unrecorded subset is feasible. In all 20 cases, the independently exhibited all-cap law uses $D_{\min}$ slots. Consequently **exactly the multiples of $D_{\min}$** are feasible for each of these cases. In ten records $D_{\min}$ exceeds the denominator of the target coordinates.

| 143 model | First component mean | Second component mean | Target denominator | Minimum slots |
|---|---:|---:|---:|---:|
| Meeting | 34414053575/60679682819 | 44162871/509913301 | 8668526117 | 60679682819 |
| Paired | 45838714/48386723 | 28715864/48386723 | 48386723 | 48386723 |

Every rank-one case has mean strictly between zero and one and therefore needs at least two plans. In both rank-two cases the means $p,q$ are interior, unequal and do not sum to one. Two binary signatures producing two interior means must be complementary in both coordinates. They would give equal or complementary means, which is impossible. Three plans suffice by the archived law. The observed signatures are $00,10,11$ with probabilities $1-p,p-q,q$. This is a conditional alternative to the integer-direction exclusion in the older price-game note, which does not depend on the free-class capture. Neither proof establishes uniqueness of a full lottery.

Reproduce the rational calculation from the parent directory.

~~~sh
python3.12 -IBS -Werror audit/audit.py . .. | cmp - audit/report.json
~~~

The [script](audit.py) reads the paid-coordinate histograms, recorded
all-cap lotteries, enumerated prefixes where available, the game ledger
and the earlier bound for short tables. It verifies the arithmetic
conditional on the graph evidence. It cannot reconstruct missing
dependencies among changes or rule out other optimal full laws.
