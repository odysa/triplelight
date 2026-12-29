# Upper bounds on the number of plans

Use the [fixed two-prefix model and notation](README.md). This proof treats all finite nonfree instances. In particular the bound holds simultaneously for every fixed choice of posting orders, with the plan lottery allowed to depend on the orders.

**Additive theorem.** For every real $q\ge1$,

$$
 V_{\min\{r,\lceil750q\rceil\}}\le V+\frac78\frac{\sqrt r}{q^2}.
$$

Thus every $\epsilon>0$ admits support of order at most $\max\{1,\min(r,r^{1/4}/\sqrt\epsilon)\}$. The same bound works throughout the range where the tolerance grows with $r$. The [high-cap example](ADDITIVE.md) has this order.

**Relative theorem.** For $0<\eta\le1$ a factor at most $(1+\eta)V$ needs at most order

$$
 \min\left\{r,\eta^{-1},\sqrt{\frac{1+\log^+(r\sqrt\eta)}{\eta}}\right\},
 \qquad \log^+x=\max(0,\log x).
$$

These are offline guarantees. Both upper constructions can use polynomial-size rational linear programs on explicit traces for rational error tolerances. The constants in the additive theorem favor a transparent proof.

## Common tools

**Conflicts.** For each maximal unresolved pair $(i,j)$ of prefix lengths, require the next forward occurrence or the next reverse occurrence. Both exist since a full trace suffices. A prefix vector satisfies the demand exactly when it covers all these edges, by downward closure of the unresolved pairs. Complete every conflict edge downward along both traces, adding all combinations of earlier or equal endpoints. Feasible prefixes are unchanged. Any ordinary vertex cover of the completed graph can be shrunk to prefixes by keeping only the part of each trace before the first missing occurrence. A lost edge would have a missing occurrence at or before each endpoint, contradicting completion. Monotone costs cannot increase.

**Cap game.** For a finite matrix $U_{P,k}>0$ use the original denominators $b_k$. Finite minimax gives

$$
 \min_p\max_k \frac{\mathbb E_p U_k}{b_k}
   =\max_{w\ge0,\ b\cdot w=1}\min_P w\cdot U(P).
$$

Here $w$ is a multiplier on cap constraints. A composite price with these coefficients may have a different true optimum from $b\cdot w$. A packing LP maximizes $\sum_P x_P$ for $x\ge0,\ \sum_P x_P U_{P,k}\le b_k$. Rescaling shows that its optimum is the reciprocal of the game value. At a basic optimum the positive rows are linearly independent on the tight constraints, giving support at most $\operatorname{rank}U$. In particular $r$ plans attain $V$.

A plan optimal at cap one has ratio at most $r b_1/b_r$, since $C_k\le k C_1$ and $b_k\ge(k/r)b_r$. A plan optimal at cap $r$ has ratio at most $b_r/b_1$. Therefore $V\le\sqrt r$.

**Polarization.** For any feasible plan lottery let $x_e$ be the inclusion probabilities. They decrease weakly along each trace and satisfy $x_f+x_b\ge1$ on conflicts. Conversely, for any such vector in $[0,1]$, retain forward occurrences with $x_e>t$ and reverse occurrences with $x_e\ge1-t$, using one $t\in(0,1)$. Every threshold gives feasible prefixes. For a uniform $t$, inclusions in each cell are nested and its expected cap charge is the sum of its $k$ largest marginals, padding by zeros. This is at most the expected cap charge of any original lottery with those marginals, since any fixed $k$ occurrences contribute at most the capped count. All caps improve weakly together.

## Additive theorem

The difficulty is that a small relative error can still have a large additive cost when $V$ grows. We first bound the contribution of each dyadic band to a scalar optimum. Then we reserve an error allowance for each band in a fixed auxiliary game. Its optimal lottery determines where the cap curves need many tangents. A final LP compresses that lottery. This order of operations keeps all choices independent of the adversary's eventual price.

### 1. A scalar cut with cap labels

Fix $w\ge0$ with $b\cdot w=1$. Put $J=\min_P w\cdot C(P)$. Build one network on the completed conflict graph. The following layers are in arc order.

