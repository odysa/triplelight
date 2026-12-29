# Equal-weight lotteries over archived plans

The task is finite approximation of a fixed offline game. The tools here are standard integrality, convexity and finite enumeration. The certificate concerns logical prices in that game. In particular, the plan is sampled **after** the adversary fixes its price without seeing the draw.

## 1. Model and missing caps

For a feasible deterministic plan $j$, let $h_j(m)$ count oriented posting cells visited by $m$ distinct roots. The largest possible multiplicity is at most $r$. Define

$$
C_k(j)=\sum_m h_j(m)\min(m,k),\qquad b_k=\min_j C_k(j).
$$

The minimum in $b_k$ ranges over **all** feasible plans, even when our lottery uses a smaller pool. Zero instances are excluded. A lottery with $M$ equal slots and counts $n_j\ge0$ summing to $M$ has ratio

$$
T(n)=\max_{1\le k\le r}\frac{\sum_j n_j C_k(j)}{M b_k}.
$$

The [cap decomposition](../../crj-price-game-01/GAME.md) extends this guarantee to every common nonnegative, nondecreasing concave price with zero intercept. Each such price is a nonnegative combination of caps and the sum of separate minima lower-bounds the minimum of the sum.

The public ledger supplies direct cap minima and weighted price minima. The verifier checks the terminal receipt costs against the reported histograms and every other recorded plan. Graph feasibility and the lower-bound side of the cut receipts are inherited assumptions. Equal histograms give equal costs at all caps and can be merged.

**Integral interpolation.** The lower envelope $b$ is concave since its hypograph is an intersection of convex sets. Its integer values have nonincreasing integral slopes. Between two measured values $b_i,b_j$, write $b_j-b_i=a(j-i)+s$ with $0\le s<j-i$. For $0\le t\le j-i$,

$$
b_{i+t}\ \ge\ b_i+a t+\min(t,s).
$$

If a nonempty prefix were below this bound, its last slope would be at most $a$. All subsequent slopes would then be at most $a$, making the segment total too small. The balanced sequence of $s$ slopes $a+1$ followed by slopes $a$ attains this bound among integral concave sequences with those endpoints. This does not establish realizability by a rooted plan.

Between consecutive multiplicities in the recorded histograms, every numerator is affine. A bound verified at the two ends against a positive multiple of $b$ therefore holds throughout. The same argument applies to a convex numerator. The verifier also tests every directly measured cap, including 1 and $r$. Its dense mode checks every integer separately. A certified upper ratio is exact whenever a directly measured cap attains it.

**What is known.** In all 94 indirect critical-cap rows, two enclosing measured minima are equal. Monotonicity forces the same value in between. For 143 meeting we have $b_{4942}=b_{16096}$, and for paired $b_{4992}=b_{16096}$. In general the cap minima between observations need not be determined. Two admissible histogram curves $(3,4,5,5,5)$ and $(3,5,5,5,5)$ agree at the endpoints. If only the second plan is known, an unseen first plan would change $b_2$. At cap 3 the integral bound gives 5 where a rounded chord gives only 4.

## 2. Necessary slots and support

Let $K$ be the active caps in the published dual, $w$ their strictly positive integer weights, $C(j)$ the restricted cost vector and $b$ the corresponding vector of separate minima. A weighted price receipt gives $d=\min_j w\cdot C(j)$. Then every lottery has worst ratio at least $v=d/(w\cdot b)$. The supplied continuous lottery attains $v$ by the all-width check above.

Every optimal lottery must put all mass on plans with $w\cdot C(j)=d$, and its expected cost must equal $vb$ coordinate by coordinate. Each coordinate is bounded above by that target and every weight is positive. The weighted average cannot be smaller than $d$.

Consequently the least common denominator $q$ of the entries of $vb$ divides every exact slot count $M$. The least common denominator $N$ of the listed probabilities is sufficient. In each record all observed tight histograms occur in this support, and their active cost matrix is square and nonsingular. This makes the probabilities unique over the observed pool. Thus $N$ divides any exact observed-pool table size. In 10 games $q=N$ and the global minimum slot count follows immediately.

**Counterexample to identifying these denominators.** At width two take integer endpoint vectors $A=(5,9)$ and $B=(7,7)$. Equal weights price both at 14, $b=(5,7)$ and $v=7/6$. The unique mixture on these columns uses counts $(7,5)$ out of 12. Here $q=6$. Adding a tied $C=(6,8)$ keeps the same price minima but permits one $A$ and five $C$ in six slots. The counterexample concerns histogram arithmetic alone.

**Distinct plans.** An integral vector cannot equal $vb$ when $q>1$. For the two three-plan cases we also repeat the [primitive direction test](../../crj-price-game-01/MINIMUM.md). If $vb$ lies between two integral tight vectors, their primitive integer direction $h$ satisfies

$$
w\cdot h=0,\qquad
|h_i|\le \left\lfloor\frac{d-w\cdot b}{w_i}\right\rfloor.
$$

Both vectors lie in this box above $b$. With $p=qvb$, the difference between $p$ and $q$ times an endpoint is an integer multiple of $h$ by primitivity. Since $p_1$ is coprime to $q$ in both records, $h_1$ is invertible modulo $q$. Choose its sign positive. Each coordinate of $h$ is congruent to $h_1p_1^{-1}p_i$ modulo $q$. All widths are less than $q/2$, so only the centered residues can fit. None of the 28,773 meeting or 29,811 paired candidates fits the box and plane. This exclusion includes unseen plans.

