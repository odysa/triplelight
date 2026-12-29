# Relative error needs many plans across many scales

Fix integers $K\ge1$ and $m\ge2$. We construct instances of width at most $13m\,1024^{K-1}$ with $1<V<2$ and
$$
 \frac{V_s}{V}>1+\frac{10^{-7}}{Km^2}
 \qquad\text{whenever }1\le s\le K(m-1)/2. \tag{1}
$$
The instances can be positive trees, negative trees or complete-product positive DAGs of [the transfer lemma](GRAPHS.md).

**Idea.** Use a single ordered split through $K$ scales of $m$ switches. Each interior split bends the cost at one grid position. A common weighted sum of cap costs ties all these rows. Independent two-switch groups adjust the cap minima so the uniform split law is optimal. Changing these groups costs a measured penalty under the same weights. Once they are reset, a missing split leaves a visible second difference. The shared reverse resources make a scale insensitive to smaller grids without replicating all its roots at every switch.

## Primary choices

For scale $a=0,\ldots,K-1$ put $A=32^a$, $X=2m\,1024^a$ and $u=X/(2m)$, with the local scale understood. Give the grid caps $k_i=X(1+i/m)$, $0\le i\le m$, weight $1/[A(m+1)]$ each. Write $\mu$ for the sum of these unnormalized weights over all scales. For a local cap argument $k$ put
$$
 z=\min(k/X,1),\qquad x=\min(1,\max(0,k/X-1)).
$$
The bound
$$
 M=A\sum_k\mu(k)z\ \le\ 1+3\sum_{i\ge1}32^{-i}<1.1 \tag{2}
$$
uses $z\le2/1024^i$ on a grid $i$ scales smaller. Higher grids have $z=1$.

Use the uniform law on $0,1/m,\ldots,1$ plus additional mass $\lambda=\sum_{b>a}32^{a-b}$ at 1, divided by $1+\lambda$. Denote expectation by $\mathbb E_*$. Define
$$
 y=\mathbb E_*x,\quad \phi_i=\mathbb E_*\min(x,i/m),\quad
 d_i=\phi_i-\phi_{i-1}\quad(1\le i\le m),\qquad d_{m+1}=0.
$$
Here $1/2\le y\le33/64$ because $\lambda\le1/31$. We have $\phi_m=y$ and $1/m\ge d_1\ge\cdots\ge d_m\ge0$ by concavity.

Order the scales from largest to smallest, with $m$ positions on each. A split $J\in\{0,\ldots,Km\}$ chooses the first $J$ positions forward and the rest reverse. For $j$ forward positions on the local scale, define its primary cost
$$
 P_j(k)=A\min(k/X,1+j/m)
 +\frac{A}{u}\sum_{i=1}^m(d_i-d_{i+1})
                  \min\big(k,X/2+u(i-j)_+\big). \tag{3}
$$

These are actual auxiliary charges. Use $X$ mandatory forward roots, $2u$ additional forward roots per switch and one resource of coefficient $A/X$ shared by them all. Use $X/2$ mandatory reverse roots and $u$ reverse roots per switch. Resource $i$ of coefficient $A(d_i-d_{i+1})/u$ belongs to the mandatory reverse roots and the first $i$ reverse groups. Only groups after $j$ are selected on that side. Thus the selected owner count is $X/2+u(i-j)_+$. All these reverse owner sets are nested. The mandatory roots are enforced below.

Set $H=(A d_1/u)\min(k,X/2)$. Three ranges give the minimum.

* For $k\le X/2$ all rows equal $Az+H$.
* For $X/2\le k\le X$ the minimum is $Az+H$ at $j=m$. The excess of any row is bounded by $(A d_1/u)(k-X/2)\le2A(z-1/2)\le Az$.
* For $k\ge X$ the sum of $(d_i-d_{i+1})(i-j)_+$ telescopes to $y-\phi_j$. Thus $P_j=A(1+\min(x,j/m)+y-\phi_j)+H$. As a function of $t$, $\min(x,t)-\mathbb E_*\min(x,t)$ increases weakly up to $x$ and decreases thereafter. An endpoint minimizes it. The best endpoint is $m$ if $x\le y$ and 0 if $x\ge y$. The excess of every row is at most $A$ because $\min(x,j/m)+y-\phi_j-\min(x,y)\le1$.

