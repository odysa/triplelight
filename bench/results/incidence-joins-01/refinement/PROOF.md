# A certified approximation to the number of retained wedges

Let m be the number of coalesced nonzero edges of a support on parts 0,1,2,3 in cyclic order. Arrows specify work allocation only. At each vertex a typed wedge pairs one edge to the preceding part with one to the next. Leave out the wedge when both edges point out of its center. Write $\Phi$ for the number retained, counting each wedge once, regardless of edge weights. Write OPT for the minimum over **arbitrary edge orientations on this fixed support**.

**Theorem.** Given an integer $h\ge1$, a deterministic orientation and a separately verifiable lower certificate satisfy

$$
\mathrm{LB}\le\mathrm{OPT}\le \Phi \le (1+1/h)\mathrm{LB}.
$$

The algorithm uses $O(m\log(m+2)\,h)$ word operations and $O(m)$ words. The certificate has one integer load per edge and one scale. Integer operations require $O(\log((m+2)(h+1)))$ bits up to a constant factor. For $0<\epsilon\le1$ take $h=\lceil1/\epsilon\rceil$. No iteration visits the potentially quadratic set of wedges.

This is an approximation to a planning score. In an exact four-cycle algorithm using these arrows, the answer remains exact. Neither elapsed time nor unrestricted counting complexity is bounded by the approximation ratio.

## 1. Variables, charges and thresholds

Each support edge e has an even and an odd endpoint. Use one bit per edge, one when the even endpoint is its head. Let $a_e$ and $b_e$ count the wedges containing e at the even and odd endpoints respectively. At an endpoint this is just the degree on the other side. Put $d_e=a_e+b_e$, $c_e=\min(a_e,b_e)$ and $D_e=\max(a_e,b_e)$. The two sets of other edges are disjoint, so $d_e\le m$. Let $q_e$ be a chosen head's charge, a or b. Each retained wedge is charged once or twice. Consequently

$$
\Psi=\sum_e c_e \le \sum_e q_e \le 2\Phi.
$$

Pointing toward the cheaper head costs at most $\Psi$. Edges with $c_e=0$ can be fixed toward a zero-cost head because this never introduces a retained wedge. If $d_e=0$, either choice is immaterial.

Relax each bit to $y_e\in[0,1]$. At the even endpoint define its incoming fraction as $y_e$ and at the odd endpoint as $1-y_e$. For a wedge with incoming fractions s and t the fractional cost is $\max(s,t)$. Use **the same threshold on all even-head fractions**, pointing toward even if $y_e\ge\theta$. Under a uniform $\theta$ in (0,1), each wedge's retention probability is its fractional cost. At an odd center the event uses the upper tail of the same threshold. Hence the minimum integral cost is also the minimum of this convex extension. Independent thresholds or a common threshold on the more expensive side of each edge do not justify this identity.

Sort the edges by increasing fraction, breaking ties by edge ordinal. Sweep from all-even to all-odd heads. Flipping e subtracts the number of earlier opposite-side neighbors at the even end and adds the number of later opposite-side neighbors at the odd end. Initially every wedge at an even center is retained. This gives all threshold scores in one scan after sorting. Evaluate only intervals of positive length within the permitted threshold range, so that no equality group is split. Retain the best split index and reconstruct its bits once. These same earlier/later counts assign each wedge to a maximizer, resolving equalities consistently for the [projected variants](PROJECTED.md).

## 2. An independent verifier

A proof contains nonnegative integer loads $t_e$ and a positive integer scale S. At each vertex with L edges on one side and R on the other, every subset consisting of i and j edges on the respective sides must satisfy

$$
\sum_{\text{chosen }e} t_e \le S(iR+jL-ij).
$$

The expression counts the union of the selected rows and columns in an $L\times R$ grid. For any orientation select all incoming edges at each vertex. Every edge contributes once and the unions count exactly the retained wedges, so $\mathrm{LB}=\sum t_e/S\le\mathrm{OPT}$.

To verify all inequalities, sort the loads on each side in descending order. For fixed i,j only the largest prefixes matter. For fixed i the maximum excess over j takes exactly the right-side loads greater than $S(L-i)$, ignoring ties. Maintain the prefix boundary with a monotonically advancing pointer. [verify.py](verify.py) independently computes the proposed score from the outgoing counts and checks $h S\Phi\le(h+1)\sum t_e$. It requires no fractional trajectory.

**How to make certificates.** Split one unit per wedge between its two incident edges. Accumulate these assignments separately at each endpoint. Imagine a total assignment mass A per wedge, possibly aggregated across several rounds. Round endpoint totals down if necessary. Add another C units to **both** incident edges at each wedge. The two totals of edge e now have bonuses $C a_e$ and $C b_e$. The edge load is the smaller augmented total. Every covered grid cell pays at most $A+2C$, proving the inequalities with $S=A+2C$. Taking A=0 and C=1 gives the initial certificate with loads $c_e$ and scale two. Any certified lower bound may be paired with any feasible orientation of the same support.

