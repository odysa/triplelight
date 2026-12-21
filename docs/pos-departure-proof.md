# A finite lower bound that prices POS run departures

The [fixed cut bound](pos-pool-bound.md) can miss the work of keeping
several growing prefixes live together. Each chain can choose an
independent phase in the relaxation. Charging the occupancy seen when
a run leaves the pool exposes this lost information. On a family with
two interleaved chains a single departure price plus one fixed cut
price certifies the exact minimum. The ratio to the best bound using
only fixed cut prices tends to 3/2.

## A discrete identity

Use the same forward model. Fix one placement and its completion
order. Split the output ranks at decreases of completion time. A run
is an interval inside such a chain. A record of width `w_i` includes
its 36-byte directory entry. Let B be the limit on the total pending
bytes after each event and on the width of any one run. Ignore page
rounding and metadata. If all widths are multiples of g, round B
down to a multiple of g.

Count compulsory bytes only. End each run at its own last arrival.
Releasing a completed prefix immediately can only remove waiting.
At event t let `a_t` be the arriving width, `z_t` the full width of
the run ending now or zero, and `L_t` the pending bytes just before
this arrival. At most one run ends per event. For n arrivals

```text
L_1 = L_{n+1} = 0
L_{t+1} = L_t + a_t − z_t
0 ≤ L_t ≤ B
Σ a_t = Σ z_t = W.
```

The model allows the last arrival to be streamed directly into an
output request. An implementation that charges it against the same
buffer while holding the full prefix satisfies an additional limit.
The lower bound also covers that stricter implementation.

Summing the increments of `L_t²` from empty back to empty gives

```text
Σ [2 a_t L_t + (a_t − z_t)²] = 2 Σ z_t L_t ≤ 2 B W.
```

The right-hand side follows by weighting each capacity constraint by
twice the actual mass departing then. The left side is additive over
individual runs. The first term charges each waiting byte for arrivals
through its terminal event. The square contributes `w_i²` at each
nonterminal and the squared width of the prior prefix at the terminal.

The `bytes` control omits the square. For any nonnegative multiplier
the quadratic inequality gives at least as strong a bound at that
same multiplier. A second variant, `terminal`, sets `h_t = 0` on
mandatory last ranks of chains and `h_t = a_t` elsewhere. Its identity is

```text
Σ [2 h_t L_t + (a_t − z_t)²] = 2 Σ (z_t − a_t + h_t) L_t ≤ 2 B Σ h_t.
```

All departing weights on the right remain nonnegative. At every
mandatory last rank, at least the current record departs. This
discount can strengthen or weaken the minimum over infeasible
partitions. For instance, at B = 8, widths `(2,1,2,4,1,4,4)`, zero-based
arrival ordinals `(0,3,1,4,6,2,5)` and price scale 256, the uncapped
quadratic maximum is 776 at price 2. The discounted maximum drops to
768 at price zero. Rounding the two certified counts gives 4 and 3.
The [counterexample](../bench/vldb/packed_study/test_departure_bound.py)
rules out dropping the ordinary quadratic control.

## Exact evaluation at given prices

Take nonnegative fixed prices `p_t` for the pre-arrival cuts and one
nonnegative multiplier λ. Charge D per run. Use `h_t = a_t` in the
ordinary quadratic and bytes cases, and q = λ except q = 0 for bytes.
Define `x_i = Σ_{t≤t_i} (p_t + 2λ h_t)` using completion ordinal `t_i`.
The run price for ranks l through r with total width z is

```text
D + Σ_{i=l..r} w_i (x_r − x_i)
  + q [Σ_{i=l..r} w_i² + z² − 2 w_r z].
```

Minimize this sum over partitions of each ascending chain. Subtract
`B Σ_t (p_t + 2λ h_t)` once. The result divided by D and rounded up
is a lower bound on the number of pairs of output requests. Indeed
each feasible partition has priced cost at most its own number of
runs times D after subtraction. The minimization can retain the
per-run limit or relax it. Either way the feasible partition remains
a candidate.

Within one chain write `W_j = Σ_{i<j} w_i` and
`T_j = Σ_{i<j} w_i(x_i − q w_i)`. With `d_0 = 0` the minimum to
the end of r is

```text
u_r     = x_r + 2 q W_r
d_{r+1} = D + W_{r+1} x_r − T_{r+1} + q W_{r+1}(W_{r+1} − 2w_r)
          + min_l [d_l + T_l + q W_l² − W_l u_r].
```

The line for l has slope `−W_l`. Slopes strictly decrease, and queries
`u_r` never decrease. With a run limit, l expires at the first r with
`W_{r+1} > W_l + B`. Expiration indices are nondecreasing and can be
computed by one advancing pointer.

**Why the expiry matters.** Consider consecutive lines a, b and c,
with c incoming. If a expires, b might become useful before c beats it.
For widths `(3,4,3)` in arrival order, B = 9, fixed prices `(8,8,5)`,
D = 256 and terminal multiplier 2, dropping b on the ordinary
intersection test gives 179. The minimum is 155, attained by
`[3] [4,3]`. An overestimated minimum could invalidate a certificate.

