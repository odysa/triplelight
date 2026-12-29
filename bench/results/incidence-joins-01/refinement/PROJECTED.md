# Exact projected variants and their correction certificates

We use the notation and independent verifier in [the main proof](PROOF.md). These simpler solvers operate on the original maximum, with a piecewise linear subgradient and no smoothing. Their per-round cost and space agree with the accelerated solver. More rounds may be necessary.

| Method | Coordinate denominator N | Initial expensive numerator | Rounds T | Correction $\lambda$ |
|---|---:|---:|---:|---:|
| `trim` | $16h^2D$ | 0 | $64h^3$ | $16h^2$ |
| `zero` | $4hD$ | 0 | $8h^2$ | $4h$ |
| `shifted` | $2h(D+c)$ | $(2hc-(D-c))_+$ | $2h^2$ | $h$ |

The integer $h\ge 1$ requests a factor $1+1/h$. In all variants, orient zero-cheap edges to the cheap head and leave them fixed. If both charges vanish, use any orientation and a unit denominator. The first variant also freezes every edge with $D>4hc$ at its cheap end. The other two handle all positive charges directly.

## 1. The correction is an independently checkable lower bound

On each edge let $x=n/N$ be its fractional choice of the expensive head. Use the even head as expensive on ties. Recover the even-head fraction y as x or $1-x$ according to the expensive end. In each round sort those **even-head fractions** and use the common threshold from the main proof. This yields a feasible orientation costing at most the current sum F of wedge maxima, and assigns each wedge to an incident edge attaining its maximum. The edge ordinal breaks ties. Let $g$ be an edge's count of winning assignments at the expensive end minus its count at the cheap end. Thus $-c\le g\le D$ and the sum of negative magnitudes per round is at most $\Psi$.

Update $n'=\operatorname{clip}(n-g,0,N)$ simultaneously on all free edges. In the stored even-head coordinates the update subtracts the even assignments and adds the odd assignments. Compare to any integral choice $\beta_e$ of the expensive head, with $q_e=D_e$ for bit one or $c_e$ for bit zero. If the regret of each edge satisfies

$$
\sum_{t=1}^{T} g_{t,e}(x_{t,e}-\beta_e) \le \lambda q_e ,
$$

then we have a direct certificate. Write $U_e,V_e$ for total assignments at even and odd ends. Each round's affine assignment equals F at that round's iterate. Its value on the comparator is precisely the number of assignments at the selected heads. Subtract and sum over all rounds and edges. Minimize the resulting upper bound separately at each edge. With p the least threshold score over the T rounds this yields

$$
T p \le \sum_{t=1}^T F_t
\le \sum_e \min(U_e+\lambda a_e,V_e+\lambda b_e)=\sum_e t_e .
$$

The loads $t_e$ with scale $S=T+2\lambda$ satisfy every wedge-grid inequality by Section 2 of the main proof. Thus

$$
p\le (1+2\lambda/T)\,\mathrm{LB}\le(1+2\lambda/T)\,\mathrm{OPT}.
$$

At any earlier round j, use the partial assignments and $S=j+2\lambda$ for another valid lower bound. The terminal regret bound need not hold at j. A verifier can still accept any incumbent that directly meets the requested ratio against one of these bounds.

## 2. Two scalar bounds

For a free coordinate put $w=n-n'$ and $r=D-c$. Projection onto $[0,N]$ implies $(g-w)(n'-N\beta)\le0$. Expanding the square gives