| Arc | Capacity |
|---|---:|
| Source to each reverse $(c,j)$ | $j w_j$ |
| Reverse $(c,j)$ to each reverse occurrence in $c$ | $w_j$ |
| Reverse occurrence to conflicting forward occurrence | greater than the sum of finite capacities |
| Forward occurrence to each forward $(c,j)$ of its cell | $w_j$ |
| Forward $(c,j)$ to sink | $j w_j$ |

Use $j=1,\ldots,r$ at every cell. A minimum cut selects reverse occurrences on the sink side and forward occurrences on the source side. They cover every conflict. For fixed selected occurrences the best side of each auxiliary vertex costs $w_j\min(j,m_c)$. By the shrinking argument, the minimum cut has value $J$.

Take any maximum flow and decompose it into paths. Each path uses one conflict, with one cap label at each endpoint. For any cover, at cell $c$ the flow incident to selected occurrences with label $j$ is at most $w_j\min(j,m_c)$, by the two capacities on that side. Every path touches a selected occurrence. At **every** scalar-optimal plan all these bounds are equalities, since their sum is the total flow. In particular there can be no positive flow with both endpoints selected by such a plan.

### 2. A bound on the contribution of one price band

Use powers of two $a\le r$ and bands $[a,2a)$ truncated to the integer caps. Set

$$
 W_a=\sum_{j\in[a,2a)}w_j,\qquad G_a=\sqrt a+\sqrt{r/a}.
$$

Write $T_{a,d}$ for flow with its forward label in band $a$ and its reverse label in band $d$. For $T_{a,d}>0$ both $W_a,W_d$ are positive. In a forward cell with $m$ selected occurrences the relevant flow is at most $W_a\min(2a,m)$. Multiplication by $\min(1,k/(2a))/W_a$ brings this within $\min(k,m)$. The analogous charge works in reverse. Every flow path touches a selected occurrence even for a plan optimal at a different cap $k$, so

$$
 b_k\ \ge\ T_{a,d}\min\left\{
 \frac{\min(1,k/(2a))}{W_a},\
 \frac{\min(1,k/(2d))}{W_d}
 \right\}.
$$

For $a=d$, multiply by $w_k$ and sum on that band to obtain $T_{a,a}\le2$. For $a<d$, write $x=W_d/W_a$ and use $d\ge2a$. Summing the same way over the two disjoint bands gives

$$
 1\ge T_{a,d}\left(\min(x,1/2)+\min(1/2,a/(2dx))\right).
$$

Either a summand equals $1/2$ or AM–GM makes the sum at least $\sqrt{2a/d}$. Thus

$$
 T_{a,d}\le\max(2,\sqrt{d/(2a)}).
$$

The bound is symmetric on interchanging roles and cap scales.

For a fixed band in one role, charge one half of the diagonal bound to each direction of the geometric sum. The contribution from a direction with $h$ other bands is at most

$$
 S_h=1+\sum_{i=1}^h\max(2,2^{(i-1)/2})\le (5/2)2^{h/2}.
$$

Indeed $S_0,S_1,S_2$ are $1,3,5$. For $h\ge3$ the added term is $2^{(h-1)/2}$ and $7/2\le5/\sqrt2$. The two directions have $h=\log_2 a$ and $h=\lfloor\log_2(r/a)\rfloor$. Summing both roles and using exact saturation at any scalar optimum $P$ yields the key inequality

$$
 \boxed{\quad W_a C_a(P)\ \le\ \sum_{j\in[a,2a)}w_j C_j(P)\ \le\ 5G_a .\quad} \tag{1}
$$

The first inequality uses monotonicity of cap costs. The second counts all flow at the relevant labels as an upper bound on the flow at selected occurrences. For a price of arbitrary positive normalization, multiply the right side by $b\cdot w$.

### 3. Inflate costs before choosing the knots

Fix $q\ge1$. Define

$$
 A=(16q)^8,\quad \xi=\frac1{4q^2},\quad
 H_a=G_a/\sqrt r,\qquad n_a=\left\lceil16q H_a^{1/3}\right\rceil .
