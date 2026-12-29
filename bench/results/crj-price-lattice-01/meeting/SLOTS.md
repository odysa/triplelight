# Splitting a paid label in meeting 143

Use the three forced probabilities $p_A,p_B,p_C$ and $D$ from [the projection proof](README.md). There are two different sampling questions.

* General fair-bit trees already attain the global minimum with three plans and $D$ slots. Every bit-optimal law on this minimum grid uses exactly three plans.
* With one contiguous interval per distinct output plan, three bits is sharp with $D$ slots. Beating three requires a multiple of $128D$ slots if a finite equal-slot representation exists. That threshold is attained, with interval mean $3057/1024$.

## A fourth plan without any change to expected work

In `raw/faces.jsonl` the maximal source anchor for meeting 143 has plan identifier beginning `ffe487a0`. The archived support plan for B begins `3bb1bfbc`. They have different commitments under the same deterministic encoding and identical full multiplicity histograms. Thus either plan has the same work at every cap. The full identifiers are in [the report](report.json). Splitting B between them preserves feasibility and optimality at every cap, regardless of the split.

More generally a feasible refinement of the three masses is bit-optimal exactly when all binary digits of each mass are partitioned among its subplans, taking terminating expansions at dyadics. Indeed, for every depth the sum of the scaled floors of subplan probabilities is at most the scaled floor of the parent probability. Any strict deficit at any depth strictly increases the optimal tree mean. Equality throughout is equivalent to partitioning the digits by taking successive differences of the floors. The fixed-law generating tree attains the resulting mean.

Take $q=\lfloor 128p_B\rfloor/128=11/128$. Giving $q$ to the new plan and $p_B-q$ to the old one partitions the first seven digits and the tail. It is bit-optimal and its least slot count is $128D$ since $D$ is odd and the projection still requires $D$. The same split at every depth $h$ where the $h$th digit is one gives bit-optimal laws of denominator $2^hD$. These denominators are unbounded, even on this fixed instance.

## The minimum slot grid cannot split a label optimally

Write $[a]_D$ for the least nonnegative residue. If a probability $n/D$ is split into two positive parts $u/D$ and $(n-u)/D$ without increasing the optimal mean, then at every $t\ge0$
$$
 [2^tu]_D+[2^t(n-u)]_D=[2^tn]_D.
$$
This follows from the floor equality above. It also applies to any proper grouping of subplans. Both terms are positive because $D$ is odd. A short calculation excludes every split without scanning $D$ possibilities.

| Label | $n$ | Small residue $m$ | Shift $s$ | Largest depth needed after rotation |
| --- | ---: | ---: | ---: | ---: |
| A | 26265629244 | 11 | 20 | 34 |
| B | 5255381649 | 119 | 5 | 42 |
| C | 29158671926 | 97 | 21 | 41 |

For each row there exists a depth $t=s+24j$, with $j\ge0$, at which $[2^t n]_D=m$. To verify existence, write $D=119r$ for $r=509913301$ prime. The number 2 has order $r-1=2^2\cdot3\cdot5^2\cdot13\cdot17\cdot7691$ modulo $r$. The checker tests primality by trial division and verifies $2^{(r-1)/a}\not\equiv1\pmod r$ for every prime divisor $a$ of $r-1$. As $\gcd(24,r-1)=12$, powers of $2^{24}$ modulo $r$ are exactly the solutions of $z^{(r-1)/12}=1$ there. The following three identities suffice, with both bases in the last one nonzero modulo $r$.
$$
 2^{24}\equiv1\pmod{119},\quad 2^s n\equiv m\pmod{119},\quad
 (2^s n)^{(r-1)/12}\equiv m^{(r-1)/12}\pmod r .
$$
Hence some $2^{24j}$ sends $2^s n$ to $m$ modulo $r$ while retaining equality modulo 119.

At that depth the first subcount residue must be some $v\in\{1,\ldots,m-1\}$. For all 224 candidates across the table, [the verifier](verify.py) finds a $k$ no greater than the listed depth with $[2^k v]_D>[2^k m]_D$, contradicting the required equality at $t+k$. So no label can split on a bit-optimal $D$-slot law. This proves rigidity of the number of plans, without identifying the plan within each label.

The same calculation applies after the first $h$ digits on a $2^hD$ grid. The parent tail in units of $1/D$ starts at $[2^h n]_D$. A rotation to $m$ can always be taken later by adding a multiple of the period. Hence in each label at most one subplan can retain a nonzero tail after depth $h$. Earlier one-digits can be allocated separately subject to all cap constraints.

## Contiguous intervals

