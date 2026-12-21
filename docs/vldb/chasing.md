# What positive body chasing implies for replay

[Unified paper](paper.md) · [Eviction model](../crj-eviction.md) ·
[Finite checks](chasing.py)

The question is whether a constant competitive ratio for every fixed
amount of extra event storage follows from earlier methods. There is
a black-box route through positive body chasing **if one supplies a
separate rounding argument**. This note gives that argument. The
published fractional theorem alone does not produce legal integral
cursors. The reduction below gives a comparison point for a direct
integer algorithm. It makes no priority claim.

## 1. Result and assumptions

There are finitely many roles on each side. Each request concerns one
left and one right role. Its hidden decision rule is monotone in the
two live prefix lengths. An unresolved test at lengths $(i,j)$ reveals
that every proof needs at least $i+1$ events on the left or $j+1$
events on the right. The next test may reveal further requirements.
Roots may be the same graph node in distinct roles. All prefix lengths
start at zero. Truncations cost zero. Every increment, including
replay, costs one. Earlier answers cannot substitute for live evidence.
The server can move any cursor between tests.

Let $D_h$ be the minimum number of increments by an offline server
with $h$ live event slots. Assume $1\le h\le K$ and $D_h<\infty$.
Only live events count towards capacity. Comparisons do not charge
metadata, arithmetic, CPU time, test calls or output.

**Claim.** Set $k=\min(K,2h-1)$ and
$\delta=(k+1-h)/h\in(0,1]$. There is a deterministic server with at
most $k$ live events and

$$
  W=O\!\left(\delta^{-2}\log(8/\delta)\right)D_h .
$$

For fixed positive fractional augmentation this is independent of the
number of roots. For $K=h$ it gives $O(h^2\log(8h))$, weaker than the
quadratic [matching policies](../crj-eviction.md). For $K\ge2h$ the
simple paired reset bound can be used instead. The proof is online in
real arithmetic, with a known finite token universe. A polynomial-time,
finite-precision implementation is outside the claim.

## 2. Producing fractional constraints without seeing the staircase

Introduce $h$ token variables per role with values in $[0,1]$.
Enforce the packing inequality $\sum_a x_a\le h$. When $(i,j)$
fails, add every clause

$$
  x_{s,p}+x_{t,q}\ge1,\qquad
  1\le p\le i+1,\quad 1\le q\le j+1 .
$$

An index greater than $h$ denotes zero. Thus a boundary failure may
imply unary constraints. Keep all clauses learned for this request
until it succeeds, then discard them. Free requests need no call to
the fractional solver. No later request enters the current constraint
system.

Every offline state serving this request satisfies these clauses by
monotonicity. Repeat the same state for all its failures. The fractional
offline movement in $\ell_1$ is at most $2D_h$ because every deletion
has an earlier insertion. This remains true for the constraints that
the deterministic server actually exposes.

By [Bhattacharya, Buchbinder, Levin and Saranurak, FOCS 2023,
Theorem 1.1 and Appendix F](https://arxiv.org/pdf/2304.01889#page=2),
a fractional trajectory starting at zero satisfies every covering
clause, with total mass at most $h(1+\delta/4)$ and movement
$V=O(\delta^{-1}\log(8/\delta))D_h$. The covering sparsity is at
most two and the packing slack parameter is $\delta/4$. Equivalently,
clip each coordinate above one after the update. Clipping preserves
these unit clauses and cannot increase movement.

Sort each role's coordinates in descending order after every step.
Any inverted matching between two sorted lists can be uncrossed without
increasing the sum of absolute differences. The sorted trajectory thus
has movement at most $V$. Its $p$th value is at least the minimum of
the original first $p$ values. The two prefix minima sum to at least
one by the entire rectangle of clauses. Coverage survives sorting.
Adding only one clause before sorting could lose it.

## 3. Rounding with a hard cap

Let $M=\lceil16/\delta\rceil$ and $m=M+4$. Maintain an integer level
$l_a$ for each token, initially zero. Given its sorted fractional value
$x_a$, update using the old level and $u=mx_a$.

$$
  l'_a=\min\big(\lfloor u\rfloor,
        \max(l_a,\lceil u\rceil-2)\big).
$$

The map is monotone in both arguments. It keeps the level sequences
sorted and satisfies $u-2\le l'_a\le u$. For each threshold
$b\in\{1,\ldots,M\}$ take left tokens of level at least $b$ and right
tokens of level at least $M+1-b$. Each set is prefix closed. Every
covered pair has level sum at least $m-4=M$, and therefore every
threshold covers the pair. A unary requirement is also covered by
every threshold.

One token contributes to at most $l_a$ threshold loads. Hence

$$
 \frac1M\sum_b \mathrm{load}(b)
 \le \frac{m}{M}h(1+\delta/4)
 \le h(1+\delta/4)^2
 \le h(1+9\delta/16)< k+1.
$$

