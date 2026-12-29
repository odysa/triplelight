# Why two plans cannot attain the optimum on query 143

Fix the paired proof family on the preserved batch. In this note a plan is a single deterministic vector of retained prefix lengths. Write $U=C_1$, $V=C_2$ and $E=C_{16096}$. Let $b=(36790,46650,398750)$ be their separate minima.

## A tight price

With weights $w=(3172,1289,770)$ the minimum of $w\cdot(U,V,E)$ is $d=578427888$. The [cut ledger](evidence.jsonl) gives this value and [verify.py](verify.py) checks the following upper and lower bounds using those receipts. Reproducing the underlying graph cuts requires the pinned private inputs.

| $U$ | $V$ | $E$ | Probability numerator |
|---:|---:|---:|---:|
|43752|55196|478570|2548009|
|43760|55202|478527|17122850|
|44131|56154|475405|28715864|

Use denominator $q=48386723$. Every row has weighted cost $d$ and the expected vector is

$$
P=\mu b,\qquad \mu=d/(w\cdot b)=289213944/241933615.
$$

All remaining caps meet the same bound by [interpolation](GAME.md). The exact two-endpoint factor was $4431870747/3711750670$. The gap is about 0.00142 in ratio units. We make no assertion that such a gap predicts a measurable difference in elapsed time.

Every optimal lottery must have expectation **exactly** $P$ on these coordinates. Each expected coordinate is bounded above by the corresponding coordinate of $P$. Their weighted sum cannot be below $d$, and all three weights are positive. Every plan used with positive probability must also attain $d$.

## Ruling out *every* pair

If a single plan could attain $P$, then $P$ would be integral. Its least common denominator is $q>1$. Now suppose $P$ lies between two distinct integral vectors $A,B$ in the optimal face. Each coordinate $i$ of either vector lies in

$$
[b_i,b_i+H_i],\qquad H_i=\left\lfloor(d-w\cdot b)/w_i\right\rfloor .
$$

Here $H=(29811,73359,122806)$. Divide $A-B$ by the gcd of its coordinates to get a primitive direction $h$. Then $w\cdot h=0$, $|h_i|\le H_i$, and for some integer $n$,

$$
p=qP=qB+nh .
$$

Indeed $q(P-B)$ is an integer vector parallel to $h$ and the gcd of the entries of $h$ is one. The least-denominator property implies $\gcd(n,q)=1$. The first coordinate $p_1$ is coprime to $q$, so $h_1$ is nonzero. Flip the sign of $h$ if needed.

The remaining search has **29,811** possible positive values $s=h_1$. The coordinates of $h$ are congruent modulo $q$ to

$$
s(1,6457702,14953994)=s\,p_1^{-1}p\pmod q.
$$

Each width is less than $q/2$, so only the centered residues can fit. [support.py](support.py) checks them all. **None** fits both the widths and the plane. This argument covers plans never returned by the cut solver, including any additional ties. The displayed three-plan distribution therefore uses the minimum possible number of plans. It does not claim a unique optimal distribution.

This is a necessary condition for a pair. A surviving direction would give no guarantee that its endpoints were achievable by rooted searches.

## Allowing the searches to meet

The same batch remains a strict separation with interior meetings. The three minima change to $(36790,46648,397758)$. The new tight weights are $(118442,44534,27409)$, the minimum is $20745032991$ and the slack above the weighted sum of separate minima is $3407980757$.

| $U$ | $V$ | $E$ | Probability |
|---:|---:|---:|---:|
|43768|55211|478029|26265629244/60679682819|
|44641|56934|471457|44162871/509913301|
|44139|56163|474879|29158671926/60679682819|

Now $q=8668526117$, $H=(28773,76525,124338)$, and the direction multipliers are $(1,3917448091,7517749244)$. None of the 28,773 positive first-coordinate candidates fits. Three plans are necessary and sufficient for this proof family too. The larger denominators in the lottery describe its probabilities. The argument uses the least common denominator of its **expectations**.