Consequently the floor of the primary rows is
$$
 p=Az+H+A\min(x,y),\qquad Az\le p\le3Az .
$$
The bound uses $d_1/u\le 2/X$, and $p$ is concave since $z+\min(x,y)=\min(k/X,1+y)$. Descending scale order achieves every local minimum at once for a given cap. At most one scale has $X<k<2X$. Larger scales may use $j=m$ and smaller ones $j=0$.

Under $\mu$, the costs of all local rows tie. Lower grids see $k<X/2$ and no switch dependence. The law of $x$ on the local and higher grids after conditioning is exactly the law defining $\phi_j$. Let $F$ denote the local average $P_j$ induced by a uniform global split $J$. Then $0\le F-p\le Az$. Each internal $j$ is realized by exactly one global split.

## Adjusting the cap minima

Fix $v=501/500$ and define
$$
 G=1000p,\qquad g=(F+G)/v-p,\qquad h=g-G/2=F/v+(1000/v-501)p .
$$
The difference $G-g=((v-1)1001p-(F-p))/v$ is between $Az$ and $6Az$ at positive caps, with the latter strict. The function $h$ is nonnegative, nondecreasing and concave, vanishes at zero and is constant beyond $2X$. On $[X,2X]$ its slopes lie in $[0,500A/X]$ by (3) and the formula for $p$. Its slope drop at $Y=X(1+y)$ is at least $497A/X$ since $1000/v-501>497$.

Construct two nondecreasing concave curves that meet at $Y$.

* Let $L$ equal $h$ through $Y$, then continue along its left tangent to $2X$ and stay flat.
* Let $R$ equal $h$ from $Y$ onward. Extend its right tangent back to $X$. For $k<X$ put $R(k)=h(k)+(R(X)-h(X))k/X$.

These are majorants of $h$ by concavity. At $X$ the left slope of $R$ is at least that of $h$ there and dominates the following slope. Both vanish at zero. The slope bound above $X$ and the linear correction below $X$ give $0\le L-h,R-h\le500Az$. Their pointwise minimum is $h$.

Add a separate ordered two-position system on each scale. The forward group profiles are $(G/2,R)$ and the reverse profiles $(L,G/2)$. All four use disjoint groups of $2X$ roots, using the [integer cap decomposition](GRAPHS.md) even if $Y$ is nonintegral. The split costs are
$$
 G,\quad G/2+L,\quad G/2+R .
$$
Their minimum is $g$. Their differences from $G$ have absolute value at most $500Az$.

Either alternative to $G$ costs more than $G$ under $\mu$ by at least 40. Indeed its excess over $g$ on the local grid is at least $497A(x-y)_+$ or $497A(y-x)_+$ by the slope drop. The uniform grid including endpoints averages a convex function to at least its integral, by the trapezoidal bound followed by increasing the endpoint weight. At $y=1/2$ either mean positive part is at least $1/8$. Moving $y$ by at most $1/64$ reduces it by at most that much. The excess over $g$ elsewhere is nonnegative. The total price of $G-g$ is below $6M$ by (2). Thus the penalty exceeds $497(1/8-1/64)-6.6>40$.

## Demands and ideal optimum

Use all ordered cross-group demands for the primary switches, and separate ordered demands for each secondary system. Add one extra source demanding every mandatory reverse root and one extra target demanded by every mandatory forward root. Each extra endpoint has private coefficient $10^5\sum_a 32^a$. A cover containing either extra endpoint is dominated by an ordinary split with mandatory roots and the reference secondary choices $G$. Indeed that choice costs at most $\sum_a(4+3000)32^a$ at every cap. All other covers contain every mandatory root and project to splits. No projection increases support. The pair of extra endpoints is undemanded.

The floor is $b=\sum_a(p+g)$, summing the local quantities. The reference lottery uses uniform $J$ and all $G$. Its expectation equals $\sum_a(F+G)=v b$ at every cap. Each reference row minimizes the $\mu$-weighted cost by the ties and penalties. In particular every lottery has weighted cost at least $v\sum_k\mu(k)b_k$, so some cap ratio is at least $v$. Thus the ideal optimum is exactly $v$. Put
$$
 B=\sum_k\mu(k)b_k<3400 K
$$
using $p+g\le1001p$, $p\le3Az$ and (2).

