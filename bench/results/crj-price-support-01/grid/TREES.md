# Sharp lower bounds on oriented posting trees

Use the [model and notation](README.md). Let $V_{\rm lim}$ denote the optimum under the chosen support or slot limit, and let $\alpha$ be the claimed factor. First find a finite family of scalar tests for which every restricted lottery has some ratio at least $\alpha$. Then make a legal graph enforce each test to arbitrary precision.

## 1. Tests of split probabilities

Use splits $J=0,\ldots,n$. Fix increasing rational cuts $0<z_1<\dots<z_n<1$. A reference law has $\Pr[J<i]=z_i$, obtained by successive differences with endpoints zero and one. For a candidate law put $H_i=\Pr[J<i]$. The two tests at cut $i$ are

$$
 H_i/z_i,\qquad (1-H_i)/(1-z_i).
$$

**At most $s$ plans, arbitrary masses.** Take $n=s$, $z_i=i/(s+1)$ and $\alpha=1+1/s$. Some split $j$ is absent. The events $J<j$ and $J\ge j+1$ then have total mass one against reference mass $s/(s+1)$. Some nonempty side has ratio at least $\alpha$. At an outer split just omit the empty side.

**At most $s$ plans, exactly $M$ slots.** Put $h=\lceil M/s\rceil$, $\alpha=1+h/M$, and take $n=s$ if $h>1$ or $n=1$ otherwise. Use

$$
 z_i=\frac{1+i(h-1)}{M+h}.
$$

The cuts are interior because $s(h-1)<M$. If both tests were strictly below $\alpha$ at every cut, then

$$
 (i-1)(h-1)<M H_i<1+i(h-1).
$$

For $h=1$ no integer fits. For $h>1$ the allowed integers at cut $i$ are $(i-1)(h-1)+1,\ldots,i(h-1)$. These $s$ blocks are disjoint, strictly ordered and contained in $1,\ldots,M-1$. The successive cumulative counts, including zero and $M$, force $s+1$ positive masses. Thus some tested ratio is at least $\alpha$.

## 2. A price range for each test

Write $q_i=1-z_i$ and choose a common denominator $Q$ for the cuts. For integer $g\ge1$ let

$$
 A=Q(g+1),\quad B=1+A^3,\quad a_i=B^{i-1},
 \quad X_i=Q^2 q_i z_i a_i^2,\quad
 Y_i=Q^2(q_i+g)(z_i+g)a_i^2.
$$

These multiplicities are integers with $a_i^2\le X_i<Y_i\le A^2a_i^2<X_{i+1}$ where applicable. At cap $k\ge1$ the ideal forward and reverse costs of group $i$ are

$$
 F_i(k)=a_i\min(k/X_i,1),\qquad
 R_i(k)=d_i a_i\min(k/Y_i,1),\qquad d_i=1+g/z_i.
$$

Split $j$ takes the forward cost for $i\le j$ and reverse otherwise. Write $C_j(k)$ for their sum, $b_i(k)=\min(F_i(k),R_i(k))$ and $b(k)=\sum_i b_i(k)$. The ratio $R_i/F_i$ grows weakly from $c_i=q_i/(q_i+g)$ to $d_i$ because $d_i X_i/Y_i=c_i$. Reverse is cheaper before the switch and forward afterwards. Since switches are ordered, some split always attains $b(k)$.

At $X_i$ and $Y_i$ the expected cost of group $i$ divided by $b_i$ is respectively

$$
 1+g(1-H_i)/q_i,\qquad 1+g H_i/z_i.
$$

Between these endpoints the ratio is at most their maximum. This follows by dividing $(1-H_i)F_i+H_i R_i$ by the cheaper arm on each side of the switch. Thus the reference law costs at most $(1+g)b(k)$ at every cap. Outside the switch range the endpoint formulas still hold on the respective sides.

At a tested endpoint of group $i$, its floor $b_i$ is at least $a_i/A$. Also $k/b_i\le Y_i/a_i\le A^2 a_i$, since $X_i/c_i=Y_i/d_i$. The other groups contribute little to the denominator. Earlier floors sum to at most $\sum_{\ell<i}a_\ell\le a_i/(B-1)$. Since $b_\ell(k)\le F_\ell(k)\le k/a_\ell$, later floors sum to at most $\sum_{\ell>i} k/a_\ell\le k/[a_i(B-1)]$. Hence

$$
 \sum_{\ell\ne i} b_\ell(k)/b_i(k)
 \le \rho=\frac{A+A^2}{B-1}.
$$

