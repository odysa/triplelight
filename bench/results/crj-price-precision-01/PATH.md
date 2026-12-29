# A matching on an oriented path suffices

In the [rooted game](README.md), for every fixed $d\ge2$ these orders hold on **one simple path with oriented edges and a perfect matching of negative requests between role roots**. The optimal mean is unique.

| Change to a private path | Denominator of the unique optimal mean $q$ | Minimum equal slots $D$ |
|---|---:|---:|
| No change | $1$ | $\Theta_d(B^{d-1})$ |
| One subdivision | $\Theta_d(B)$ | $\Theta_d(B^d)$ |
| Selected longer extensions for fixed $0<\rho<1$ | $\Theta_d(B^\rho)$ | $\Theta_d(q B^{d-1})$ |

Here $B$ counts both directions and all alternatives of every complete rooted stream, including list ends. Each order holds for sufficiently large admissible parameters. A connected graph of maximum undirected degree one has at most two vertices, so degree two is minimal for an unbounded connected family. The path has both arc orientations. All switch entries are even. This construction places no requirement of primitivity on them.

## Realizing both sides of a trade by a matching

For a strictly decreasing sequence $x_1>\cdots>x_d\ge3$ of odd integers, take a directed path on $(x_1+1)/2$ vertices and start search $i$ at position $(x_1-x_i)/2$ from its first vertex, counting from zero in traversal order. It delivers $x_i$ distinct oriented cells. Earlier searches pass through later same-role seeds. The cell sets are nested, so cap $k$ on any subset costs the sum of its $k$ largest lengths, padding by zeros. Write $P_k(x)$ for this cost on the whole sequence. Reverse all arcs for a reverse-search component.

Take two such sequences $x,y$ and write $x^-,y^-$ for the sequences with the first entry deleted. Use four components in this order

~~~text
forward x     reverse x^-     forward y^-     reverse y
~~~

In each component use its own vertices, with search starting positions measured from the left. Match the first roots of the two full paths to each other. For every $i=2,\ldots,d$, match the two copies of length $x_i$ to one another and do the same for $y_i$. This uses $2d-1$ requests. Join consecutive components at adjacent ends, including between blocks, by one edge from the reverse component to the forward one. The links change no searched list. The graph is an oriented simple path. The two search directions reach disjoint regions, so each pair requires exhaustion of at least one endpoint under both proof rules.

Trim to exactly one endpoint per pair. If the first pair buys $x_1$, regrouping each length into its forward copy can only lower every cap. Indeed splitting a nested family across two copies costs the sum of the top $k$ lengths of each part, at least the top $k$ of their union. If the first pair buys $y_1$, regroup into reverse copies instead. Thus the two relevant cap vectors are
$$
F_k=P_k(x)+P_k(y^-),\qquad R_k=P_k(y)+P_k(x^-).
$$
Splitting a family across two nonempty copies increases cap one strictly, since the sum of two positive maxima exceeds their maximum. This excludes splits under any price positive on every effective cap. The central pair fixes one family on its full path. All remaining lengths of the other family must stay together on either copy. For the distinct vectors used below, each minimizing vector has exactly two representatives in this block. A superfluous purchase would strictly increase deliveries. The complete-stream budget of this block is $F_d+R_d$.

To synthesize the paths, put $F_0=R_0=0$, $x_{d+1}=y_{d+1}=0$ and compute backward
$$
x_j=F_j-F_{j-1}-y_{j+1},\qquad
y_j=R_j-R_{j-1}-x_{j+1}.
$$
It suffices to verify that the resulting sequences are strictly decreasing, odd and at least three. This extra feasibility test matters. Merely nesting the original matched paths need not preserve floors. With forward lengths $(9,3)$ and reverse lengths $(7,5)$ matched by index, choosing reverse then forward buys 10 deliveries instead of 12 on either full side.

Add two single-pair blocks on alternating forward and reverse paths with lengths $(3+2J,2t+7)$ and $(3,5)$ where $0\le J\le t+1$. These are the guards. Both strictly favor forward on every cap. Changing $J$ from zero to one subdivides exactly one forward edge and adds two to each floor and the budget. The resulting path has maximum cell multiplicity $d$. All $d$ distinct caps use weight one in the supporting price. All paths include a terminal list end.

