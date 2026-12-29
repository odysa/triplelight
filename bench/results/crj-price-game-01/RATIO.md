# What is lost by testing only two prices?

For a fixed nonfree batch let $\lambda$ be the best expected simultaneous factor for distinct cells and deliveries, and let $\mu$ be the corresponding factor for **every common nondecreasing concave price** vanishing at zero. Both are offline, allow one random plan, and compare its expected cost to the optimum at the particular price. The price is independent of the draw. See [the model](../crj-price-uncertainty-01/THEORY.md) and [the finite game](GAME.md).

The two factors need not be equal. We bound **their ratio on the same instance**. Worst-case bounds on either game separately leave this question open.

## Theorem

With at most $r$ roots on either side, the supremum of $\mu/\lambda$ is one for $r\le2$. For $r\ge3$ define

$$
B_r(x)=\frac{x-1}{(1+\sqrt{x(r-1)/(r-x)})^2}
\qquad (1<x<r).
$$

The sharp ratio is

$$
\boxed{\displaystyle
 \left(1-\max_{k=2,\ldots,r-1}\max\{B_r(k),B_r(r/k)\}\right)^{-1}.}
$$

It is $9/8$ at $r=3$, $16/11$ at $r=16$ and asymptotic to $r^{1/3}/3$. Oriented trees with all $r^2$ pairs reachable approach the bound, both with and without interior meetings. In that construction $\lambda\to1$. Every requested pair has a unique path of length seven.

The upper bound applies to **any finite set** of nonzero cost curves $C$ on $[0,r]$ that are nondecreasing and concave, affine between consecutive integers and zero at zero. Here $C(t)=\sum_c\min(m_c,t)$, where $m_c$ is the number of roots using an oriented posting cell. Equivalently $C(k)$ is the sum of the largest $k$ entries of the decreasing vector of counts of cells used at least once, at least twice, and so on.

## Upper bound

Let $b(t)=\min_C C(t)$ using the actual interpolated curves, so $b$ is concave. Scale to $b(1)=1$ and write $x=b(r)$, with $1\le x\le r$. Every price is a nonnegative combination of integer caps. For $r\le2$ this proves the result directly.

By finite linear programming duality there is a probability law on integer caps $K$ such that, writing $d=\min_C\mathbb E C(K)$,

$$
\mu=d/\mathbb E b(K).
$$

Indeed the dual weights on ratios are converted to weights on costs by dividing by $b(k)$ and normalizing. Put $y=\mathbb E K$. Either endpoint value of $y$ gives ratio one. Otherwise put $M=\mathbb E(y-K)_+=\mathbb E(K-y)_+$ and $f=\mathbb E\min(K,x)$.

An optimal endpoint lottery costs at most $\lambda\min(t,x)$ in expectation at $t$, by monotonicity and concavity from zero. Thus $d/\lambda\le f$. Jensen's inequality also gives $b(y)\ge d$, by applying it to each plan and then minimizing. Interpolating lower bounds at $1,y,r$ gives

$$
\mathbb E b(K) \ge H(d/\lambda),\qquad
H(v)=v-M\left(\frac{v-1}{y-1}-\frac{x-v}{r-y}\right).
$$

Here $H(v)$ is the average of the two line segments through $(1,1),(y,v),(r,x)$. It is positive for positive $v$ and affine with nonnegative intercept. Therefore $v/H(v)$ is nondecreasing, and

$$
\frac{\mu}{\lambda}\le \frac{f}{H(f)}=\frac1{1-L},\qquad
L=\frac{M}{f}\left(\frac{f-1}{y-1}-\frac{x-f}{r-y}\right).
$$

### Why the maximum uses an integer pivot

For fixed law of $K$, $f$ is affine between consecutive values of $K$ as $x$ varies. Thus $L$ is a ratio of affine functions with positive denominator on each such interval. It attains its maximum at an endpoint. At $1$ and $r$, $L=0$. It suffices to bound $L$ for integer $x=k$ between them, even if the original batch had nonintegral $x$.

Suppose first $y\le x$. The bracket in $L$ is nonnegative because the graph of $\min(t,x)$ lies above its endpoint chord. Pointwise,
$(y-K)_+\le (x-K)_+(y-1)/(x-1)$.
Hence $M\le(x-f)(y-1)/(x-1)$. Substitute and then use $y\ge f$ to get

$$
L\le\frac{x-f}{f(x-1)}
 \left(f-1-\frac{(x-f)(y-1)}{r-y}\right)
\le \frac{(x-f)(f-1)(r-x)}{f(x-1)(r-f)}.
$$

For $z=(f-1)/(r-f)$ the last expression equals
$(r-x)z(1-(r-x)z/(x-1))/(1+rz)$.
Its derivative changes sign from positive to negative at
$z=(\sqrt{x(r-1)/(r-x)}-1)/r$.
The maximum there is $B_r(x)$.