$$

Let $\mathcal I$ contain the central bands $A\le a\le r/A$ and $\mathcal O$ the remaining bands. Here $n_a$ specifies the number of intervals used to approximate cap costs inside an outer band. Define the following fixed matrix on all feasible plans, where $k$ belongs to band $a$.

$$
 L_k(P)=
 \begin{cases}
 C_k(P)+C_a(P)/n_a^2 & a\in\mathcal O,\\[2pt]
 2b_k\displaystyle\sum_{d\in\mathcal I} C_d(P)/b_d & a\in\mathcal I .
 \end{cases} \tag{2}
$$

It dominates the actual costs, since for $a\le k<2a$ one has $C_k\le2C_a$ and $b_k\ge b_a$. All central columns have one common direction. Every entry is a nonnegative linear combination of cap costs fixed independently of any lottery.

We first prove a uniform bound on the game value of $L$. For **each** normalized multiplier $w$, let

$$
 Y=\sum_{a\in\mathcal I}\sqrt{G_a},\qquad
 f_a=\frac{\xi\sqrt{G_a}}{Y b_a}\quad(a\in\mathcal I),
$$

with all other coordinates zero. If the central set is empty take $f=0$. Only the base cap of each central band receives a floor. Choose any original scalar minimizer $P$ at $w+f$. Then $b\cdot(w+f)\le1+\xi$ and

$$
 w\cdot C(P)\le (w+f)\cdot C(P)\le(1+\xi)V\le V+\frac{\sqrt r}{4q^2}.
$$

The additional outer cost at $w$ is at most

$$
 5(1+\xi)\sum_{a\in\mathcal O} G_a/n_a^2
 \ \le\ \frac{25}{4}\frac{\sqrt r}{256q^2}\sum_a H_a^{1/3}
 \ <\ \frac{25\cdot19}{4\cdot256}\frac{\sqrt r}{q^2}.
$$

Here (1) applies at $w+f$, and $\sum H_a^{1/3}\le2/(1-2^{-1/6})<19$ by summing the two geometric tails. The **entire** central contribution to $w\cdot L(P)$ is at most

$$
 2\sum_{a\in\mathcal I}\frac{C_a(P)}{b_a}
 \ \le\ \frac{10(1+\xi)Y^2}{\xi}
 \ \le\ \frac{50\cdot169}{16^4}\frac{\sqrt r}{q^2}.
$$

This uses $\sum_k w_k b_k=1$, then $f_a C_a(P)\le5(1+\xi)G_a$ by (1), and $Y\le2(r/A)^{1/4}/(1-2^{-1/4})<13(r/A)^{1/4}$. The bound is zero on the left when there are no central bands.

The coefficients sum to $1/4+475/1024+8450/65536<7/8$. Thus $\min_P w\cdot L(P)\le V+(7/8)\sqrt r/q^2$ for every normalized $w$. Finite minimax now gives **one** lottery $p$ such that

$$
 \mathbb E_p L_k\le (V+(7/8)\sqrt r/q^2)b_k\qquad\text{for all }k. \tag{3}
$$

The selected scalar minimizer was allowed to depend on $w$. From this point on, $p$ is fixed.

### 4. Freeze a small set of tangents for that lottery

Let $N_m(P)=\#\{c:m_c(P)=m\}$. For an outer band $a$, put $B=\mathbb E_p C_a>0$. On $[a,2a]$ assign atom mass $a\mathbb E_p N_m/(2B)$ to each integer $a\le m<2a$ and distribute the remaining mass uniformly. At least half is uniform because the cells in this band pay $a$ each at cap $a$. For cumulative distribution $F$, take endpoints $a,2a$ and interior knots $\inf\{x:F(x)\ge i/n_a\}$ for $0<i<n_a$. Repeated knots generate empty intervals.

For consecutive distinct endpoints of a positive interval $[l,u)$, its **open** interior has mass at most $1/n_a$. In fact the cumulative mass through $l$ is at least the left fraction and the mass strictly below $u$ is at most the right fraction. Consequently

