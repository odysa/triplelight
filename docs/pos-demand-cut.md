# When can shared POS frames reduce cold reads?

A smaller stored relation and a cheaper read are distinct objectives.
On two [YAGO projections and SP²Bench](../bench/results/system-yago-v8/)
we find a strict lower bound on the compulsory donor bytes of **every**
active placement in a bounded, adjacent whole-frame model. An exact
placement optimizer can still improve a joint storage and read objective.
A second, less constrained optimizer explains when a seemingly better
placement assumes reads that the bounded reader cannot perform.

The [implementation and reproduction protocol](../bench/vldb/yago_demand/)
are offline. This study changes no writer, reader, query planner or default.

```mermaid
flowchart LR
  subgraph Before
    L[One local POS frame] --> G[Independent price and gate]
    S[One scan] --> P[Ideal shared donor path]
  end
  subgraph After
    R[Verified POS and OSP geometry] --> X[All eligible projections]
    X --> Z[Universal cold traffic certificate]
    X --> Q[Weighted requests]
    Q --> A[Sparse directed cut]
    Q --> B[Capacitated chain optimization]
    A --> C[Reprice each placement with legal batches]
    B --> C
    C --> D[Primary reads and aligned alternatives]
    E[Independent tiny enumerator] --> A
    E --> B
    E --> D
  end
```

## 1. Units and permissions

Fix one SPO graph and its adaptive POS and OSP frame boundaries. A POS
frame stores $(p,o,s)$ rows. An OSP frame stores $(o,s,p)$ rows. Let
$L_i$ be the exact inline POS payload, $b_j$ the exact OSP donor payload
and $R=22$ the descriptor length in bytes. Offer $i$ exists only if
the entire POS frame is a contiguous interval of OSP rows after rotation.
It saves $s_i=L_i-R>0$ stored bytes and names one or two consecutive
donors. OSP and fixed directory costs are present in every placement.

A request is an ascending set of POS ranks, each read in full once.
Requests start cold and have nonnegative integer weights $w_r$ in
thousandths of a visit. Identical requests can be aggregated. Within
each request a primary extent is a maximal sequence contiguous in both
logical and physical order. An extent can be split into reads of at
most $C$ payload bytes. Each primary or donor call costs $c$ additional
byte-equivalents. Define $\ell_i=\sum_{r\ni i}w_r$ and
$g_i=(1000+\ell_i)s_i$. For a selected subset $X$ let $D_r(X)$ include
the donor calls and payload of request $r$. Before extra primary calls,
joint gain against all inline is

$$
G(X)=\sum_{i\in X}g_i-\sum_r w_r D_r(X).
$$

The gain is in thousandths of a byte. Subtract $1000\sum_{i\in X}s_i$
to isolate the read gain. Mandatory primary calls are fixed for a given
physical order. An untouched offer improves the storage term alone.
We separately reprice each physical order and its finite primary cap.

**Independent** service fetches each chosen offer separately. Its exact
choice is all positive margins $m_i=g_i-\ell_i(c+\sum_{j\in i}b_j)$.
Here and below $j\in i$ means $i$ names donor $j$. Ties may stay inline.

**Unrestricted** service knows the requested descriptors in advance,
sorts their donor union, may overread gaps, and retains donors until
their last use in that request. Reads have no donor cap. This gives
a lower cost bound and permits random access to the chosen bytes.