$$
N g(x-\beta)\le
\frac{(n-N\beta)^2-(n'-N\beta)^2}{2}+gw-\frac{w^2}{2}.
$$

First, $gw-w^2/2\le g^2/2$. Second, $-c\le w\le D$ and $gw\le cD+r w$. For $w\ge0$ use $gw\le Dw$ and $cw\le cD$. For $w<0$ use $gw\le-cw$ and $-Dw\le Dc$. With

$$
P_\beta(n)=\tfrac12(n-N\beta)^2+(D-c)n
$$

the second inequality gives

$$
N g(x-\beta)\le P_\beta(n)-P_\beta(n')+cD .
$$

This linear adjustment pays for unequal possible motions toward the two heads, including all clipping at either boundary.

## 3. Frozen high-ratio edges

Take $\tau=4h$, $B=16h^2$, $N=BD$ and $T=64h^3$. For frozen edges the regret is zero against the cheap head and at most $Tc\le (T/\tau)D=16h^2 D$ against the expensive one. For a free edge sum the first scalar bound and use $g^2\le D^2$, $D\le\tau c$, $D\beta\le q$. The total regret is at most

$$
BD\beta/2+TD/(2B)
\le [B/2+T\tau/(2B)]q=16h^2q.
$$

Consequently `trim` in fact guarantees $1+1/(2h)$ at the cap.

For comparison, the original aggregate bound $1+2/\tau+B/T+\tau/B$ is also sound. Reversing the frozen expensive choices in OPT can introduce at most their combined cheap charge, at most $2\,\mathrm{OPT}/\tau$. Among the remaining edges the squared initial D-metric distance to the modified optimum is at most $2\,\mathrm{OPT}$ and the squared dual norm per step is at most $\sum D\le\tau\Psi\le 2\tau\,\mathrm{OPT}$. The first scalar bound gives the two other terms. The per-edge certificate above shares one correction between the disjoint frozen and free sets.

## 4. All positive charges, cheap start

Take $N=BD$ with $n_0=0$. Since $r\ge0$, the potential drop over the run is at most $N^2\beta/2$. The second bound gives total regret at most

$$
BD\beta/2+Tc/B\le [B/2+T/B]q .
$$

The excess ratio is at most $B/T+2/B$. For $B=4h$ and $T=8h^2$ the correction is $4h$. No charge cutoff is required.

An equivalent conservation argument explains the improvement over a $3/B$ term. Let I be the total of the actual increases in n and J the total of actual decreases. Since $n_0=0$, $I\ge J$. Summing $gw$ over time gives at most $DJ+cI\le DI+cJ\le cDT$. The final inequality follows because an increasing step contributes at most $D c$, a decreasing step at most $c D$, and the two events are disjoint. Clipped zero motion contributes zero.

## 5. Shifted start

Set $B=2h$, $N=B(D+c)$, $n_0=\max(0,Bc-r)$ and $T=B^2/2$. For the cheap comparator, $P_0$ is minimized at zero. Its initial excess is at most $(Bc)^2/2$ by completing the square. For the expensive comparator, $P_1$ has its minimum at $N-r$. The initial distance from there is nonnegative and at most $BD$, so the excess is at most $(BD)^2/2$. Apply the second scalar inequality to either comparator to obtain regret at most

$$
\frac{B^2 q^2/2+TcD}{N}
=\frac{B}{2}\frac{q^2+cD}{D+c}
=\frac{Bq}{2}.
$$

Here $q$ is either c or D. Thus $\lambda=h$ suffices, a fourfold reduction in the proven iteration cap relative to the cheap start. This compares iteration guarantees only. The reference records both caps and early stopping rounds.

## 6. A complementary-degree bound for the starting policy

Let $m_i$ count edges from part i to its successor, taking subscripts modulo four. On this side $\min(a,b)\le\sqrt{ab}$. Summing the degree products over the actual edges gives at most $m_{i-1}m_{i+1}$ since the product sum over all possible pairs is exactly that quantity and the support is simple. Cauchy gives

$$
\Psi\le\sum_{i=0}^3\sqrt{m_{i-1}m_i m_{i+1}}
\le \sqrt{4\sum_{i=0}^3 m_{i-1}m_i m_{i+1}}
\le m^{3/2}/2.
$$

For the last inequality the sum inside is the third elementary symmetric polynomial of four side sizes with fixed sum m. Averaging any two unequal sizes leaves the terms involving just one unchanged in total, and cannot decrease the terms involving both. Thus the maximum is attained at equality and is $4(m/4)^3$. Complete balanced four-part rings attain the displayed bound for $\Psi$.