## 3. A smooth objective without an additive wedge-count penalty

Set $H=h+1$ and define

$$
f(s,t)=\max_{0\le p\le1}
\left[p s+(1-p)t-\frac{(p-1/2)^2}{H}\right].
$$

The unique maximizing weight is

$$
p=\tfrac12\left(1+\operatorname{clip}(H(s-t),-1,1)\right).
$$

This is a Huber smoothing from below. The two partial derivatives are $p,1-p$. The function is nonnegative on the square and at most $\max(s,t)$. Taking p at an endpoint also gives $f(s,t)\ge\max(s,t)-1/(4H)$. Let G sum f over all typed wedges. A direct additive error estimate per wedge would be poor when few survive.

Instead use the common threshold uniformly in

$$
\left[\delta,1-\delta\right],\qquad\delta=1/(4H).
$$

At either parity a wedge's retention probability is at most $(\max(s,t)-\delta)_+/(1-2\delta)$. The numerator is at most f. A deterministic sweep of the permitted intervals thus achieves

$$
(1-1/(2H))\,\Phi_{\rm sweep}(y)\le G(y).
$$

The bound is relative even when the unfiltered wedge count is very large.

On the free coordinates use $\|u\|_d^2=\sum_e d_e u_e^2$. In the quadratic region the second directional derivative of one wedge is $H(u_e-u_j)^2/2$, bounded by $H(u_e^2+u_j^2)$. Outside it the derivative is constant. Integrating along a segment, using continuity of the first derivative, gives

$$
G(v)\le G(y)+\langle \nabla G(y),v-y\rangle+\tfrac H2\|v-y\|_d^2.
$$

The tangent at y is bounded above by the linear assignment using its maximizing p values. More precisely, substituting the comparator's two incoming bits into that linear form and retaining the fixed nonpositive penalty gives the tangent exactly.

## 4. Accelerated updates on an integer grid

Let $A_j=j(j+1)/2$, $\alpha_j=j$, and choose T minimal with $A_T\ge4hH$. Then $T\le3h+1$. Set

$$
\Lambda=2H,\qquad Q=4\max(1,m)(T+2),\qquad K=12.
$$

Take $z_0$ to be $b_e/d_e$ rounded coordinatewise to the nearest multiple of $1/Q$. For $d_e=0$ use zero. Keep all zero-cheap coordinates fixed. Set $x_0=z_0$. For steps $j=1,\ldots,T$ use

$$
y_j=\frac{A_{j-1}x_{j-1}+j z_{j-1}}{A_j},\qquad g_j=\nabla G(y_j).
$$

Project $z_{j-1,e}-j g_{j,e}/(\Lambda d_e)$ onto $[0,1]$ and round to the nearest grid point to obtain $z_{j,e}$ on each free edge. The reference rounds ties upward. Then

$$
x_j=\frac{A_{j-1}x_{j-1}+j z_j}{A_j}.
$$

Only $z_j$ requires a grid rounding. The two weighted averages are exact. The final threshold sweep uses $x_T$, not the extrapolated point $y_T$.

### The potential calculation

For any comparator bit vector u respecting the fixed coordinates, smoothness at $y_j$ and convexity at $x_{j-1}$ give

$$
\begin{aligned}
A_jG(x_j)-A_{j-1}G(x_{j-1})
&\le j[G(y_j)+\langle g_j,u-y_j\rangle]+j\langle g_j,z_j-u\rangle\\
&\quad +\frac{Hj^2}{2A_j}\|z_j-z_{j-1}\|_d^2 .
\end{aligned}
$$

Indeed, $x_j-y_j=j(z_j-z_{j-1})/A_j$ and $A_{j-1}(y_j-x_{j-1})=j(z_{j-1}-y_j)$. For a free coordinate, projection and nearest rounding imply

$$
(j g_{j,e}+\Lambda d_e(z_{j,e}-z_{j-1,e}))(z_{j,e}-u_e)
\le \Lambda d_e/(2Q).
$$

At a clipped endpoint the product is nonpositive. In the interior the first factor's magnitude is at most $\Lambda d_e/(2Q)$ and the second at most one. Expand the resulting inner product by the squared-distance identity. The negative squared-step term absorbs the smoothness cost since $Hj^2/A_j\le\Lambda$. Sum over j and drop the final nonpositive distance. Writing $\ell_j$ for the tangent at $y_j$ gives

$$
A_TG(x_T)\le\sum_{j=1}^T j\ell_j(u)+
H\sum_{e\ \rm free} d_e\left[(z_{0,e}-u_e)^2+T/Q\right].
$$

### Paying for rounding and flooring the loads

Let $q_e$ be the charge chosen by u. On a free edge both charges are positive integers. Before rounding the initial distance to the bit is $q_e/d_e$. Hence