## Missing splits force excess cost

Consider any law on canonical rows with factor $v+\delta$, and let $Z(k)$ be its expected cost minus $vb_k$. Let $\alpha_a$ be the probability that its secondary choice on scale $a$ differs from $G$. The penalty and $Z\le\delta b$ give
$$
 40\sum_a\alpha_a\le\sum_k\mu(k)Z(k)\le\delta B,\qquad
 \sum_k\mu(k)|Z(k)|\le2\delta B.
$$
The second inequality uses the nonnegative weighted mean. Reset all secondary choices to $G$, keeping the same primary splits. The resulting residual $Z^0$ has
$$
 \sum_k\mu(k)|Z^0(k)|
 \le (2+550/40)\delta B\le54000\delta K, \tag{4}
$$
since a reset on one scale costs at most $500M$ in weighted absolute change.

Now $Z^0$ is the difference of the actual and uniform primary averages. On the chosen scale's grid the only primary row with an interior kink at $i$ is $P_i$. Other scales contribute affine functions there. For a missing global split with local $j=i$, $1\le i<m$, the second difference is
$$
 Z^0(k_{i-1})-2Z^0(k_i)+Z^0(k_{i+1})=\frac{A}{m(Km+1)} .
$$
This uses the lost term $A\min(x,i/m)$ of weight $1/(Km+1)$. There are $K(m-1)$ distinct internal splits. Summing absolute second differences for missing splits gives weight at most four to any one absolute grid value. For $s\le K(m-1)/2$,
$$
 \sum_k\mu(k)|Z^0(k)|
 \ge\frac{K(m-1)-s}{4m(m+1)(Km+1)}
 \ge\frac1{36m^2}.
$$
The last inequality uses $Km+1\le K(m+1)$ and $36m(m-1)\ge8(m+1)^2$ for $m\ge2$. Together with (4) this forces $\delta>1/(2\cdot10^6Km^2)$.

## Width and finite graphs

The root counts are $6X$ forward and $5X$ reverse per scale, plus one per role globally. The actual width is $r_0=1+6\sum_a X_a\le13m\,1024^{K-1}$ by geometric summation. Every resource owner family is laminar. The sum of resource coefficients is $O(\sum_a 32^a)$ including both expensive endpoints. This uses the telescoping reverse coefficients and the fact that a full secondary group's coefficient sum is its cap-one cost. The final floor is at least $\sum_a32^a$. Thus normalized $b_{r_0}=\Omega(1)$.

The ideal relative gap is greater than $1/(4\cdot10^6Km^2)$ since $v<2$. As $Km^2\le r_0^2$, the [transfer](GRAPHS.md) with a sufficiently large absolute scale constant preserves (1) and $1<V<2$. It uses $O(r_0^4)$ vertices on the trees or $O(r_0^5)$ on the complete-product DAG.

## Choosing the parameters

For the width bound $r$ and $0<\eta\le1$, put $x=r\sqrt\eta$, $B_0=1+\log^+x$, $d=10^{-4}$ and $e=10^{-10}$. These small constants keep slack in (1).

* If $x\le1$, take $K=1$ and $m=\lfloor dr\rfloor$ when $dr\ge2$. Then the width fits and $Km^2\eta\le d^2<10^{-7}$. More than $(m-1)/2$ plans are necessary, giving order at least $r$. If $dr<2$, one plan gives the lower order on this bounded range.
* If $x\ge1$ and $\eta\le e$, choose $K=\lceil e\min(B_0,1/\eta)\rceil$, $m=\lfloor d/\sqrt{K\eta}\rfloor$. Now $K\eta\le2e<d^2/4$, $m\ge2$ and $Km^2\eta\le d^2<10^{-7}$. Since $2e\log1024\le1$, the width is at most $13d\sqrt{\exp(1)x}/\sqrt\eta\le r$. The necessary support is $\Omega(Km)=\Omega(\min\{1/\eta,\sqrt{B_0/\eta}\})$. Here $x^2\ge B_0$, so $r$ is no smaller than the square-root term.
* For $\eta>e$ the target is at most $1/e$ and the one-plan lower bound suffices.

This matches the [upper order](UPPER.md) uniformly. [The profile verifier](profiles.py) checks the piecewise-linear identities at their breakpoints.
