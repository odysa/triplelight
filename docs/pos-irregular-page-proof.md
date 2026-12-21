# Pricing irregular POS completions under separate page allocation

For a fixed placement and completion order, how few paired writes
could any forward emitter use? This analysis handles variable frame
widths and arbitrary interleaving of ascending chains. It extends the
[finite page rule](pos-page-prices.md) to irregular inputs by relaxing
the page rounding inside the price calculation. An independent pass
preserves the exact **per-run** page constraint as a separate lower
bound. We make no assumption of independent occupancies across runs.

The argument uses the quadratic potential and expiring affine
envelopes in the [departure certificate](pos-departure-proof.md).
The changes are a per-prefix directory floor, a distinct final
append requirement and a second verifier using actual terminal ranks.
The [protocol](pos-frame-transfer-protocol.md) fixes the two
accounting rules and the two terminal modes.

## Physical and virtual occupancy

Let $B=496\cdot512$ bytes. A pending run holding $k>0$ frame bodies
of total size $b$ occupies separate pages for payload and directory.

$$
P(k,b)=512\left(\left\lceil b/512\right\rceil+
                 \left\lceil36k/512\right\rceil\right).
$$

Each pair writes one contiguous interval of logical ranks whose
arrival times strictly increase. End each run at its own final
arrival. Delaying a finished run only adds occupancy. The lower
bound relaxes the 96 simultaneous slots, the number of views per
call and CPU work. Each feasible execution must still pay for
at least one payload operation and one directory operation per pair.

For body width $c_i$ define a virtual increment $x_i$ and a fixed
positive-prefix charge $\tau$. The two accounts are

| Account | $x_i$ | $\tau$ | Virtual bytes for $k>0$ |
|---|---:|---:|---:|
| Inline bytes | $c_i+36$ | 0 | $b+36k$ |
| Directory floor | $c_i$ | 512 | $b+512$ |

The empty prefix pays zero. For either account a positive prefix
occupies $q=\tau+\sum x_i\le P(k,b)$ virtual bytes. At one event let
$V$ be the prior virtual occupancy, $y=B-V$ the prior vacancy and
$\Delta$ the change in virtual occupancy. Write $e$ for required
starting vacancy and $D_i=x_i+\tau$ for the event weight.

| Event | $\Delta$ | $e$ |
|---|---:|---:|
| First retained body | $D_i$ | $D_i$ |
| Later retained body | $x_i$ | $x_i$ |
| Singleton | 0 | 0 |
| Direct terminal | $-q$ | 0 |
| Staged terminal | $-q$ | $x_i$ |

A staged terminal must fit the whole appended run before release.
A direct terminal has separate views of its final input. In all
cases $y\ge e$ follows by comparing **total** physical and virtual
occupancy before release. Comparing their incremental page counts
would be unsafe because one append can use prior page slack.

## A necessary aggregate inequality

Define the transition price
$\phi=\Delta^2+2(D_i-\Delta)e$. Since $D_i\ge\Delta$,

$$
2D_i V+\phi\le 2D_i B+(y-\Delta)^2-y^2.
$$

Vacancy returns to $B$ at the end. Hence for the entire schedule
the sum of charges on the left is at most $C=2B\sum_i D_i$.
This inequality permits overlapping prefixes. The occupancy term
is linear in their sum, and only the current interval changes at
an event.

Let $G_i$ be the sum of weights in **arrival order** through the
arrival of rank $i$. Split logical rank order at each decrease of
$G_i$. For a candidate interval from $s$ to $j>s$ inside one chain,
put $q_i=\tau+\sum_{r=s}^i x_r$, $q=q_{j-1}$ and $d_j=x_j$ in staged
mode or zero in direct mode. Require $q+d_j\le B$. Its complete cost is

$$
F(s,j)=2\sum_{i=s}^{j-1}q_i(G_{i+1}-G_i)
 +\tau^2+\sum_{i=s}^{j-1}x_i(x_i+2\tau)
 +q^2+2d_j(D_j+q).
$$

The first term bills occupancy after each retained event through
the next event of the same run. The extra $\tau^2$ comes from its
first append. The final two terms pay for release. A singleton
always has cost zero.

Set $S=2^{46}$. For integer $p\ge0$ minimize $\sum(S+pF)$ by
independent interval partitioning within each chain. Subtract $pC$
once after summing the minima. Denote the result by $v(p)$. For any
feasible schedule with $R$ runs, $v(p)\le SR$. The integer bound is

$$
R\ \ge\ \max\left\{r_P,\ \left\lceil\max_p v(p)/S\right\rceil\right\}.
$$

Here $r_P$ uses physical per-run capacity alone. Taking the longest
legal prefix greedily gives its exact minimum. A longer prefix can
replace the first interval in an optimum and shorten or delete some
following intervals. The remaining suffixes are legal by hereditary
feasibility. The same proof applies right to left and to virtual
capacity. Let $r_V=v(0)/S$.