**Bounded** service allows only consecutive selected and requested
ranks on an authenticated continuation chain. Each junction joins
two full 256-row, positive-skip descriptors of one key. Their OSP
pairs overlap by exactly one donor. Both complete donor pairs must
be uniform in that key with strictly increasing subjects. Every batch
fits $K=16$ ranks and 12,342 distinct donor bytes fetched by this call.
Each planned batch must fit one logical and physical primary
extent even before imposing the primary byte cap. A single isolated
reference uses the ordinary whole-donor read. A carried pair still
needs its second donor, so every donor batch fetches fresh bytes.
Across batches on one uninterrupted chain either reread the common
donor or retain it. We test both. The latter matches the ability to
carry a checked lane in [the staged reader](https://github.com/odysa/triplelight/blob/277d036aadda85b91f7982d08c1be358a22bfc94/crates/triplelight-storage/src/disk_index/shared/seam.rs).
The model has perfect knowledge of these safe links. It excludes
speculative failed projections, raw staging across other keys, marks,
memo hits, cross-request caches and CPU charges. A result for this
model cannot establish a wall-time effect.

## 2. A universal cold-read certificate

Construct the graph of offers with an edge wherever they can reuse
a donor. We independently check that sorting by the first and last
donor gives a disjoint path forest. A donor occurs at most twice,
consecutive offers overlap in at most one donor and every repeated
donor corresponds to a path edge. This check includes short frames.
The geometry follows from disjoint full intervals of 256 rows
over 256-row donors in the usual case. Deleting edges gives the
bounded chains. In that model a donor shared across a deleted edge
is charged anew.

For a connected subpath $I$ define $B(I)$ as the sum of its distinct
donor bytes and $S(I)=\sum_{i\in I}s_i$. For a fixed request the
selected active offers decompose into maximal connected subpaths.
Each subpath must fetch at least its union. Across components these
charges add, either by disjointness or by the no-reuse rule at a
missing edge. Therefore

$$
\rho=\min_{I\ne\emptyset} B(I)/S(I)
$$

lower-bounds donor bytes per displaced byte for **every** active
subset. To attain this ratio, take a request containing the witness
interval, choose only its offers and read the shared donors once.
A fixed workload need not contain such a request. On a bounded chain this
attainment assumes carry. The same argument applies to free descriptors
by replacing $s_i$ with $L_i$. Even this extreme change leaves
$\rho>1$ in the bounded model on all three measured graphs.

A supplied ratio $p/q$ has a linear verification. Let
$a_i=q\sum_{j\in i}b_j-p s_i$. At the first offer set $v_i=a_i$.
Else let $b$ be the shared donor size on the previous edge and set
$v_i=a_i+\min(0,v_{i-1}-qb)$. Induction gives the minimum of
$qB-pS$ over all subpaths ending at $i$. A zero global minimum
certifies the ratio exactly. The [checker](../bench/vldb/yago_demand/demand_barrier.py)
also enumerates every subpath by explicit donor sets, retaining all
payload wins and the least additive excess.

### Total calls under bounded in-group reads

Require each donor batch to serve descriptors inside one primary
read. Carry may survive a primary boundary. Let $M=6171$ bound every
inline frame and $C=262144-12342=249802$ reserve a staging buffer
as in [the grouped fold](https://github.com/odysa/triplelight/blob/277d036aadda85b91f7982d08c1be358a22bfc94/crates/triplelight-storage/src/disk_index/reader.rs).
Suppose $K(M-R)\le C-2(M-1)$, which these parameters satisfy.

Consider one primary read served by $k$ donor calls. If $k=0$ it is
already inline. Otherwise restoring all its descriptors to inline
requires at most $C+kK(M-R)\le(k+1)(C-M+1)$ bytes. In a longest-prefix
packing every group except the last contains at least $C-M+1$ bytes.
Requiring $k+2$ groups would exceed that total. Thus at most $k+1$
inline primary reads suffice. Summing these local packings proves
that the minimum all-inline primary call count is no larger than
the combined primary and donor call count. The argument extends the
single-reference removal observation in the ordered placement study
to joint batches.

Consequently if $\rho>1$, any request using even one descriptor
costs strictly more to read at **every nonnegative call price** under
bounded service. For each fixed physical order the inequality is
strict on a workload if a positive-weight request uses a descriptor.
An idle descriptor can tie read cost.

### A stronger result on the two YAGO projections

Under unrestricted service one call can cover donors used by several
primary reads. The previous charging argument no longer applies.
For these two graphs every connected donor path is also contiguous
in logical and physical POS order for both placements. The following
two inequalities hold for every subpath.

$$
|I|R<C-M+1,\qquad S(I)\le C-3(M-1).
$$

Start with a minimum longest-prefix primary packing and restore one
active connected component to inline. It touches at most two primary
groups because any group strictly inside it would exceed its original
width. For $j\in\{1,2\}$ affected groups, their new total is bounded by
$jC+S(I)\le(j+1)(C-M+1)$. Repacking them takes at most one extra
group. Recompute a minimum packing after each restoration. Other
active components remain contiguous, so induction pays at most one
extra primary call per component.

For $r>0$ components at least one cold donor call is unavoidable.
Hence at most $r-1$ total calls can be saved. On compact every
connected subpath pays at least 288 extra bytes. On expanded exactly
one subpath costs less than 256 extra bytes, and it costs 231 extra
bytes. Disjoint components include that exception at most once.
In both graphs the compulsory payload increment exceeds $256(r-1)$.
Thus unrestricted cold reads also lose for every active request
when $0\le c\le256$. This second certificate fails on SP²Bench.
The [witnesses](../bench/results/system-yago-v8/README.md) show why.

## 3. A sparse cut for unrestricted reads

The reduction uses classical shared-cost selection and graph-cut
representability. See [Hochbaum's survey](https://doi.org/10.1287/mnsc.1040.0242)
and [Kolmogorov and Zabih](https://www.cs.cornell.edu/~rdz/Papers/KZ-PAMI04.pdf).
The earlier [single-scan model](../bench/vldb/sp2/donor-selection.md)
admits a two-state path recurrence. Multiple overlapping requests couple
their choices through one stored descriptor vector.

Create a choice node $x_i$ with a source arc of capacity $g_i$.
For each request, list only donors named by eligible offers in that
request. Create one node $y_j$ per distinct listed donor. Force a
selected $x_i$ to activate each of its required $y_j$ with an arc of
capacity $1+\sum_i g_i$. Cutting all choices is cheaper than violating
an implication.

Let $h$ equal the smaller of $c$ and the byte gap after the previous
listed donor, or $c$ for the first. Give $y_j$ a sink arc of capacity
$w_r(b_j+h)$ and, if there is a predecessor, a backward arc to it of
capacity $w_r(c-h)$. An active donor pays $b_j+c$ when its predecessor
is inactive and $b_j+h$ when both are active, before weighting.
Activating an optional intervening donor can bridge two stretches.
Every unlisted gap has already been minimized by taking its bytes or
one more call. The minimum cut therefore costs $\sum_i g_i-\max_X G(X)$.
The graph is linear in choices, listed donors and demand incidences.
No dense product of requests and the full OSP directory is needed.

A hard group cap can break submodularity. Take $K+1$ successive pairs
of 40-byte donors, call price 1 and a nonbinding byte cap. For the
first and last $K$ offers, the sum of the union and intersection costs
exceeds the sum of their separate costs by 41 without carry and 1
with carry. This holds for $K=2$ and $K=16$. Partial minimization
over auxiliary cut bits preserves submodularity by applying the
inequality to optimal extensions. These bounded costs therefore
cannot generally be encoded by one such cut in the natural choice
bits. The unrestricted solution can incur a loss when repriced.

## 4. Exact bounded placement

On one chain let $H(a,b)$ be the maximum discount from independent
donor reads if every rank in $[a,b)$ is active. Inside a batch the
discount at a junction is one call plus the shared donor. Across
batches it is zero or the donor alone, according to carry. A partition
into feasible batches determines the total discount. Empty and
singleton intervals have zero discount.

**Common requests.** When every nonsingleton request on the chain
covers it completely, all can use one partition. Keep the best prefix
score and the best prefix score ending in a selected rank. Either
leave the next rank inline or end a batch of at most $K$ ranks there.
Add the margins of its ranks and the common weight times the internal
discount. A carried first donor requires the second predecessor state
and reduces the tested payload accordingly. The optimum follows by
removing the final batch. This takes $O(nK)$ time and $O(n)$ space
on $n$ offers. Per-rank singleton requests already affect margins.

**Overlapping requests.** Split each request at missing links and
aggregate identical subspans. For a selected maximal run $[a,b)$ the
total weighted discount is

$$
J(a,b)=\sum_{[u,v)} w_{uv} H(\max(a,u),\min(b,v)).
$$

Use zero for empty intersections. With margin prefix sum $P$ and
$D(0)=0$, the best placement before rank $b$ satisfies

$$
D(b)=\max\left(D(b-1),
\max_{a<b}\{D(\max(0,a-1))+P(b)-P(a)+J(a,b)\}\right).
$$

The first term leaves the last rank inline. The second term prices its
entire selected run. Requiring a missing rank before the run separates
all requests in both directions. The traceback recovers the placement.

A direct implementation would revisit every demand per interval.
Instead define $\Delta H(a,b)=H(a,b)-H(a+1,b)-H(a,b-1)+H(a+1,b-1)$,
and similarly for $J$. Then

$$
\Delta J(a,b)=\Delta H(a,b)\sum_{u\le a,\ v\ge b} w_{uv}.
$$

Each clipped interval missing either endpoint cancels in pairs. Each
remaining interval contributes exactly the unclipped difference.
Update the weight mass by removing expired spans at each new right
endpoint and taking a prefix sum over starts. Reconstruct $J$ using
the previous column and descending left endpoints.

For a fixed $b$, compute $H(a,b)$ by removing the first batch $[a,t)$.
Write $Q$ for the prefix sum of junction discounts including each
rank's left donor and one call. The internal reward is $Q(t)-Q(a+1)$.
The remaining suffix at $t$ may carry a donor across that batch
boundary. In this suffix state add the incoming donor saving when
allowed and omit its size from the first read. For each of the fresh
and incoming states, feasible $t$ form an interval whose upper limit
never increases as $a$ decreases. Maintain a decreasing queue of
$Q(t)$ plus suffix value. Adding $t=a+1$ can discard dominated larger
endpoints because the new endpoint remains feasible at least as long.
Each endpoint enters and leaves at most once per column. Thus with
$m$ aggregated subspans, the general optimization costs $O(n^2+m)$
time and $O(n+m)$ space after request preparation. The two solvers
and a separate fixed-placement partition scorer agree on the common
panels. Tiny tests additionally enumerate all donor supersets and
partitions.

**Greedy scheduling.** With carry, each selected run pays each donor
once. After the first read each successive rank contributes exactly
one new donor. A longer feasible first batch can only shorten the
remaining suffix, so longest-prefix service minimizes calls for the
fixed placement. The argument applies again at every mandatory primary
break with carry preserved. Without carry a split duplicates a variable
donor size. The tested chain of donors 40, 30, 70 and 40 with two ranks
per batch and price 10 costs 270 under longest-prefix service and 230
under the best partition. Carry costs 200.

## 5. Coordinating primary reads

The bounded optimizer minimizes $F$, the storage, weighted primary and
bounded donor costs including mandatory primary calls but omitting
extra primary splits. For each primary extent lock every planned donor
batch into one indivisible primary unit. Its POS width is at most
$KR=352$. Other frames remain individual units. Carry can cross
primary boundaries. A longest-prefix primary packing over these units
preserves the entire donor schedule. We also reprice the alternative
of ordinary primary reads followed by forced donor splits.

Let $M'$ bound a locked unit or a single selected primary frame and let
$U$ be the maximum over ranks of the sum of weights of extents
containing that rank strictly before their last position. A rank can
be final in one extent and charged for continuation in another.
Every group ending in an overflow holds at least
$C-M'+1$ bytes that can pay for its following call. Their weighted sum
is at most both $U$ times stored POS bytes and all weighted primary
bytes. Every rank in a group closed by capacity precedes a later
rank in that same extent. The smaller bound is at most $U/(1000+U)$ times the storage
and primary term in $F$. Since all other charges are nonnegative,
the aligned schedule has ratio at most

$$
1+\frac{Uc}{(1000+U)(C-M'+1)}
$$

to the optimal jointly capped layout in the same order and permission
model. This extends the [interval bound](../bench/vldb/packed_study/interval_bound.py)
by locking the chosen donor batches. The result is conditional on
exact minimization of $F$. Ratios for a fixed arbitrary placement
bound its own overflow cost only. The published audit checks all
integer inequalities and separately enumerates small cases with
both primary and donor splits. The finite joint optimizer can still
choose a different layout.
