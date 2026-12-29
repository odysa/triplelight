# The extra cost of protecting against every concave price

For a fixed instance let $\lambda$ be the least worst expected ratio against nonnegative scalar prices of distinct cells and deliveries. Let $\gamma$ be the analogous value for a common nondecreasing concave price per cell, zero at multiplicity zero. Prices are fixed before sampling a plan. Assume each cell is used at most $r$ times. Ignore zero prices and all-free instances.

**Claim.** For $r=1,2$ the games coincide. For integer $r\ge3$ the sharp supremum of $\gamma/\lambda$ is

$$
1+\max_{t=2,\ldots,r-1}D_r(t),\qquad
D_r(t)=\frac1{\left(\sqrt{t/z_t}+1/\sqrt{B_t}\right)^2-1},
$$

$$
z_t=\frac{(t-1)(r-t)}{r-1},\qquad
B_t=\max\{t-1,(r-t)/t\}.
$$

This includes $9/8$ for three roots and $16/11$ for sixteen. The supremum holds already for a directed tree with the complete product of $r$ sources and $r$ targets, all demands true, and a unique seven-edge path per demand in the retained-prefix model. The excess is asymptotic to $r^{1/3}/3$.

The upper bound uses only the cap curves of a finite nonempty plan set. The matching graph family assumes fixed BFS traces with one retained prefix per root and role. A pair is settled by arrival, exhaustion or a compatible meeting of its own two cursors. Cells are keyed by role, current vertex and previous neighbor, with a start symbol. No other root's proof or unobserved suffix can settle a pair.

## Upper bound

Write $C_k(P)=\sum_c\min(k,m_c(P))$, $1\le k\le r$, and $v_k=\min_P C_k(P)$. Extend each plan's curve linearly between integer caps. Endpoint guarantees suffice for scalar prices. Guarantees on all caps suffice for all common concave prices by expanding a price in caps with coefficients equal to consecutive drops of its increments. In either case the sum of weighted separate minima lower-bounds the joint optimum, and every tested price belongs to the family.

Normalize all costs by $v_1$, so $v_1=1,v_r=x\in[1,r]$. Minimax for the finite cap game gives

$$
\gamma=\max_{w\ge0,\ \sum w_k=1}
\frac{M}{\sum_k w_kv_k},\qquad M=\min_P\sum_k w_k C_k(P).
$$

Indeed turn the adversary's probabilities on normalized columns into weights by dividing by $v_k$ and renormalizing. Fix $w$ and let $\mu=\sum k w_k$. Concentration at either endpoint is trivial. Define

$$
L_y=1+(x-1)\frac{y-1}{r-1},\quad
Z_y=\min(y,x)-L_y,\quad A=\sum_k w_k Z_k,
$$

$$
T=\sum_k w_k\min\left\{\frac{k-1}{\mu-1},\frac{r-k}{r-\mu}\right\}.
$$

Every plan lies above $L$ by concavity. At the scalar-optimal lottery, expected cap $k$ costs at most $\lambda\min(k,x)$ because $C_k\le k C_1$ and $C_k\le C_r$. Thus $M\le\lambda(L_\mu+A)$.

The central step is a **common lower bound for all plans at the mean cap**. Concavity gives $C_\mu(P)\ge\sum_k w_k C_k(P)\ge M$ for every plan. The nonnegative concave difference $C_y(P)-L_y$ therefore lies above the two line segments joining zero at the endpoints to $M-L_\mu$ at $\mu$. Minimize at each integer $k$, then average. This proves $\sum w_k v_k\ge L_\mu+T(M-L_\mu)$. As $M/[L_\mu+T(M-L_\mu)]$ is nondecreasing in $M$ and $\lambda\ge1$,

$$
\frac{M}{\lambda\sum w_kv_k}
\le\frac{L_\mu+A}{L_\mu+T A}.
$$

**Why integer pivots suffice.** For fixed weights, $\mu,T$ are independent of $x$. The last ratio increases with $A/L_\mu$. This is a ratio of affine functions of $x$ between consecutive integers with positive denominator. Its maximum is attained at an integer $x=t$. The endpoints give $A=0$. This step avoids rounding a continuous optimizer.