Support counts distinct deterministic plans. Slots count equal-probability choices with repetition. An exact finite-bit implementation on at most $B$ independent fair bits gives dyadic probabilities by padding early termination to $B$ bits. Thus $q$ must divide $2^B$. In contrast, drawing $\lceil\log_2N\rceil$ bits and retrying indices outside $[0,N)$ uses a variable number of bits and samples the witness exactly.

## 3. Lower and upper bounds for a finite table

**Necessary lower bound.** At target $T$, the integer totals at active caps cannot exceed $\lfloor M T b_i\rfloor$. The first $T$ for which their weighted sum reaches $Md$ is a lower bound on the optimum over every feasible table. It is exactly $v$ iff $q$ divides $M$. To verify the first threshold it suffices to test its floor vector and its strict predecessor $L_i=\lceil M T b_i\rceil-1$. Before that jump the weighted sum is too small. The checker also verifies that no other recorded price raises the threshold individually. The floor vector need not be attainable.

**Rounding.** Fix a permutation of the continuous support. Round every cumulative mass times $M$ to the nearest integer, with halves rounded up, then difference consecutive rounded values. The resulting counts are nonnegative and sum to $M$. The cumulative errors have absolute value at most $1/2$ and the final one vanishes. Summation by parts bounds the normalized error at cap $k$ by

$$
\frac{\sum_{\ell=1}^{s-1}|C_k(j_\ell)-C_k(j_{\ell+1})|}{2 M b_k}.
$$

The numerator is convex between multiplicities. We minimize the maximum certified half variation over all support orders. The resulting bound is $v+V/M$, with $V$ recorded as `variation_half`. Multiplying $M$ by a positive integer preserves every old ratio by duplicating counts. Consecutive integers need not improve it. For plans $(2,4)$ and $(3,3)$ the optimum uses probabilities $(3/5,2/5)$, so five slots beat six.

**When active caps suffice.** Normalize each active cost row by its direct minimum. On a region of the probability simplex where one active row is largest, comparison with any fixed extra cap is a linear inequality. It suffices to check each vertex of each region. A vertex with $h$ positive probabilities needs at least $h-1$ independent ties with that maximal row, after restricting to its simplex face. With at most three active rows the possible vertices are pure plans, edge intersections and three-way ties. We include even edge intersections below another row. On a three-column support the full-rank matrix makes the interior tie unique.

[The vertex checks](geometry.tsv) give equality of the active and all-cap maxima **for every mixture on the supplied support**. This extends to all recorded histograms in the 18 games with at most two active rows. For both 143 games the extension fails. On cut 0 at cap 3, meeting gives $113955/53107>97443/46648$ and paired gives $16190/7587>96817/46650$. The smaller values are the maxima over the active caps. Checking only those caps could understate the actual cost.

## 4. Exact verification over the recorded pool

Start with a table of claimed ratio $T$. Reconstruct its histogram costs, bound every cap and require a directly priced equality. To exclude a strictly better table, it is **necessary** that its active totals fit the integer box $L$ above. This direction remains valid if an omitted cap can dominate.

For a pair of columns, fixing $M$ leaves one integer count. Each cap inequality restricts that count to an interval. The intersection is empty at the claimed strict threshold. The checker repeats this for every recorded pair. For a three-column support, fix the first count successively from 0 to $M$ and apply the same test to the remaining two.

**All columns.** Let $g_j=w\cdot C(j)-d\ge0$. Any strict improvement satisfies

$$
\sum_j n_j g_j\le G=w\cdot L-Md.
$$

A negative $G$ ends the proof. Otherwise enumerate counts of positive-premium columns within this budget and the slot limit. Denote the remaining allowance by $G'$ and the remaining slots by $n$. Take one tight column as origin, subtract the fixed contributions and $n$ copies of that origin from $L$, and call the residual $R$. For three tight columns, let $A,B$ be the other two columns minus the origin. The remaining problem is

$$
Ax+By+s=R,\qquad x,y\ge0,\quad x+y\le n,\quad s\ge0,\quad w\cdot s=G'.
$$

Eliminating $y$ from the first two equations gives $D x=c\cdot(R-s)$ for a positive determinant magnitude $D$ and signed cofactors $c$ zero outside those coordinates. Each slack $s_i$ lies in $[0,\lfloor G'/w_i\rfloor]$. This box gives a necessary integer interval for $x$. For each surviving $x$ intersect the exact integer bounds on $y$. With two tight columns only the last intersection is needed.

[The checker](exclusion.py) can discard several count splits at once. If the last two premiums agree and the two contributions to $c\cdot R$ differ by a multiple of $D$, exchanging one slot translates the untruncated interval by an integer. If one split has no integer in that interval, all splits of the same total fail. This shortcut is applied before clipping to $[0,n]$. Otherwise every split is tested. Dense mode turns the shortcut off.

Of 1,471,528 positive-premium count vectors, 12,426 reach the final interval test. No strict improvement survives in any row. The [separate search](search.py) obtains its witnesses by updating the incumbent as it visits columns. Its second pass looks for equal cost displacements from different tight columns. It combines substitutions with the same displacement, bounds parent counts from the first two cap equations, and projects the substitution counts onto integer intervals. The independent verifier does not rely on that reduction, search order or visit counts.

[Tests](test.py) exercise 10,296 integer prefix bounds, 2,112 two-plan budgets with 165 strict gaps from the floor bound, 280 three-plan budgets and 230,247 directly enumerated public multisets at $M=1,2,4$. Fourteen deliberately changed claims are rejected. The complete checks preserve the seven initial search failures in [initial.tsv](initial.tsv). These are fixed-record proofs, without a bound on search time for larger games or on the improvement from adding unobserved plans.