Assign a contiguous piece of $[0,1)$ to each plan in a chosen order. Read bits until the current dyadic bin lies inside one piece, ignoring the null set of endpoint ambiguities. At depth $t$ let $U_t$ count distinct bins containing a boundary strictly in their interior. The mean is $\sum_t 2^{-t}U_t$ and $U_t\ge F_t$ from the projection proof. Adjacent pieces with identical outputs can be merged. For three plans the first and last have mass below one half, so the two interior boundaries straddle one half. They are non-dyadic. Every permutation has $U_0=1$ and $U_t=2$ for $t\ge1$, giving three bits.

The four distinct plans above in the order new B, A, old B, C have lengths
$$
 (q,\ p_A,\ p_B-q,\ p_C).
$$
The dyadic boundary aligns at depth seven. The other two persist and occupy distinct bins from depth eleven onward. Counting the bins gives
$$
 U_0=1,\quad U_1=\cdots=U_6=2,\quad
 U_7=\cdots=U_{10}=1,\quad U_t=2\quad(t\ge11).
$$
The mean is $3057/1024=2.9853515625$ bits.

### A sharp slot threshold even with many intervals

Suppose the interval lengths are integer multiples of $1/H$ with $D\mid H$ and $2^{h+1}\nmid H$. If a depth $t$ has only one unfinished bin, every boundary outside its interior is aligned at that depth and hence is a multiple of $2^{-h}$. Every label must have positive mass inside the bin because each has non-dyadic probability. At most two labels can cross its two edges. Choose a label that does not cross either. Its mass outside the bin is an integer multiple of $2^{-h}$, so
$$
 2^{-t}\ge \delta_h=\min_\ell\left(p_\ell-2^{-h}\lfloor 2^h p_\ell\rfloor\right).
$$

* If $128\nmid H$, use $h=6$. Here $\delta_6=276857239/32634451264>1/128$. This excludes a single unfinished bin from depth seven on. The forced $F_t=2$ at depths one through six then gives a lower bound of three.
* If $256\nmid H$, use $h=7$. Here $\delta_7=43801177/65268902528>1/2048$. This excludes a single unfinished bin from depth eleven on. The four-plan construction attains the resulting bound for every $H$ divisible by $128D$ with $256\nmid H$.

Thus the fewest slots allowing an interval mean below three is $128D=7766999400832$. The bounds also permit several pieces per label, provided all boundaries lie on the stated grid.

### A sharp bound for at most four intervals even off a slot grid

If $U_7\ge2$, the first seven levels and at least one unfinished bin at all later depths give mean at least $3-1/128>3057/1024$. Otherwise all three labels meet the unique unfinished bin at depth seven. Each label has mass greater than $1/128$. A label confined inside the bin therefore needs another interval elsewhere. Four intervals cannot all meet the bin, since the two inner pieces would be confined there and at least one of the three labels would have no mass outside. Consequently exactly three meet it, one per label. The middle label $i$ also occupies the fourth interval at an outer end, of dyadic length $q_i=\lfloor128p_i\rfloor/128$.

Up to reversal the six possibilities are $(q_i,p_j,p_i-q_i,p_k)$ over permutations of the labels. Counting boundary bins gives $765/256$ when $i=A$, $3057/1024$ when $i=B$ and $383/128$ when $i=C$. This lower bound allows all candidate splits. Only the attaining B split needs a second certified plan.

No fixed finite interval partition achieves the unrestricted generating-tree optimum. Its unresolved counts are eventually constant once all dyadic boundaries align and the remaining boundaries separate. The optimal $F_t$ takes both values infinitely often. We do not determine the best interval mean with more than four pieces and no slot restriction.

## Why the grid convention matters

**Counterexample to dropping the grid requirement.** Permit disjoint intervals for the same output with boundaries unrelated to the output law's denominator. Use the published four widths $(11/128,p_A,p_B-11/128,p_C)$ but output the original B plan on both B pieces. The output law still needs just $D$ slots and the interval mean is $3057/1024<3$. It is the boundary grid that needs $128D$ here. In the stated one-piece-per-plan convention the fourth distinct plan prevents this ambiguity.

If arbitrary repetitions off-grid are allowed, the infimum over finite interval partitions is $L_*$, never attained. Keep the optimal tree's resolved leaves through depth $t$. Fill each unfinished bin by at most three intervals in proportions given by the residual label masses normalized by their sum. The remaining conditional mean is at most three bits. The excess above $L_*$ is at most $3F_t/2^t\le6/2^t$. Conversely any fixed finite partition has eventually constant unfinished counts, unlike the recurring optimal sequence. This argument does not settle the best partition with one interval per distinct feasible plan.

The [independent calculation](audit.py) checks the cut, lower bounds,
slot threshold and interval counterexample using the game evidence,
chain and costs. Run from this directory.

~~~sh
python3.12 -IBS -Werror audit.py ../../crj-price-game-01 ../raw ../sample | cmp - verified.txt
~~~