Some threshold fits. Start at one. Keep the current threshold until
it exceeds $k$, then scan upward to the next fitting threshold, wrapping
to one after $M$. Inspecting the load requires no new events. Move
directly to the chosen set by truncating before extending. A demanded
length beyond a traversal's actual end is clipped at exhaustion, which
already proves the result. Such clipping cannot increase the number of
purchases.

If the request is still unresolved, its current lengths cannot have
failed before. The clause on those next two tokens would be violated
by the current set. There are at most $(h+1)^2$ distinct failed tests
per request. A failure with both lengths at least $h$ would contradict
$D_h<\infty$. This proves termination without probing the complete
staircase.

## 4. Movement accounting

Let $J$ be the sum of absolute integer level changes. For one coordinate
put $v(u)=\max(0,u-1)$. On an increase $l'$ lies between $l$ and
$v(u)$. On a decrease the same property holds. Thus

$$
 |l'-l|+|l'-v(u)|=|l-v(u)|.
$$

The initial potential is zero. Since $v$ is 1-Lipschitz, telescoping
gives $J\le mV$. This is the purpose of the two-unit band in the level
update. A fixed floor can oscillate indefinitely near a boundary at
arbitrarily small fractional cost.

A pass begins at threshold one and ends upon rejecting threshold $M$.
At the start of a pass, let $L_b$ be each load. At rejection it must
have reached at least $k+1$. One unit level increase raises at most
one threshold load by one. Even if loads later decrease, a finished
pass therefore needs at least

$$
  M(k+1)-\sum_b L_b
  \ \ge\ 7M\delta h/16\ \ge\ 7h
$$

unit increases. A fractional step that triggers a wrap belongs to the
pass that ends. Subsequent tests of loads during that step use the
new level vector. At most one wrap per step is possible. The number of
wraps $R$ is at most $J/(7h)$.

Within a pass the left threshold never decreases. Each new left token
after entry requires a level increase. The right threshold never
increases, so a right token that leaves requires a level decrease.
Right insertions are at most those departures plus the final right
occupancy, which is at most $k$. Charge at most another $k$ to entering
a new pass. The first pass starts empty. Every right token still present
at its end required a positive level increase since zero, disjoint from
the charges for departures and left increases. Altogether,

$$
  W\le J+2kR\le(1+2k/(7h))J\le(11/7)mV.
$$

Combining with the fractional guarantee proves the claim. No algorithm
in this argument moves an integral cursor to a rejected threshold.

## 5. Other plausible reductions and their limits

* The [same authors' set-cover rounding, Theorem 4.1](https://arxiv.org/pdf/2304.01889#page=16)
  bounds movement and size by frequency-dependent factors. At frequency
  two this gives a constant size factor. It does not prescribe the
  near-unit cap above. [Consistent clustering, ICML 2025](https://proceedings.mlr.press/v267/buchbinder25a.html)
  also combines positive body chasing with problem-specific rounding.
  [Dynamic mixture-of-experts serving, 2026 preprint](https://arxiv.org/abs/2608.16947)
  handles integral allocations while allowing service distortion.
  A CRJ request must actually be decided.
* [Paging with request sets, §5](https://cs.idc.ac.il/~tami/Papers/tocsReqSet.pdf#page=12)
  gives an online response to two alternatives with resource augmentation.
  Each alternative is an explicitly named page. Here one test reveals
  only a necessary condition on two prefixes.
* An unrestricted two-page lower bound cannot be imported by replacing
  every page with two role copies. Suppose a distribution over feasible
  $h$-slot states misses each of a family of necessary pairs with
  probability at most $\eta<1$. Scale each token's marginal occupancy
  by $1/(1-\eta)$ and clip to one. Every pair is fractionally covered.
  Occupancies are nonincreasing along a chain. A uniform threshold
  $\theta\in(0,1)$ on the left and $1-\theta$ on the right gives a
  prefix cover of expected size at most $h/(1-\eta)$. If no $K$-slot
  state covers the family, $\eta\ge (K+1-h)/(K+1)$. This rules out
  one static-distribution argument. It gives no lower bound against
  an adversary that moves its own state.

## 6. Check the conversion

Run `python3 -B -m docs.vldb.chasing`. For each of the 1,296 combinations
of six two-event staircases on a two-by-two grid, the checker serves
five requests with $h=2$ and each $K\in\{2,3\}$. At each failed test it
enumerates all subsets of at most two of the eight tokens, including
non-prefix subsets, and averages the feasible incidence vectors.
This supplies an exact rational response. It has no guarantee of small
fractional movement. The checks concern rounding and termination only.

The 2,592 streams generated 14,487 failed tests. A separate oscillating
input forced 100 threshold wraps, including changes in chain order.
A quarter-step grid at scales 20 and 36 exercised 60,882 feasible
single-coordinate transitions. Each test checks the rounding band and
potential inequality. The script charges virtual tokens before any
physical clipping. It does not implement the information projections
of the FOCS algorithm or estimate engine performance.