For a single group take $\rho=0$. At the failed test from step 1 the selected group alone therefore certifies ratio at least $(1+g\alpha)/(1+\rho)$ for the restricted law. This argument covers every restricted law and lets the witnessing cap depend on the law, never on the realized draw.

## 3. Two physical trees

Make $X_i$ source roots and $Y_i$ target roots in group $i$. Append group $n+1$ with one root in each role and no shared cost. Request every pair from source group $i$ to target group $\ell$ with $i\le\ell$, including the extra group. All roots are distinct. The width is $r=1+\sum_i Y_i$ and includes every tested cap.

Describe both sides in search direction, reversing the target side in the physical graph. Merge each group's roots by a binary tree directed to its top. A singleton is its own top. Add a separate edge to a new branch vertex. Merge those branch vertices by a second binary tree directed to a common tip for the role.

For integer scale $W$, the branch vertex of each active group also points to a fresh balanced binary tree of $N=\lceil Wc+1/2\rceil$ vertices directed away from its top. Use $c=a_i/X_i$ on the source side and $c=d_i a_i/Y_i$ on the target side. Only the group's own roots reach this subtree in that direction. An entire scan delivers $N-1$ neighbors and $N$ ends on its vertices. The entrance edge lies outside. Thus each such subtree contributes the same $2N-1$ posting addresses for every owner, with

$$
 c\le(2N-1)/(2W)<c+1/W.
$$

~~~text
                         balanced tree of N vertices
                                  ↑
group roots → binary merge → branch → role merge → tip
                                    ↗
                     other branches
~~~

The two sides are joined in exactly one of the following ways.

* **False requests.** Add a physical edge from the extra source to the first target of group one. This is the only reachable source–target pair, and it is absent from the requests. Call a root selected if its prefix exhausts its trace. Every requested pair needs at least one selected endpoint.
* **True requests.** Extend each role tip by a chain in search direction. Give each chain length exactly two greater than the maximum distance from any root on that side to any reachable vertex of its own balanced subtrees. Join the new tips by one physical edge directed from the source side to the target side. Every pair has a unique directed path. Call a root selected if it scans this central edge. Without a scan from at least one endpoint the discovered sets remain on opposite sides, preventing direct arrival, exhaustion and meetings. Strict BFS depth forces all its own subtree deliveries, including empty ends, before a selected root scans the edge. After crossing, a search cannot enter an opposite-role subtree since its entrance points the wrong way.

In both cases the underlying graph is a connected tree. The merge points and branch vertices have degree at most three. The extra edge in the negative construction touches two leaves. Every edge is visible to a full search. These properties and the forced counts hold in every fixed list order.

## 4. Projection, completion and limits

Let $j$ be the length of the initial run of active groups whose source roots are all selected. If $j<n$, an unselected source in group $j+1$ forces **every** target in groups $j+1$ through $n$ to be selected. For each such fully selected group the $2N-1$ shared addresses have multiplicity at least its group size. At cap $k$ this contributes at least $c$ times the smaller of $k$ and that size after division by $2W$. Summing gives at least $C_j(k)$ at every cap. Deterministically projecting each plan to $j$ preserves integral slot counts and cannot increase support.

Conversely, fully search sources in groups $1$ through $j$ and targets in groups $j+1$ through $n+1$, including the extra target. These roots cover every request and their complete traces certify the answers. The normalized cost is at most $C_j(k)+e_W$ uniformly in $j,k$ with $e_W\to0$ for fixed cuts and $g$. Indeed rounding the at most $2n$ active coefficients adds at most $2nr/W$. The routing trees are fixed, the chain lengths grow as $O(1+\log W)$, and there are at most $2r$ traces. All remaining deliveries together therefore cost $O((1+\log W)/W)$ after normalization, with constants allowed to depend on the fixed groups.

The normalized graph optima at each cap lie in $[b(k),b(k)+e_W]$. Let $\xi=e_W/b(1)$, using monotonicity and $b(1)>0$. Completing the reference law and projecting an arbitrary restricted law give

$$
 V\le 1+g+\xi,\qquad
 V_{\rm lim}\ge\frac{1+g\alpha}{(1+\rho)(1+\xi)}.
$$

For each $g$ choose a **finite** $W$ large enough for $\xi\le1/g$. Then $\rho=O(1/g)$, so the ratio has lower limit at least $\alpha$ as $g$ grows. The difference is at least $(\alpha-1)g-O(1)$. Together with the strict finite upper bound these prove the two sharp suprema and both additive divergences. The widths can be very large. These constructions make no claim about the smallest witnessing graphs.
