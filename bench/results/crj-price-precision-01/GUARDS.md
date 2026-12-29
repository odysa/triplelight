# What holds for every guard extension?

Consider [the path family](PATH.md) with the notation there. Keep $d$ fixed, take admissible $t$, and let $J$ be any integer in $[0,t+1]$.

For all sufficiently large $t$ the minimum support is exactly $d$ for every allowed $J$. The shortest table can vary in size by a power of $B$.

## The minimum support stays at $d$

Take $m=d-1$ and $c=(3m+1)/2$. The path calculation gives strictly interior marginals for the full range. If $d=2$ both corners are necessary. Now let $d\ge3$. Suppose at most $m$ corners suffice for infinitely many $t$. Finitely many subsets of the Boolean cube are available. On a subsequence the marginal vector lies in the same rational hyperplane $\sum_i a'_i\alpha_i=b'$ containing those corners, with nonzero normal. At least two $a'_i$ are nonzero. Otherwise the hyperplane would fix a coordinate to a bit, contradicting interiority.

Clear $Q\prod_i s_i$ in this relation. This gives
$$
P(t,J)=
S\sum_i a'_i[K(t+1)z_i+2J]\prod_{k\ne i}s_k
- b'[KT(t+1)+2dJ]\prod_i s_i .
$$
It is affine in $J$, with nonzero coefficient polynomial. To see this, evaluate the coefficient at $t=-r_i$ for a nonzero $a'_i$. The offsets are distinct and $S(-r_i)\ne0$. Thus outside finitely many $t$, the equation uniquely prescribes a rational function $J(t)$.

An integer value at infinitely many positive integers $t$ with $0\le J(t)\le t+1$ forces this rational function to be an affine polynomial $At+C$ with $A\ge0$. Polynomial division gives a rational-coefficient polynomial plus a remainder tending to zero. The growth bound on the subsequence excludes polynomial degree above one. Values of the polynomial on integer inputs have a fixed common denominator. A nonzero remainder sufficiently close to zero cannot make their sum integral. Hence the remainder vanishes identically.

Consequently $P(t,At+C)\equiv0$. Evaluating at each $t=-r_i$ for nonzero $a'_i$ forces
$$
C-Ar_i=K z_i(r_i-1)/2.
$$
The left side is nonincreasing in $r_i$. The right side strictly increases. This cannot hold at two distinct offsets. Sorting the marginal thresholds supplies the matching upper bound $m+1=d$. This argument does not need a lower bound on the table denominator. Integer guard lengths are essential to the rational-function step.

## A uniform size formula

For $d\ge3$ normalize the two integer parameters. Set
$$
h=\gcd(t+1,J),\quad u=(t+1)/h,\quad j=J/h,\quad
W=KTu+2dj,\quad A_i=Kz_i u+2j,\quad
g_i=\gcd(s_i,A_i),\quad w=W/\gcd(W,S).
$$
Uniformly over the allowed guards,
$$
q=\Theta_d(w),\qquad
D=\Theta_d\left(q\prod_{i=1}^m\frac{s_i}{g_i}\right).
$$

For the first equality, $vb-b=dTS(Kua+2je)/W$. Since $u,j$ are coprime, any common divisor of two integer linear forms in $u,j$ divides their determinant by eliminating one variable at a time. In particular $\gcd(W,Kua_1+2j)$ divides $2K(T-da_1)$, a nonzero constant. Thus $q\mid w$ with bounded loss already at the first coordinate.

For the second, $\alpha_i=S A_i/(s_iW)$. The reduced denominator divides $w s_i/g_i$, with quotient at most $\gcd(S,s_i)\gcd(W,A_i)$. Both factors are bounded by nonzero fixed determinants, using $c\ne r_i$ and $T\ne d z_i$. Taking the least common multiple loses at most the product of these bounded quotients. The common $w$ factors out. Pairwise gcds of the $s_i/g_i$ divide $2|r_i-r_j|$, so their least common multiple is within a fixed factor of the product.