For $y>x$ replace $K$ by $r/K$, weighting each atom by $K/y$, and put $x'=r/x$. The new mean is $r/y\le x'$, the new $f$ is $rf/(xy)$, and the new $M$ is $rM/y^2$. Substitution leaves $L$ unchanged. The previous inequality works with real atoms and bounds $L$ by $B_r(r/x)$. This transformation is made **after** selecting an integer pivot.

## Attaining the bound

Fix integer $1<k<r$. Consider two curves on $[1,r]$,
$F(t)=\min(t,k)$ and $R(t)=a+bt$. Extend both to zero by a straight line from $(1,C(1))$ to the origin.

To attain $B_r(k)$ use $x=k$, the maximizing $z$ above, and $y=(1+rz)/(1+z)$. Let $K$ be supported on $1,k$ with mean $y$. Take $R$ through $(y,y)$ and $(r,k)$. Then $a=y(r-k)/(r-y)$ and $b=(k-y)/(r-y)$. The endpoint factor is one, since $F$ minimizes both endpoints. Both plans have weighted cost $y$. The denominator $\mathbb E\min(F(K),R(K))$ uses $F(1)$ and $R(k)$, so it equals $H(y)$. The bound on $M$ is exact for this law and $f=y$. Thus the weighted lower bound achieves $1/(1-B_r(k))$.

For $B_r(r/k)$ perform the preceding construction at the real pivot $r/k$ and map every curve $C$ to
$C'(t)=(kt/r)C(r/t)$ for $1\le t\le r$. The first curve becomes $\min(t,k)$ and the second remains affine with nonnegative coefficients. Each transformed coordinate has the same ratios as its original coordinate. The lower bound uses only the images of the prices $1,r/k$, which are $r,k$, both integers. The endpoint factor remains one.

### Realization by rooted searches

Use $k$ hard sources and all $r$ targets on the paths

~~~text
sᵢ → x → a₀ → p → q → c → b₀ → tⱼ
     ↓                     ↑    ↑
  K leaves            L leaves  M private leaves per target
~~~

Here $K,L,M$ are leaf counts. To obtain exactly $r$ sources add $r-k$ sources with separate six-edge paths into $b_0$. Every source demands every target.

Deleting the edge $p\to q$ disconnects every hard source from every target. Until one of the two cursors crosses it, their visited sets are disjoint and neither can arrive or exhaust. Thus every hard source crosses forward or every target crosses in reverse. The argument works for every adjacency order.

In the first case, breadth-first order forces the $k$ hard roots to read the $K$ leaf edges at $x$ and all $K$ empty ends before crossing. This costs at least $2K\min(t,k)$. In the second case every target has paid $2M$ private events, plus the same $2L$ shared events per root for the leaves at $b_0$. This costs at least $2rM+2Lt$. Conversely finishing all searches in just the indicated direction pays the corresponding expression plus $O_r(1)$, uniformly in $t$. All remaining edges and ends in that direction are on paths of bounded length or at the roots. In particular the forward searches cannot enter the incoming leaves and the reverse searches cannot enter the outgoing leaves.

Take $K\to\infty$, $M=\lfloor Ka/r\rfloor$ and $L=\lfloor Kb\rfloor$ for the desired affine coefficients. After division by $2K$, the two lower bounds and two feasible upper bounds converge to $F$ and $R$. This squeezes every cap optimum and the weighted optimum between the corresponding limits. The forward plan gives endpoint factor tending to one. This proves sharpness on actual trees.

## Growth with r

For $1<x<r$, set $D=B_r(x)/(1-B_r(x))$. Then

$$
\frac1D=\frac{2}{x-1}+\frac{x}{r-x}
      +2\sqrt{\frac{1+1/(x-1)+x/(r-x)}{x-1}}
 \ \ge\ \frac{x}{r}+\frac2{\sqrt{x}}\ \ge\ 3r^{-1/3}.
$$

For integer $x$ nearest to $r^{2/3}$ the displayed expression is $(3+o(1))r^{-1/3}$. The ratio is one plus the largest $D$.

## Scope and related work

The cap objectives are the partial sums used in [Goel and Meyerson's approximate majorization framework](https://web.stanford.edu/~ashishg/papers/simultaneous.pdf#page=3). [Han, Jerrett and Anshelevich](https://arxiv.org/abs/2212.03467) study simultaneous top-$k$ approximation in facility location. [Gupta, Moondra and Singh](https://arxiv.org/abs/2311.03230) study portfolios from which a solution can be chosen for a known objective. See also [the earlier discussion of simultaneous network design, randomized criteria and submodular cuts](../crj-price-uncertainty-01/PRECEDENTS.md).

The quantity here compares two **optimal expected ratios for the same feasible set**, before learning the objective. The construction shows why good endpoint performance can leave a substantial gap on actual reachability certificates. This does not bound the cost of choosing a portfolio after seeing prices, the expected worst objective of a realized plan, or the competitive ratio of an online traversal.

[Finite checks](bounds/README.md) · [A minimal-width strict example](tree/README.md)
