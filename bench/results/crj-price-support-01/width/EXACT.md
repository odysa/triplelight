# The zero-error boundary

Exactly $r$ plans can be necessary to attain $V$ at width $r$. The [packing LP](UPPER.md) always suffices with $r$. Here is a separate construction for necessity. It is useful because the lower bounds for positive error give only a constant multiple of $r$ as the tolerance tends to zero.

Use the [auxiliary covering game and transfer](GRAPHS.md). For every $r\ge2$ take the matching $D=\{(u_i,v_i):1\le i\le r\}$. The resources are nested or disjoint on each side. The transfer gives a connected orientation of a tree of maximum undirected degree three with every request true by a unique nonempty path. A second tree has every request false. Both require exactly $r$ plans. At $r=1$ there is one cap and one plan suffices.

## Choosing the exposed rows

Define
$$
 q=1+\frac1{8r^2},\quad a_i=q^{-i},\quad \tau=\frac1{8r},
 \qquad \mu_r=1-\tau,\quad \mu_k=\frac{\tau}{r-1}\quad(1\le k<r).
$$
The $a_i$ decrease slowly, with $1-1/(8r)\le a_i\le1$ by the tangent inequality for $(1+x)^{-r}$. For $i\ge2$ put
$$
 g_i=\Pr_{\mu}(k\ge r+1-i)-a_i\Pr_{\mu}(k\ge i),\qquad g_1=0.
$$

Give $u_i$ private coefficient $32+g_i$. Give $v_i$ private coefficient 32 except for $v_1$, which has private coefficient $100r$. On the forward prefix of owners $u_1,\ldots,u_i$ put coefficient $a_i-a_{i+1}$, using $a_{r+1}=0$ just in this decomposition. All reverse roots together own a unit resource.

A choice selecting $v_1$ costs more than selecting every forward root at every cap. Otherwise one may keep exactly one endpoint per request and $u_1$ is selected. If the chosen forward indices are $i_1<\cdots<i_j$, their shared cost is $\sum_{h\le\min(j,k)}a_{i_h}$ by telescoping the prefix coefficients. The reverse shared cost is $\min(k,r-j)$. For $i\ge2$ the sums
$$
 g_i+a_i=1-\frac{\tau(r-i)}{r-1}+\frac{\tau(i-1)a_i}{r-1}
$$
increase strictly because $(i-1)q^{-i}$ increases through $i=r$. The $g_i$ also increase there. Thus replacing $i_h$ by $h$ for all $h$ does not increase any cap, with $i_1=1$ already fixed. Every cover projects to a split of index $1\le j\le r$, with costs
$$
 C_j(k)=32r+\sum_{i=1}^{j}g_i+\sum_{i=1}^{\min(j,k)}a_i+\min(k,r-j).
$$
Here the subscript denotes the split. The definition of $g_i$ cancels the change of the $\mu$-mean on advancing from $i-1$ to $i$. Write $J=\mathbb E_\mu C_r$ for the common mean.

## Floors and the unique optimal split law

For $1\le j<r$ put
$$
 E_j(k)=\sum_{h>\max(j,k)}^r a_h-(r-j-k)_+,\quad
 U_j=\mathbb E_\mu E_j,\quad U=\max_{j<r}U_j .
$$
Subtracting the cap-$r$ difference and using the common mean gives $C_j(k)-C_r(k)=E_j(k)-U_j$. At $k=r$ one has $E_j(r)=0$. At $1\le k<r$, replacing each $a_h$ by one leaves $(r-\max(j,k))-(r-j-k)_+\ge1$, with an overestimate of at most $1/8$. Consequently $7/8\le E_j(k)\le r$, and $7\tau/8\le U_j\le1/8$. The floor is $b_k=C_r(k)$ for $k<r$ and $b_r=C_r(r)-U$.

The price gives a lower bound
$$
 v=\frac J{J-\mu_r U},\qquad \delta=v-1>0.
$$
Every cap must be tight to attain it, since every $\mu_k>0$ and all rows tie. Let $Q_k=\Pr(j<k)$, so $Q_1=0$ and $Q_{r+1}=1$. The expected increment from $k-1$ to $k$ for $2\le k<r$ is $a_k(1-Q_k)+Q_{r+1-k}$. At $k=r$ it is $a_r(1-Q_r)$. Equating to the increments of $v b$ gives
$$
 Q_{r+1-k}=a_k(Q_k+\delta)\quad(2\le k<r),
 \qquad Q_r=1-v(1-U/a_r).
$$
Pairing the equations for $k$ and $r+1-k$ gives the unique solution
$$
 Q_k=\frac{\delta(1+q^k)}{q^{r+1}-1}\quad (2\le k<r),
 \qquad Q_r=\delta\left(\frac{J}{\mu_r a_r}-1\right).
$$
The last identity uses $\delta=\mu_r U/(J-\mu_r U)$. The interior values increase strictly and are less than $24r\delta$, since $q^r<2$ and $q^{r+1}-1\ge(r+1)/(8r^2)$. Also $Q_r\ge(31r-1)\delta$ since $J\ge31r$, and $Q_r<1$ since $U<a_r$. These inequalities cover $r=2$, when there are no interior equations.

Thus $p_j=Q_{j+1}-Q_j>0$ on every split. Its cost differs from $vb$ by a cap-independent constant because all increments agree. The $\mu$-mean of the difference is zero. This proves exact optimality and uniqueness on the split rows. Every lottery projects to such rows without increasing support or cost, so fewer than $r$ plans cannot attain the optimum.

## A finite separation

For clarity the strict gap can be bounded by a power of $r$. We have $J=\Theta(r)$, $\delta=\Omega(r^{-2})$, and $q^{r+1}-1=\Theta(1/r)$ by the displayed bounds and $(1+x)^n\le \exp(nx)$. Each interior difference $Q_{k+1}-Q_k$ equals $\delta q^k(q-1)/(q^{r+1}-1)=\Omega(r^{-3})$ when both indices are interior. The first and last interior gaps to $Q_1,Q_r$ are at least order $r\delta$. Also $1-Q_r=v(1-U/a_r)$ is bounded below by a positive constant. Thus the smallest split probability is $\Omega(r^{-3})$.

Project to the canonical split rows first. This step cannot increase cost or support. Uniqueness below concerns the law on those rows, since physical plans can contain additional reads. Suppose a different projected law has ratio $v+\sigma$. Let $Z(k)$ be its expected cost minus $v b_k$. Then $\mathbb E_\mu Z=0$ and $Z(k)\le\sigma b_k=O(\sigma r)$. Since each price mass is $\Omega(r^{-2})$, this gives $\max_k|Z(k)|=O(\sigma r^3)$. Subtract the optimal increment equations. The differences of the cumulative probabilities satisfy the same paired linear system with right sides $Z(k)-Z(k-1)$. Its inverse has entries $O(r)$ since $1-a_k a_{r+1-k}=1-q^{-(r+1)}=\Theta(1/r)$. The final coordinate divides by $a_r$. Every probability therefore changes by at most $O(\sigma r^4)$. Omitting a split forces $\sigma=\Omega(r^{-7})$.

The sum of all resource coefficients is $O(r)$ and the last cap floor is at least $31r$. By [finite transfer](GRAPHS.md) trees of $O(r^9)$ vertices suffice to retain a strict loss at support $r-1$. The complete-product DAG variant uses $O(r^{10})$ vertices and changes the demand set. These size estimates are conservative.

[The graph verifier](graphs.py) enumerates all one-endpoint choices for several small widths and verifies the split law with exact fractions. The transferred physical values may differ from the auxiliary ones.