**Consequence.** Even when $J$ varies adversarially,
$$
D=\Omega_d\bigl(q B^{(d-1)/2}\bigr).
$$
Set $H_i=K z_i(r_i-1)$. Because $Kz_i$ is even, $g_i\mid 2J-H_i$ by subtracting $(Kz_i/2)s_i$ from $h A_i$. For $i<k$ the product $g_i g_k$ divides
$$
(2J-H_i)s_k-(2J-H_k)s_i
=2[(H_k-H_i)t+2J(r_k-r_i)+H_k r_i-H_i r_k].
$$
This is positive and $O_d(t)$, since both $z_i$ and $(r_i-1)/r_i$ strictly increase. Multiplying all pair bounds yields $\prod_i g_i=O_d(t^{m/2})$. The first fixed exception below attains this exponent at $d=3$. The argument gives no sharpness result in larger dimensions.

## Fixed extensions

At $d\ge3$ all positive fixed guard lengths obey the following classification as $t$ increases. Constants may depend on the chosen $J$.

| Fixed $J$ | $q$ | $D$ |
|---|---|---|
| $H_i/2$ for some $i$ | $\Theta(t)$ | $\Theta(t^m)$ |
| $KT(3m-1)/(4d)$, integral only for $d=12$ | $1$ | $\Theta(t^m)$ |
| Every other fixed positive $J$ | $\Theta(t)$ | $\Theta(t^{m+1})$ |

For fixed $J>0$ the normalization $h$ is bounded. Each $g_i$ is bounded unless $2J=H_i$, and these exceptional constants are distinct. At such a constant $t+r_i\mid h g_i$ because $hA_i=Kz_i(t+r_i)$ and $s_i=2(t+r_i)$, so exactly one $g_i$ has order $t$. The multiplier $h$ matters. At $d=9$, $i=5$, $J=H_i/2$ and $t=2J+4d^2$, one gets $h=5$ and $g_i=2(t+6)/5<t$.

Likewise $w=\Theta(t)$ unless $KT(t+1)+2dJ$ and $S$ have the same root. This requires $J=KT(3m-1)/(4d)$. Since $T\equiv1\bmod 4d$ and $K\equiv3(d-1)\bmod 4d$, integrality requires $4d\mid 9d^2-21d+12$. Thus $d\mid12$, and only 12 among $3,4,6,12$ works. At $d=12$ this gives $J=2KT/3,\ S=22(t+17),\ Q=KT(t+17)$. The mean increment is $264(t+1)a+352T e$, integral. This exception cannot coincide with $H_i/2$. For $i<m$ one has $d z_i(r_i-1)/T< m<c-1$, while $d z_m/T>1$ and $r_m-1=m^2>c-1$. The strict inequality $d z_m>T$ follows from $(d+1)G>l_d$.

At two caps every fixed $J>0$ yields $q=\Theta(t)$ and $D=\Theta(t^2)$ by the nonproportional affine factor test. But varying the guard can drop a power. For $J=t-24$, $\alpha=50(t+1)/(121t+21)$, so $D=\Theta(t)$. Also $q=D/\gcd(D,6t)=\Theta(t)$.

## Why interpolation needs the exclusions

For the two-cap construction set $u=4160+8840n,\ J=(24u-407)/17,\ t=uJ-1$, for nonnegative integers $n$. Here $520\mid u$, $u\le J\le2u$ and $J=o(t)$. Thus these are in the square-root interpolation window. However
$$
t=(u-17)(24u+1)/17,\qquad
\alpha=34uJ/[(u-17)(117u+4)] .
$$
The factor $(24u+1)/17$ divides both $t$ and $48u+2$, violating the numerator exclusion. Now $17J=24(u-17)+1$, $\gcd(117u+4,J)\mid47715$, and $\gcd(117u+4,48u+2)\mid42$. Hence $D=\Theta(u^2)=\Theta(B)$, but the mean still has $q=\Theta(u)=\Theta(\sqrt B)$. This falls short of $qB$ despite the correct growth of $q$. At $u=4160$, [the independent check](path_review.json) gives $B=3552460342,\ q=17383,\ D=504124383$. The interpolation bound requires the selection conditions in [the construction](PATH.md).