For each tied block choose one representative per vector. Every binary combination is feasible. By [price equality and threshold coupling](README.md#prices-and-equality), once the reverse marginals $\alpha$ are verified, $D=D(y)=\operatorname{lcm}_i\operatorname{den}(\alpha_i)$. This optimizes over couplings. For arithmetic estimates we repeatedly use that the gcd of $at+b$ and $ct+e$ divides $ae-bc$. Distinct affine roots therefore allow only bounded cancellation.

## Two caps

Take $t\equiv25\bmod26$ positive. Use two main blocks, hence eight requests including the guards.

| Block | $F$ | $R$ | $x$ | $y$ |
|---|---|---|---|---|
| Trade | $(48t-2,75t+4)$ | $(54t-2,69t+4)$ | $(33t-8,27t+6)$ | $(27t-8,15t+6)$ |
| Fixed | $(44,65)$ | $(56,59)$ | $(41,21)$ | $(35,3)$ |

Both sequences in each row satisfy the path conditions. For fixed $d=2$, both the vertex count and $B$ are linear in $t$ up to fixed factors. The trade ties in price. The fixed block favors forward in price but reverse on deliveries. The total budget is $146t+150+2J$, the floors are $b=(48,69)(t+1)+2J(1,1)$ and the all-forward origin is $b+(0,6(t+1))$. The price bound and the unique reverse marginal on the trade are
$$
Q=117(t+1)+4J,\qquad v=1+\frac{6(t+1)}Q,\qquad
\alpha=\frac{(t+1)(48(t+1)+2J)}{tQ}.
$$
Indeed the switch is $(6t,-6t)$ and its mean increment makes both coordinates equal to $vb$. The marginal is positive and smaller than $(t+1)/(2t)<1$. At $J=0$, $v=41/39$ gives an integral mean since $13\mid t+1$ and both floor coefficients are divisible by three. The marginal $16(t+1)/(39t)$ has denominator $t$ if $3\mid t+1$, and $3t$ otherwise. At $J=1$, neither numerator factor shares a root with either denominator factor. Thus $D=\Theta(t^2)$ and $q=\Theta(t)$ by applying the same bounded-gcd test to $v b_1$.

For interpolation take $520\mid u$, $t=uJ-1$, $W=117u+4$ and $A=48u+2$. Then $\alpha=(t+1)A/(tW)$ and $vb_1=JA+6uJA/W$. Exclude $J=0$ modulo odd primes dividing $W$ and $uJ=1$ modulo odd primes dividing $A$. These primes exceed five and do not divide $u$. Since $v_2(W)=2$, $\gcd(W,J)\le4$, $\gcd(A,t)=1$, $\gcd(W,u)\le4$ and $\gcd(W,A)$ divides 42. Consequently $q=\Theta(u)$ and $D=\Theta(tu)$. The counting argument below supplies such a $J$.

## At least three caps

Put $m=d-1$, $\lambda=4d$, $l_j=(4d+1)\lambda^{d-j}$, $a_j=\sum_{i\le j}l_i$, $T=\sum_j a_j$, $M=2T+1$, $K=mM$ and $z_i=d a_i-\sum_{j=1}^m a_j$. The $z_i$ are even and $T$ is odd. We have $0<m z_i<T$. In fact $z_1\ge l_1(1-m/(\lambda-1))>0$. Writing $G=\sum_{j\le m}(a_m-a_j)$, we have $G\le l_1\lambda/(\lambda-1)^2$ by the geometric series for $\sum_{j\ge1}j/\lambda^j$. Thus $T-m z_m=a_d-dG>0$.

Use even $t\ge4d^2$. Take $r_i=i+1$ for $i<m$ and $r_m=m^2+1$. Write $s_i=2(t+r_i)$, $S=\sum_i s_i=2mt+m(3m+1)$. Let $e$ denote all ones, $u'=\sum_{j\le m}e_j$ and $e_j$ the coordinate vectors. There are $m$ main blocks and $m(2d-1)+2$ requests. Set
$$
c_i=M(t+1)a-6\mathbf 1_{i=1}e,\qquad
F_i=c_i+dT s_i e_d,\qquad R_i=c_i+T s_i(e_i+u').
$$
Here $i$ indexes blocks. To check realizability take consecutive coordinate increments on each side. Every increment before the last is even and the last is odd. With $L=M(t+1)$, increment $j$ lies between $L l_j/2$ and $3L l_j/2$. Indeed the perturbation has absolute value at most $6+dT(5t/2)$, less than $L(4d+1)/2$. Each increment therefore exceeds either next increment by a factor of at least $\lambda/3\ge4$. Backward substitution starts at the odd last increments. It leaves positive odd lengths at most the corresponding increments and strictly larger than either next length. In particular the arrays satisfy the path conditions. Both $B$ and the number of vertices are $\Theta_d(t)$.

Every trade ties in price. Reverse increases the first $m$ costs and decreases the final cost. Add the forward guards. The floors, forward origin and price bound are
$$
b=K(t+1)a+2Je,\qquad o=b+dTS e_d,\qquad
Q=KT(t+1)+2dJ,\qquad v=1+\frac{dTS}{Q}.
$$
The necessary reverse marginals are
$$
\alpha_i=\frac{S[K(t+1)z_i+2J]}{s_i Q}.
$$
To verify the mean equation apply $x\mapsto d x_i-\sum_{j\le m}x_j$ to the switches $T s_j(e_j+u'-de_d)$. Only switch $i$ survives, with value $dT s_i$. These functionals together with coordinate sum give full rank. To check strict interiority over **all** guards, write $c=(3m+1)/2$. The ratio $S/s_i=m(t+c)/(t+r_i)$ is at most $m+3m(m-1)/(8d^2)<m+3/8$. The other factor in $\alpha_i$ is a convex combination of $z_i/T$ and $1/d$. The geometric estimates above give
$$
 T/z_m-m=\frac{a_d-dG}{a_m+G}\ge\frac{85}{144}
$$
using $a_d\ge l_1$, $a_m/l_1\le12/11$, $G/l_1\le12/121$ and $dG/l_1\le36/121$. Hence $0<\alpha_i<1$.

At $J=0$, the optimal mean is $b+dSa$, integral, and $\alpha_i=S z_i/(T s_i)$. The roots of the $s_i$ are distinct and the root $-(3m+1)/2$ of $S$ is between $-r_m$ and $-m$. Hence the joint denominator is $\Theta_d(t^m)$. At $J=1$ the new affine factor $Q$ and every $K(t+1)z_i+2$ have roots strictly between $-2$ and $-1$. They do not coincide with one another across numerator and denominator since $d z_i\ne T$ by parity. Also $d a_1\ne T$. Thus $q=\Theta_d(t)$ from $v b_1$, and $D=\Theta_d(t^{m+1})$. The minimum support remains $d$ for all sufficiently large $t$ even if $J$ varies with $t$, by [the uniform argument](GUARDS.md).

## Interpolation at three or more caps

Take odd $u,J$, put $t=uJ-1$, $W=KTu+2d$, $A_i=K z_i u+2$. Then
$$
\alpha_i=\frac{S A_i}{s_i W},\qquad
vb=b+\frac{dTS}{W}(Kua+2e).
$$
Choose $u$ on a fixed progression by the Chinese remainder theorem. Require $u\equiv1\bmod 2^h$ where $h$ exceeds the two-adic valuations of $KT+2d$ and all $Kz_i+2$. For each odd prime $p\le d+1$, require $u\equiv0\bmod p^{1+v_p(2d)}$. Thus all these small-prime valuations of $W,A_i$ are bounded.

At each larger prime dividing $W$, forbid $S=2m(uJ-1)+m(3m+1)=0$ modulo that prime. At each larger prime dividing $A_i$, forbid $s_i=2(uJ+r_i-1)=0$ there. Such primes never divide $u$ and exceed $m$. Each condition excludes one residue because the linear coefficient is nonzero modulo the prime. At most $d$ residues are excluded per prime. This bounds $\gcd(W,S)$ and $\gcd(A_i,s_i)$ by constants. Also $\gcd(A_i,W)$ and $\gcd(Kua_1+2,W)$ are bounded because $d z_i,d a_1$ differ from $T$. The $\gcd(S,s_i)$ and pairwise $\gcd(s_i,s_j)$ for $i\ne j$ are bounded by the offset choices. Hence $q=\Theta_d(u)$ and each marginal denominator loses only a bounded factor of $s_iW$. The joint denominator is $\Theta_d(t^m u)$ since $\operatorname{lcm}_i(s_iW)=W\operatorname{lcm}_i(s_i)$ and $m$ is fixed. If the individual denominators lose factors $c_i$, their least common multiple loses at most $\prod_i c_i$. No coprimality between $W$ and the $s_i$ is required.

For either construction, fix $0<\rho<1$ and $\theta=(1-\rho)/\rho$. Seek $J$ in $[u^\theta,2u^\theta]$. Where odd $J$ is required substitute $J=2x+1$. For $s$ distinct primes exceeding $d+1$ and at most $d$ exclusions at each, inclusion-exclusion and the Chinese remainder theorem give at least
$$
N\left(\frac{2}{d+2}\right)^s-(1+d)^s
$$
survivors among $N=\Theta(u^\theta)$ consecutive candidates. Each combined residue class contributes a counting error of at most one. Expanding the exclusion product gives at most $(1+d)^s$ such errors. The product of primes divides $WA$ or $W\prod_i A_i$, polynomially bounded in $u$ for fixed $d$. As it is at least $s!$, we have $s=o(\log u)$, so survivors exist for every sufficiently large admissible $u$. Then $J=o(t)$ and $u=\Theta(t^\rho)$. For an upper budget $L$ and $B\le C_d(t+1)$, choose the largest progression member $u\le (L/(2C_d))^\rho$. Then $t+1\le2u^{1/\rho}$ and $B=\Theta_d(L)$ with $B\le L$. A similar choice of $t$ on its progression covers $J=0,1$.

The [guard analysis](GUARDS.md) explains why selecting the extensions matters. The [finite witnesses](path.json) include the physical path at $t=77$ and one intermediate exponent per dimension through ten.