$$
\begin{aligned}
d_e[(z_{0,e}-u_e)^2+T/Q]
&\le q_e^2/d_e+q_e/Q+d_e/(4Q^2)+Td_e/Q\\
&\le q_e^2/d_e+1/4\\
&\le q_e-1/4.
\end{aligned}
$$

The last line uses $q_e-q_e^2/d_e=a_e b_e/(a_e+b_e)\ge1/2$. The middle line uses $d_e\le m$ and the chosen Q.

In round j sum the maximizing assignment fractions of all incident wedges separately at each end of each edge. Multiply each endpoint **total** by Kj and take its floor. Add those integers to cumulative even and odd loads $U_e,V_e$. One comparator selects one endpoint per edge. Dropping the tangent penalties and using these integers costs less than $T/K\le H/4$ per free edge over the entire run. The preceding quarter-unit slack pays for all those floors. At a fixed edge the chosen zero-charge end has exactly zero assignments.

With $C=KH$ set

$$
t_e=\min(U_e+C a_e,V_e+C b_e),\qquad S=K(A_T+2H).
$$

These are valid by Section 2. In the potential inequality choose the cheaper augmented end independently at each edge. The zero-charge end is always eligible for a fixed edge. This gives the key terminal guarantee

$$
K A_T G(x_T)\le\sum_e t_e .
$$

Combining it with the trimmed threshold sweep yields

$$
\Phi_{\rm sweep}(x_T)\le
\frac{2H}{2H-1}\left(1+\frac{2H}{A_T}\right)\frac{\sum_e t_e}{S}
\le\left(1+\frac1h\right)\frac{\sum_e t_e}{S}.
$$

The last step uses $A_T\ge4hH$. There is no division by OPT and a zero optimum requires a zero score. Every intermediate assignment also gives a valid lower bound even before the terminal guarantee applies.

## 5. Exact implementation, with no wedge materialization

Let $Z_j=Qz_j$ and $R_j=\sum_{i\le j}i Z_i$. Store these as integers. At round j let $P=R_{j-1}+j Z_{j-1}$ and $L=Q A_j$. Then $y_j=P/L$. For e in one side of a vertex, the numerator of its assignment from neighbor f on the other side is

$$
L\ \pm\ \operatorname{clip}(H(P_e-P_f),-L,L)
$$

with plus for an even center, minus for odd. The denominator is $2L$. Sum over the opposite list to obtain endpoint numerators E and O. To compute all these sums, sort both lists by $HP_e$. Sweep a window over the opposite list with two monotone pointers. Saturated contributions are just their counts times L with sign. Interior contributions equal the window length times $HP_e$ minus the running window sum. Reverse the list roles for the other direction. This is linear in list lengths after sorting.

The signed gradient is $(E-O)/(2L)$. The next grid numerator is the clipped nearest integer to

$$
Z_{j-1,e} - \frac{E-O}{2H d_e(j+1)}.
$$

The loads added are $\lfloor K E/(Q(j+1))\rfloor$ and its O counterpart. These formulas cancel j using $2A_j=j(j+1)$. The final sweep uses $R_T/(QA_T)$. No floating arithmetic, global least common denominator or numerical tolerance is needed.

Every support edge appears in two endpoint lists. Per round the comparison sorts, scans, threshold sweep and certificate require $O(m\log(m+2))$ work and linear storage. Integer magnitudes in the accelerated passes are bounded by a polynomial in $m+1,h+1$, including prefix totals and the cross products in verification. Use arbitrary precision or preflight widths for every intermediate. In particular, 64-bit edge IDs alone do not justify 64-bit products. The Python reference uses unbounded integers. The comparison bound assumes deterministic endpoint grouping by sorting or dense ranks. The Python reference uses dictionaries for grouping and comparison sorts for each pass. It gives no elapsed-time or hash-table worst-case guarantee.

**Radix corollary.** When $h$ is polynomially bounded in $m+1$ and labels are dense or fixed width, an integer word RAM with unit-cost arithmetic on the stated widths admits $O(mh)$ work. Every accelerated sorting key is polynomial in $m+1$. Sort all edges globally by the common numerator in a constant number of stable radix passes with radix proportional to $m+1$. Append each edge to its two endpoint lists in that order. The result is sorted within each side as required by the window scans. Use another global numerator sort for the threshold sweep, and descending global loads to form the verifier lists. Group endpoint labels once by integer sorting. These operations use linear scratch. This corollary describes a possible implementation, separate from the reference.

**Exact corollary.** If the initial score U is positive, setting $h=U$ suffices for an exact optimum. Either $\mathrm{OPT}<U$, in which case the additive gap is strictly below one, or the incumbent already attains OPT. The returned score is integral and never exceeds U. The initial cheap orientation gives $U\le\Psi$. In the four-part ring, $2\Psi\le m^{3/2}$ by the complementary-degree estimate in [the projected proof](PROJECTED.md). This yields a simple $O(m^{5/2}\log(m+2))$ comparison bound for exact selection in linear words. It is not an optimality claim for the minimization problem.