Set $R=r-1$, $s=\mu-1$, $a=t-1$, $b=r-t$. The average $A$ obeys

$$
A/L_\mu\le
\frac{\min\{sb,(R-s)a,T\max(sb,(R-s)a)\}}{R+sa}.
$$

The first two bounds follow by averaging the two affine branches of $Z_k$. For the third, bound $RZ_k=\min((k-1)b,(r-k)a)$ by the tent in $T$ times $\max(sb,(R-s)a)$ pointwise.

Let $d$ denote the excess of $(L_\mu+A)/(L_\mu+TA)$ over one. When $d>0$ we have $0<T<1$. For $s\le a$, maximize $\min(sb,T(R-s)a)/(R+sa)$ by intersecting its increasing and decreasing branches. This gives $L_\mu/A\ge1/(Ta)+t/b$. For $s\ge a$, intersect $Tsb$ and $(R-s)a$ instead, obtaining $L_\mu/A\ge t/(Tb)+1/a$. Since $1+1/a+t/b=t/z_t$,

$$
\frac1d=\frac{L_\mu/A+T}{1-T}
\ge \frac1{T B_t}+\frac{t/z_t}{1-T}-1
\ge \left(1/\sqrt{B_t}+\sqrt{t/z_t}\right)^2-1.
$$

The last inequality is Cauchy–Schwarz. Taking the largest integer value proves the claim.

## Matching plans and trees

Fix integer $t$ and let $\eta=1/(1+\sqrt{B_t t/z_t})$. Consider the two plan curves $F_k=\min(k,t)$ and $G_k$ affine between endpoints $(U,E)$ given by

$$
(U,E)=
\begin{cases}
(1+\eta(t-1),t),& t^2\ge r,\\
(1,t+\eta(r-t)),& t^2<r .
\end{cases}
$$

Plan $F$ simultaneously attains both endpoint minima. At cap $t$, $G_t=L_t+\eta z_t<t$. Choosing $F$ incurs relative excess $\alpha=t/G_t-1$ at that cap. Choosing $G$ incurs excess $\beta=\eta B_t$ at the worsened endpoint. Any lottery therefore has worst excess at least $1/(1/\alpha+1/\beta)=D_r(t)$, since $1/\alpha+1/\beta=(t/z_t)/(1-\eta)-1+1/(\eta B_t)$. Equality for the two-plan game also follows from the upper bound at this integer pivot.

Use $t$ hard sources and $r$ targets with all demands. The oriented tree has the following spine.

~~~text
s_i → x → a → p → q → c → b → t_j
~~~

Add $K$ outgoing dead leaves to $x$, $M$ private incoming leaves to each $t_j$, and $L$ shared incoming leaves to $b$. The letter $M$ here counts leaves. Until one of the two cursors of a demand crosses the central edge, its two searches remain in opposite components. Neither side can exhaust, arrive or meet. Thus either every hard forward root crosses or every reverse root crosses. The spine's two spacers place all leaf-list ends before the crossing in every BFS tie order.

| Prefix | Price at cap $k$ |
|---|---|
| All hard forward crossings | $2t+(2K+5)\min(k,t)$ |
| All reverse crossings | $r(2M+2)+(2L+5)k$ |
| All forward arrivals | Forward crossing cost plus $(r+5)\min(k,t)$ |
| All reverse arrivals | Reverse crossing cost plus $(t+5)k$ |

A delivery includes a neighbor or a list end, including empty lists. Forward pays two private events at each seed and shares the rest. Reverse pays $2M+2$ private events at each seed and its private leaves, then shares all remaining events. A cell includes the role.

After dividing by $2K$, let $K$ grow with

$$
M=\left\lfloor\frac{K(rU-E)}{r(r-1)}\right\rfloor,\qquad
L=\left\lfloor\frac{K(E-U)}{r-1}\right\rfloor.
$$