The all-singleton partition ensures $v(p)\le nS-pC$. If $C>0$ it
suffices to search $0\le p\le\lfloor(n-r_V)S/C\rfloor$. At $C=0$
the empty schedule is exact. Each minimizing partition supplies a
supporting line for the concave function $v$. If the minimizing
partition uses $R_p$ runs at $p>0$, the slope of its supporting line
is $(v(p)-S R_p)/p$. Binary search uses its sign.
An independent check at $p$ and its adjacent nonnegative integers
certifies maximality on the integer grid. No claim is made that
this grid maximizes the continuous relaxation.

## Linear evaluation for one price

Within a chain define the exclusive prefixes

$$
W_s=\sum_{i<s}x_i,\qquad A_s=\sum_{i<s}x_iG_i,\qquad
T_s=\sum_{i<s}x_i(x_i+2\tau).
$$

Write $f_s$ for the optimal charge through rank $s-1$, with zero
initial value. For $s<j$ introduce a candidate affine function

$$
I_s-W_s X,\qquad
I_s=f_s+p[2(A_s-\tau G_s)-T_s+W_s^2+\tau^2].
$$

Put $Q=W_j+\tau$ and $X=2p(G_j+Q+d_j)$. The nonsingleton branch is

$$
S+p[2(QG_j-A_j)+T_j+Q^2+2d_j(D_j+Q)]
 +\min_{s<j\,:\,Q+d_j-W_s\le B}(I_s-W_sX).
$$

This expansion uses $q=Q-W_s$. Compare against $f_j+S$ before
inserting the new start $j$. Both $X$ and $Q+d_j$ are monotone
despite variation in terminal widths. In staged mode $W_j+d_j$
equals $W_{j+1}$. Each line expires at the first terminal violating
the cap, found by a second forward pointer.

The [primary worker](../bench/vldb/packed_study/writer_forecast/price/rounded.rs)
uses the [expiry-aware intersection test](pos-departure-proof.md#exact-evaluation-at-given-prices).
For consecutive starts $a,b,c$, delete the middle line only when
the ordinary crossing order permits it **and** $c$ beats or ties $b$
at the first expiry of $a$, if any. The usual crossing test covers
queries while $a$ remains legal. Monotonicity maintains the second
condition thereafter. Each line enters and leaves once. The cost is
$O(n)$ per positive price with at most $2+\lfloor B/22\rfloor$
live starts. Equal placements share one solve only if their selected
descriptor sets agree at every observed decision mask.

For $n\le2^{23}$, event weights lie between 58 and 6,683, so
$W_s,G_s<2^{36}$ and $p<2^{22}$. Nonnegative costs and the singleton
option give $0\le f_s\le nS$. Thus intercept magnitudes are below
$2^{97}$. In a crossing test adjacent live weights differ by at most
$B<2^{18}$, so cross products have magnitude below $2^{116}$.
Signed 128-bit calculations suffice.

## Verification and limits

```mermaid
flowchart LR
    J[One compressed frame journal] --> R[Validate permutation and six decisions]
    J --> A[Forward starts and affine expiry]
    J --> D[Backward capacities and discrete terminal search]
    A --> P[Selected integer rates]
    P --> D
    D --> N[Neighbor support values]
    R --> H[Check input hashes and transfer]
    N --> H
    U[Feasible rounded schedules] --> H
```

The [second worker](../bench/vldb/packed_study/page_verify.rs)
uses a distinct area sum, $\sum_{i<j}W_{i+1}(G_{i+1}-G_i)$, and
evaluates intervals directly from prefix differences. At each
terminal it keeps a list of candidate starts with their first
winning terminal and last legal terminal. A newer start expires
no earlier. Its cost minus an older start's cost is nonincreasing
by the affine formula. Binary search on real event indices locates
the first cheaper or equal endpoint, allowing the older start's
expiry to force the switch. If this switch precedes the older
start's first use, remove the older start and compare again.
Thus the list describes the minimum on all future legal endpoints.
The lookahead and candidate list each have the same finite width
bound. Each verification takes $O(n\log(B/22+2))$ time.

The [direct interval checker](../bench/vldb/packed_study/page_interval.py)
walks all starts without pruning on cost. Its differential tests use
empty, singleton, regularly spaced, long, heavy and irregular inputs.
The [small tests](../bench/vldb/packed_study/test_page_interval.py)
also enumerate all permitted splits for every five-rank permutation
with three possible widths under a three-page cap. These checks
test numerical and physical feasibility independently.

A tighter bound can quantify room for improvement in a writer only
under matching assumptions. The equal-slot implementation reserves
bytes differently. A schedule with more slots, shared pages,
cross-run packing, different terminal service or a different order
requires a fresh argument. A pair is a logical output unit. Vector
fragmentation, partial writes, allocator traffic and device I/O are
outside this lower bound.
