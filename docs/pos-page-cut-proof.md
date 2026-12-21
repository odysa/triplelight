# Exact simultaneous page prices for forward POS output

[Single-interval capacity](pos-irregular-page-proof.md) can be enforced
inside the vacancy-price calculation at no change to the ordering of
its candidate starts. More information comes from the actual number of
resident pages at selected events. A direct treatment appears expensive
because page rounding makes the price nonlinear in the start position.
The following reduction keeps **exact rounding** while avoiding a
scan of all possible starts at every terminal.

The [control protocol](pos-page-cut-protocol.md) uses the existing
forward model, including separate payload and directory pages, fixed
emission order within a run, and no recomputation. We relax the number
of slots and vector submissions. Prior work and the underlying use
of Lagrangian relaxation are discussed in the [byte
certificate](pos-pool-bound.md#relation-to-earlier-work).

## Exact interval price

Each rank $i$ has arrival ordinal $t_i$, payload $b_i$ and raw width
$x_i=b_i+36$. Split at every descent of $t_i$. Use an integer scale
$S=2^{46}$ per output pair. At each event charge $h_t\ge0$ per
resident byte. Put $H_i=\sum_{u<t_i}h_u$. Let $Q(s,i)$ be the exact
number of resident bytes from rank $s$ through rank $i$.

$$
Q(s,i)=512\left[
\left\lceil\frac{\sum_{r=s}^i b_r}{512}\right\rceil+
\left\lceil\frac{36(i+1-s)}{512}\right\rceil
\right].
$$

For $s<j$ require $Q(s,j-1)\le B$ under direct service and
$Q(s,j)\le B$ under staged service. Here $B=253{,}952$. These tests
are hereditary on subintervals. Let $a=1$ denote staged service
and $a=0$ direct service. The exact time price is

$$
T(s,j)=\sum_{i=s}^{j-1} Q(s,i)(H_{i+1}-H_i)
            +a\,Q(s,j)h_{t_j}.
$$

Each append pays for the retained prefix from its own event until
the next event of the same interval, excluding that next event.
At a staged terminal the entire appended interval pays once before
release. A direct terminal releases the prefix without adding any
charge that event. Delayed eviction can only increase compulsory
occupancy. A singleton always bypasses the buffer and pays zero.

Use the [inline vacancy functional](pos-irregular-page-proof.md#a-necessary-aggregate-inequality)
$F(s,j)$ with $\tau=0$ and the matching terminal rule. For a
nonnegative integer $p$ minimize $\sum(S+T+pF)$ over all candidate
partitions, keeping the above capacity tests. Subtract

$$
B\left(\sum_t h_t + 2p\sum_i x_i\right)
$$

from the minimum. The resulting $v$ certifies at least
$\lceil v/S\rceil$ pairs. In every feasible execution the charged
intervals at each event together use at most $B$ physical bytes.
The vacancy inequality holds simultaneously. Thus the total debit
dominates all time and vacancy charges of that execution, whose
partition is among the candidates.

At the prior inline rate and $h=0$, the exact cap can only improve
the earlier minimum because it removes infeasible alternatives.
For the fractional control, use raw $x_i$ bytes in $T$ and still
require physical interval feasibility. Every fixed vector $h$
gives a weakly stronger bound after replacing raw occupancy by
rounded occupancy. Different optimization trajectories may select
different vectors and can reverse that order in finite time.

## The nonsingleton Monge property

On the nonsingleton domain, the marginal cost of moving a terminal
from $j$ to $j+1$ is nonincreasing as the start moves right. For
the time term the difference is

$$
Q(s,j)(H_{j+1}-H_j-a h_{t_j})+a\,Q(s,j+1)h_{t_{j+1}}.
$$

All coefficients are nonnegative because the chronological price
difference includes $h_{t_j}$. Each occupied size is nonincreasing
in $s$. The same argument covers the fractional control.

For the vacancy term write $G_i=\sum_{t_r\le t_i}x_r$ and
$W_i=\sum_{r<i}x_r$. The [affine formula](pos-irregular-page-proof.md#linear-evaluation-for-one-price)
has mixed term $-2W_s(G_j+W_j+a x_j)$. All other terms depend
on only one endpoint. The expression in parentheses increases
because $W_j+a x_j$ is either $W_j$ or $W_{j+1}$. This proves
the property for $F$, hence also for their nonnegative combination.

**A necessary exception.** For three tiny frames arriving in order
take $h_1=1$ and all other prices zero. Each positive prefix uses
two pages. With staged service, changing $[0,1]$ to $[0,2]$ costs
zero extra time price. Changing $[1,1]$ to $[1,2]$ costs 1,024.
Including singletons in the same monotone envelope would be invalid.

The [partition solver](../bench/vldb/packed_study/page_cut/partition.rs)
keeps the singleton branch separate. Insert start $s$ only when
the first nonsingleton terminal $s+1$ becomes available. Add the
optimal prior partition cost to each start. Its marginal differences
are unchanged. For any older start, the preference for a newer one
is monotone in the terminal, and the older start expires no later.
Their switch therefore occurs at the first endpoint where the newer
one wins or the older one's first invalid endpoint, whichever comes
earlier. Binary search finds this endpoint.

The active list stores increasing switch positions. Insertions
remove later starts whose first use is wholly preempted by the
incoming start. Otherwise append the incoming start at its switch
or discard it if that switch falls outside its own validity.
Popping a front after its expiry or the next switch always leaves
a minimum. This is the standard ordered dynamic programming
argument applied to the exact rounded charges.

## Two weighted residue queries

Let $Y_i$ be the exclusive prefix sum of either body widths or
36-byte entries, and put $z_i=H_{i+1}-H_i$ for adjacent ranks of
the same chain. Set $z_i=0$ at chain ends. For page size $M$,

$$
\left\lceil\frac{Y_{i+1}-Y_s}{M}\right\rceil =
\left\lfloor\frac{Y_{i+1}}{M}\right\rfloor-
\left\lfloor\frac{Y_s}{M}\right\rfloor+
{\bf1}\{Y_{i+1}\bmod M>Y_s\bmod M\}.
$$

Multiply by $z_i$ and sum from $s$ to $j-1$. The first two
contributions are prefix differences. The last asks for the
total weight of remainders **strictly above** a threshold on a
rank interval. A persistent [binary
histogram](../bench/vldb/packed_study/page_cut/residue.rs) answers
it for each of the two columns. Every positive update at $M=512$
copies ten nodes. Two roots for the interval boundaries and nine
threshold bits suffice per query. The staged terminal surcharge
uses its exact size directly.

```mermaid
flowchart LR
    subgraph Previous
       A[Per-run cap minimum] --> B[Maximum of two bounds]
       C[Affine vacancy prices] --> B
    end
    subgraph Current
       D[Exact per-start expiry] --> E[Ordered nonsingleton starts]
       F[Body remainders] --> H[Exact price at a terminal]
       G[Directory remainders] --> H
       I[Vacancy term] --> H
       H --> E
       E --> J[Compare separate singleton]
       J --> K[Trace back chosen partition]
       K --> L[Chronological capacity residuals]
    end
```

Let $L$ bound the number of legal starts per endpoint. The 22-byte
minimum body gives $L\le 2+\lfloor B/22\rfloor$. One solve takes
$O(n\log(L+1)\log M)$ time and $O(n\log M)$ words. The two
histograms alone can require 320 bytes per frame for 16-byte nodes,
plus two root arrays. This control implementation caps each input
at 8,192 frames and makes no low-memory billion-scale claim.

## Finite search and independent checking

The [worker](../bench/vldb/packed_study/page_cut.rs) uses integer
projected supergradients. Traceback computes the exact chronological
usage minus $B$ as a supergradient for each $h_t$, and the excess
of the vacancy sum over its budget as a supergradient for $p$.
The worker checks that the direct chronological total exactly
matches the optimized interval objective. Negative gradients at
a zero price are clipped. The search scales the vacancy direction
by $4\sum_i x_i^2$, rounds its contribution to the squared norm up,
and uses the slack against a known feasible count. It projects time
rates to $[0,S]$ and the vacancy rate to $[0,2^{22}-1]$. The
[protocol](pos-page-cut-protocol.md) fixes the starting rates,
decay and 40-step limit. There is no convergence claim.

The [independent verifier](../bench/vldb/packed_study/page_cut_check.py)
takes each retained price vector and walks all legal intervals
forward, incrementing both charged and unrounded sizes directly.
It uses neither prefix histograms nor monotone pruning. Verification
is quadratic in the longest chain and intentionally restricted to
the controls. A separate small test enumerates simultaneous
partitions and checks both the minimum and physical bound.
