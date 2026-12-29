# Why a fixed additive tolerance needs growing support

For integers $m\ge2$ and $X\ge10^4$ divisible by $m$, write $L=\sqrt X$. At width $5X$, the [graph constructions](GRAPHS.md) give
$$
 V_s-V>\frac{L}{10^5 m^2}\qquad (1\le s\le(m-1)/2). \tag{1}
$$
The optimum grows as $\Theta(L)$. A loss small relative to $V$ can therefore be significant on the additive scale. The construction puts the varying bends at high multiplicities and pays for each switch with one reverse root at cap one.

## Indexed profiles and a further choice

In the auxiliary game use $t=k/X$, $p=1/X$, and the grid $x_i=1+i/m$ for $0\le i\le m$. All grid points denote actual integer caps $Xx_i$. Let $\nu$ be the uniform law on the grid and use the unnormalized weights $\mu=\nu+L\delta_p$, where the atom is at cap one. For $t\ge p$ define
$$
 \begin{aligned}
 F_j(t)&=10\min(t,1)+4\min(t,2)+\min(t,x_j),\\
 d_i&=\frac{m-i+1}{m(m+1)(L+1)}\quad(1\le i\le m),\\
 a_j&=\sum_{i>j}d_i,\qquad A_j(t)=F_j(t)+a_j\quad(0\le j\le m).
 \end{aligned}
$$
Extend the indexed rows linearly to zero on $[0,p]$. We have $a_0=1/[2(L+1)]$. Advancing from $i-1$ to $i$ raises the $\nu$-mean of $F$ by $(L+1)d_i$ and leaves $F(p)$ unchanged. The drop in the constant term cancels that gain under $\mu$. Evaluating $A_m$ gives the common weighted cost $J=17.5+15/L$.

Let $\bar A$ be the uniform average of the indexed rows and $Q=L/10$. Add the row
$$
 B(t)=\bar A(t)/Q \quad(t\ge1),\qquad B(p)=(J-\mathbb E_\nu B)/L .
$$
Interpolate affinely on $[p,1]$ and from $(0,0)$ to $(p,B(p))$. This row ties under $\mu$ as well. The curve $H(t)=B(t)-a_0$ for $t\ge p$, extended linearly to zero at the origin, is nonnegative, nondecreasing and concave. Indeed $15\le A_j(t)<21$ on $t\ge1$, so $15/L<B(p)<18/L$ and $150/L\le B(1)<151/L$. The slope on $[p,1]$ is between $132/L$ and $137/L$. The slope of $H$ to its left is greater than $14L$, and the slopes on its right are between zero and $50/L$ and nonincreasing. All curves are flat for $t\ge2$.

## Optimal law

The floor $b$ equals $B$ on $[1,\infty)$ because $B(t)<210/L$ there. At $p$ the floor is $A_m(p)=15/L^2$. The tie under $\mu$ certifies the lower bound
$$
 v=\frac{J}{\mathbb E_\nu B+15/L}.
$$
We have $L/14<v<Q$. The first inequality follows from $J\ge17.5$ and the denominator below $225/L$. For the second use $J=\mathbb E_\nu\bar A+L\bar A(p)$ with $\bar A(p)<0.65/L<Q\cdot15/L^2$.

Choose the uniform indexed law with probability $(v-1)/(Q-1)$ and $B$ otherwise. The expectation equals $vb$ for $t\ge1$, and therefore also at $p$ by the common weighted cost. Between $p$ and 1 the expectation is affine while the minimum $b$ of the concave curves is concave. Thus the ratio is at most $v$ there too. This proves that the ideal optimum is $v$.

## Cost of an absent bend

For any lottery on these rows with factor $v+\sigma$ let $Z$ be its expected curve minus $vb$ and $p_B$ its mass on $B$. Since $\sum\mu Z=0$ and $Z\le\sigma b$,
$$
 \sum\mu |Z|\le2\sigma(\mathbb E_\nu B+15/L)\le450\sigma/L.
$$
If row $A_i$ is missing with $1\le i<m$, the only indexed row that bends at $x_i$ is absent. The centered difference of $\bar A$ there is $-1/[m(m+1)]$. Thus
$$
 Z(x_{i-1})-2Z(x_i)+Z(x_{i+1})
 =\frac{v-p_B}{Qm(m+1)}\ge\frac1{2m(m+1)}
$$
because $(L/14-1)/Q>1/2$ for $L\ge100$. With $s\le(m-1)/2$, at least $(m-1)/2$ internal rows are missing. Summing their differences charges any one absolute grid value at most four times. Including its grid weight gives
$$
 \sum\mu |Z|\ge\frac{m-1}{16m(m+1)^2}\ge\frac1{72m^2}.
$$
Consequently $\sigma>L/(40000m^2)$.

## Realization and sizes

Use the [ordered demands](GRAPHS.md) on positions $0,\ldots,m$.

* Forward group zero has three cohorts of $X,2X,X$ roots. They own resources of coefficients $10/X,4/X,1/X$, respectively. The third resource is also owned by every later forward group, each with $X/m$ roots. Buying forward groups zero through $j$ gives exactly $F_j(k/X)$.
* Reverse group zero has $2X$ roots implementing $H(k/X)$ by the cap decomposition. Each later reverse group has one root with private coefficient $d_i$.

The all-reverse split pays $H+a_0=B$. The other splits pay $A_j$. The resources are laminar and every cover contains a split. The last source group and target group zero are undemanded across each other. Width is $5X$, since the reverse side has $2X+m$ roots. The sum of the resource coefficients is $15/X+B(p)=O(1/L)$ while the final floor $B(2)$ is at least $150/L$. The normalized final floor is therefore bounded below by a positive absolute constant.

For the gap $g=L/(40000m^2)$ we have $g/(v+g+1)=\Omega(1/m^2)$. The [finite transfer](GRAPHS.md) with exponent two in its size bound gives (1) on trees of $O((5X)^4)$ vertices and complete-product DAGs of $O((5X)^5)$ vertices. The transferred optimum remains of order $L$.

## Choosing the parameters

For $r\ge1$ and $\epsilon>0$ write $T=\min(r,r^{1/4}/\sqrt\epsilon)$. If $T\ge10^5$, choose $m=\lfloor T/1000\rfloor$ and let $X$ be the largest multiple of $m$ at most $r/5$. Then $X\ge r/10\ge10^4$. The gap in (1) exceeds $\epsilon$ since
$$
 \frac L{10^5m^2}\ \ge\ \frac{10}{\sqrt{10}}\frac{\sqrt r}{T^2}\ \ge\ \sqrt{10}\,\epsilon.
$$
Thus support $\Omega(T)$ is necessary. For $T<10^5$ one plan gives a uniform constant times $\max(1,T)$ as a lower bound. This proves the matching [additive order](UPPER.md). The proof permits nonsquare $X$. [The verifier](profiles.py) takes square $X$ so it can check ties, concavity and missing bends using rational arithmetic alone.