$$
 \frac{u-l}{2a}+\frac{a}{2B}\mathbb E_p\sum_{l<m<u} N_m\le\frac1{n_a},
 \qquad
 (u-l)\mathbb E_p\sum_{l<m<u}N_m\le\frac B{n_a^2}
$$

by AM–GM. Even in the last truncated band the measure uses all of $[a,2a]$.

Freeze these knots and define, for each actual cap $l\le k<u$,

$$
 U_k(P)=\sum_{m\le l} mN_m(P)+k\sum_{m>l}N_m(P).
$$

This is an upper tangent in the cap variable. It is exact except for $l<m<k$, where its excess per cell is $k-m$. At an interior knot the next positive interval is used. Hence $U_k(P)\ge C_k(P)$ for every plan and $\mathbb E_p U_k\le\mathbb E_p L_k$ for this one lottery. On central caps set $U_k=L_k$. Pointwise domination of $U$ by $L$ is unnecessary and can fail.

By (3) the frozen matrix game has value at most $V+(7/8)\sqrt r/q^2$. It suffices to keep only rows in the support of $p$. Each positive outer interval uses two column directions, and all central caps use at most one more. Packing on these frozen rows produces a new lottery with the guaranteed ratio for $U$ and thus for $C$. Its support is bounded by $r$ and by

$$
 1+2\sum_{a\in\mathcal O}n_a
 \ \le\ 1+608q+2(66+16\log_2 q)
 \ \le\ 741q.
$$

Indeed $|\mathcal O|\le 2(1+\log_2 A)$, including when the central set is empty, and $\log_2 q\le2(q-1)$ for $q\ge1$. This proves the additive theorem with room in the constants. Choosing $q=\max(1,r^{1/4}/\sqrt\epsilon)$ proves the uniform upper order.

## Relative theorem

The [companion note](../grid/README.md) treats the sharp width-independent grid factor. The argument below needs only finite moment matching, clipping and a second optimization. Its key point is that we keep the same threshold support for all prices, even though the clipping level may depend on the price.

**Quadrature and a second optimization.** Start with an optimal lottery. Write $C_k(t)$ for its polarized rows and $F(k)=\int_0^1 C_k(t)\,dt>0$. Choose $n$ equal bins and marks $M\subseteq\{1,\ldots,r\}$ containing 1. Write $a(k)$ for the largest mark at most $k$ and put $h=\max_k(1-a(k)/k)$. Integrate the bin indicators and marked costs exactly by a probability law $\pi$ on at most $n+|M|$ thresholds. This follows by taking representatives of the open intervals cut by all switches and bin boundaries, then taking a basic nonnegative solution of the moment equations. The bin masses already imply normalization. Fix the finite positive support $S$ of $\pi$.

For arbitrary multipliers $w\ge0$ define

$$
 R(t)=\sum_k w_k C_k(t),\qquad
 L(t)=\sum_k w_k(C_k(t)-C_{a(k)}(t)),\qquad d=\min_{t\in S}R(t).
$$

Here $L(t)$ denotes a scalar residual for this proof. Subscripts $+$ and $-$ restrict sums to cells of the two roles. The two $L_\pm$ are monotone in opposite directions in $t$, since $\min(k,m)-\min(a(k),m)$ is nondecreasing in $m$. Also $0\le L_\pm\le hR_\pm$ cell by cell. Clip to $J_\pm=\min(L_\pm,hd)$. For either monotone function the sum of the bin oscillations is at most $hd$, so its integration discrepancy has magnitude at most $hd/n$. On $S$ one has $R\ge d$ and

$$
 0\le L-J_+-J_-\le
 h\big((R_+-d)_+ +(R_--d)_+\big)\le h(R-d).
$$

Exact integration of $R-L$, and nonnegativity of the clipped excess off $S$, give

$$
 \mathbb E_\pi R-\int R
 \le 2hd/n + h(\mathbb E_\pi R-d).
$$