**Safe deletion.** Denote the intersection of a and b by `X_ab`.
If `X_ab ≥ X_bc`, discard b only if a never expires inside this
chain or c is no more expensive than b at the first query where
a expires. Before expiry a dominates b up to `X_ab`, and c dominates
b from `X_bc` onward. After expiry c dominates b by the extra test.

For completeness order queries by the pair `(u_r,r)` and continuous
crossings by `(X,−∞)`, breaking ties toward the newer line. The switch
from a to b occurs at the lesser of the crossing and a's expiry key.
These adjacent switches are nondecreasing on the resulting deque.
If we retain b because `X_ab < X_bc`, both crossings and expiries
are ordered. If we retain it because a expires before c beats b,
a's expiry precedes `X_bc` and is no later than b's expiry. Both
cases order the two switches. Pop expired front lines, then advance
the front until its successor costs strictly more. This reaches a
minimum. Each line enters and leaves at most once, so evaluation is
linear in the number of records.

## A separation against every fixed cut price

Take two chains of equal length whose records arrive alternately.
Every record weighs one. For integer `m ≥ 1` let `B = 3m`, `L = 2m+1`,
and let n be any positive multiple of `2BL`.

**Fixed prices.** For each phase from 1 through B, cut each chain at
that phase and every B records thereafter. Also cut at the final
record. Each run fits B. Under the uniform mixture of these phases
the expected pending load of each chain at any cut is at most
`(B−1)/2`. Without endpoint truncation the pending count cycles
uniformly through 0 to B−1, and truncation only reduces it.
Across both chains the expected load is at most B−1. The expected
number of runs is `2+(n−2)/B` because each interior boundary is
chosen once among B phases. The minimum of any fixed-price objective
is at most its mean over the mixture. Subtracting the priced capacity
therefore yields at most `2+(n−2)/B` runs before ceiling, even
when each run must fit. This argument does not require each sample
to satisfy the total pending limit. At price zero the capped
objective already yields `n/B`.

**A matching certificate and schedule.** For a run of length s,
the area term is `2s(s−1)` since successive arrivals on a chain are
two events apart. The square term adds `s(s−1)`. Let `D=3L²(B+1)`
and `λ=B+1`. Using `2B=3(L−1)`, the quadratic objective after
budget subtraction is precisely

```text
(n/L)D + 3(B+1) Σ_runs (s−L)².
```

Now also price the cut after the first `2L−2` arrivals at one unit.
Every partition with a length different from L already pays at least
`3(B+1)` extra and can recover at most B at the new cut. The partition
with all lengths L has not yet released a single run there. It pays
`2L−2−B = m` extra. Thus its value is the minimum, and rounding the
bound gives `n/L+1`.

Release the current chain at every positive multiple of L and at
event `n−1`, counting events from one. Since L is odd the regular
releases alternate chains. The first run has length `m+1`, the
interior runs have length L and the extra final drain has length m.
After an ordinary release there are m pending records until the final
drain. At most `L−1` further records accumulate before the next
release. This reaches `m+L−1=B` and all runs fit. The schedule uses
exactly `n/L+1` runs, proving optimality. With n = 2BL, the ratio to
the strongest bound based solely on fixed cuts tends to 3/2 as m
grows. This is a family-specific separation. It gives no worst-case
upper bound on that gap.

A concrete width of 520 bytes including the directory allows 504
records at 256 KiB. With m = 168 and 339,696 records the abstract
optimum is 1,009 pairs while the rounded fixed-price bound is at most
676. These are theoretical widths and arrivals. The construction
requires no claim that a given RDF encoder produces such a journal.

## Scope and antecedents

In continuous inventory models [Anily, `2](https://www.tau.ac.il/~anily/publications/8.pdf)
bounds peak space by an average-volume term plus a correction for
order volumes. [Gallego, Queyranne and Simchi-Levi](https://ideas.repec.org/a/inm/oropre/v44y1996i4p580-595.html)
extend a peak-use bound to general policies in their economic order
quantity models. [Segev](https://arxiv.org/abs/2601.15068) studies
dynamic policies for economic warehouse lot scheduling. The
inventory analogy reverses time. A release acts like a replenishment.
The arguments above concern a fixed finite permutation with arbitrary
record widths, prescribed event times, separate per-run and pending
limits, and exact integer request counts.

The proof uses standard quadratic potential and Lagrangian ideas,
including the [lot-sizing envelope](pos-pool-bound.md#relation-to-earlier-work).
[Bounded inventory lot sizing](https://www.mdpi.com/2227-7390/9/6/689)
also has linear methods under suitable costs. The specific claims
here are the finite separable certificate, its expiry test for this
recurrence and the explicit separation from all fixed cut prices in
the stated forward model. The bound says nothing about query latency,
permutation choices, write reordering, spills or end-to-end speed.