Both crossing and completion curves converge to $F,G$, respectively, since $G_k=(rU-E+k(E-U))/(r-1)$. If exactly $r$ sources are required, attach $r-t$ extra sources by disjoint private six-edge paths into $b$. Their cheap forward arrivals and the extra reverse work add only $O_r(1)$ events. The hard demands still force the same dichotomy and every witness has seven edges.

More precisely let $h=r-t$ be the number of added paths. Hard forward crossings are unchanged. Forward completion gains $12h+r(k-\min(k,t))$, accounting for the new private events and greater use of the final shared list. Reverse crossings gain between $3hk$ and $5hk$. Each path adds one neighbor to the list at $b$ and two events at depth two. Two further events at depth three may precede the crossing. Reverse completion gains exactly $11hk$. After the added neighbor per path it reads four two-event lists at depths two through five, and the last layer gains one neighbor and one list end per path. The charges are shared across all target roots.

Every feasible plan dominates one crossing curve, and both completion curves are attainable. Hence every cap optimum converges to $\min(F_k,G_k)$ after scaling and the scalar factor tends to one. Classify plans crossing on both sides arbitrarily. The two lower bounds on conditional excesses converge to $\alpha,\beta$, so the ratio approaches at least $1+D_r(t)$. Choose a maximizing integer.

## Asymptotics

The expression is unchanged by $t\mapsto r/t$. With $y=\max(t,r/t)$,

$$
D_r(t)^{-1}=\frac{2}{y-1}+\frac{y}{r-y}
+2\sqrt{\frac{1+1/(y-1)+y/(r-y)}{y-1}}
\ge y/r+2/\sqrt y\ge3r^{-1/3}.
$$

Taking an integer $t$ nearest $r^{2/3}$ gives equality to first order.

The continuous peak on $y\ge\sqrt r$ solves $(r-1)(y^2-r)^2=y(r-y)^3$. Indeed minimize $(1+\sqrt{(r-1)y/(r-y)})/\sqrt{y-1}$. Its derivative changes sign once because $(y^2-r)/(\sqrt y(r-y)^{3/2})$ increases from zero to infinity. It suffices to compare the integers bracketing this peak and its image under $y\mapsto r/y$, restricted to $2,\ldots,r-1$. Keeping the integer restriction matters already at $r=4$.

## Finite checks

Run from this directory with Python 3.10 or later.

~~~sh
set -eo pipefail
shasum -a 256 -c SHA256SUMS
python3 -IBS -Werror verify.py | cmp - report.json
~~~

The verifier checks 3,232 dual inequalities over all uniform distributions on nonsingleton cap subsets for $r=3,\ldots,7$. It checks the closed-form bound at each integer pivot and the fractional-linear endpoint comparison at thirds of the intervening intervals. The graph check counts 1,020 cap cases for these root counts, all integer pivots, three leaf settings, both lexical tie orders and both source counts. It constructs the traces, confirms length-seven arrivals, examines the reached sets just before crossing and verifies both crossing and completion charges.

An initially tested bound of $(r-t)(12+r)$ extra charge for every padded curve failed. At $r=3,t=2,K=M=L=0$, cap two reverse completion increases from 30 to 52, exceeding that proposed allowance of 15. The exact $11hk$ term above accounts for repeated reverse use.

The larger rows in report.json evaluate formulas only, with $K=10^{12}$. They use integer square roots and rational arithmetic. Decimal fields are rounded down after eight decimal places. To obtain a finite lower bound, let $f,g$ be the crossing lower bounds and $F,G$ the completion costs in the padded tree. At the worsened endpoint $j$ define $a=f(t)/G(t)-1$ and $b=g(j)/F(j)-1$. When both are positive, the dichotomy gives $\gamma\ge 1+ab/(a+b)$. The all-forward completion gives $\lambda\le\max_{i\in\{1,r\}}F(i)/\min(f(i),g(i))$. Dividing certifies a lower bound for that particular finite instance. In these rows it is within $10^{-6}$ of the supremum. No large graph was materialized.