Since $\mathbb E_\pi R\ge d$ and $h\le1$, this implies $d(1-2h/n)\le (1-h)\mathbb E_\pi R+hd-2hd/n\le\int R$. For $w$ normalized by $\sum_k w_k F(k)=1$, the right side is one. If $2h<n$, apply finite minimax on the fixed rows $S$ using denominators $F(k)$. A distribution on $S$ then costs at most $F(k)/(1-2h/n)$ at every cap. Its weights are reoptimized. The quadrature law itself need not satisfy those inequalities.

**Counting.** Let $B=1+\log^+(r\sqrt\eta)$. When $\eta B\le1$, take $\gamma=\sqrt{\eta B}$ and $n=\lceil4\gamma/\eta\rceil$. Start at mark 1 and advance by

$$
 a'=\min\{r,\max(a+1,\lfloor(1+\gamma)a\rfloor)\}.
$$

Then $h\le\gamma$, since a step of one has no intervening integer. Beyond $2/\gamma$ all nonterminal steps grow by at least a factor $1+\gamma/2$. This gives $O((1+\log^+(r\gamma))/\gamma)$ marks, and $\log^+(r\gamma)\le B-1+(\log B)/2$. Thus there are $O(\sqrt{B/\eta})$ selected rows. Here $F(k)\le Vb_k$ follows from polarizing the optimal lottery. The inflation satisfies $2h/n\le\eta/2\le\eta/(1+\eta)$. When $\eta B>1$, take only mark 1 and $n=\lceil 4/\eta\rceil$. This gives $O(1/\eta)$ rows and $2h/n\le\eta/2$. The same choice always works, so taking the smallest of the three available bounds proves the theorem.

## Constructive consequence for explicit traces

If $r$ was supplied as a loose upper bound, run the construction with the actual width $r_0=\max(|F|,|R|)$ of the explicitly listed roots. Caps above $r_0$ duplicate the last cost column and floor. Since $r_0\le r$, using the actual width preserves the stated support bounds.

The proofs above have finite algorithms. To obtain the initial lottery for (3), or an exact optimal lottery for the relative proof, use a marginal LP. Introduce $0\le x_e\le1$, nonincreasing on traces and satisfying every conflict. For each pair $(c,k)$ use separate nonnegative variables $\tau_{c,k}$ and $z_{e,k}\ge x_e-\tau_{c,k}$ for $e$ in cell $c$. The sum of the $k$ largest marginals of that cell is

$$
 \min_{\tau\ge0}\left(k\tau+\sum_{e\in c}(x_e-\tau)_+\right).
$$

The right side bounds any $k$-term sum and equality holds by choosing the $k$th largest padded marginal. Sum the linear upper expressions $k\tau_{c,k}+\sum_{e\in c}z_{e,k}$ over cells to obtain variables bounding expected polarized cap costs. Use these in (2) or in the original objective and minimize the common ratio bound. The nonnegative coefficients ensure exactness. Any lottery yields feasible marginals and simultaneous top-$k$ costs no larger than its costs. Conversely polarizing LP marginals realizes all the top-$k$ sums simultaneously. Representatives between consecutive threshold switches give a lottery on at most one more row than the number of occurrences. Each $b_k$ can be computed by the scalar network at the unit cap price. The final packing LP only uses the selected rows.

With rational $\epsilon>0$, the choice of $q$ above makes $A$ rational and the sixth power of $16qH_a^{1/3}$ a rational plus a rational multiple of $\sqrt r$. Integer comparisons for the ceilings are exact by squaring after checking signs. If $q\ge r$, use the original LP directly. Otherwise the number of knots is polynomial in $r$. The floors $f$ are only used in the proof of (3). The LP, a basic rational solution, atom masses, knots and frozen costs all use rational arithmetic. For rational $\eta$ one may replace $B$ by $1+\max(0,\lceil\log_2(r\sqrt\eta)\rceil)$, within a constant factor, and use the original LP directly when $\eta\le r^{-2}$. Bin counts and marks use integer comparisons with square roots. These observations give polynomial size and bit complexity with standard rational LP algorithms for explicit traces and conflicts. They give no runtime claim for an online scheduler or a compressed input whose traces were never enumerated.
