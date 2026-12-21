# Where are verified ranks worth keeping?

This note studies the static placement of the bounded gap records in
[the exception-list experiment](packed-exceptions.md). It extends the
[ordered donor bound](packed-access-proof.md) and the
[trimming argument](packed-verified-ranks.md#trimming-bound).

Placement has complementary effects. For one full request over four
ranks, caching rank 2 alone changes no read. Once rank 1 is cached,
adding rank 2 shortens the physical interval. Ranking slots by
individual savings can miss this effect.

[Andrews and Munagala](https://scholars.duke.edu/publication/852883)
studied interval caching for multimedia streams with a peak-miss
objective. Dynamic programming over ordered boundaries has many
precedents. The result below concerns a specific physical cost, where
end trimming hides a stored interior rank until the surrounding
unresolved ranks change. It makes no online competitive claim.

## Model

Fix one physical chain of $n$ complete two-donor references satisfying
the [canonical grouping conditions](packed-access-proof.md#ordered-two-donor-partition-theorem).
Each request is a weighted interval. Weights are positive multiplicities.
There is no incoming lane at the start of a request. A previously
verified rank costs an integer number of slots to pin. Some are free
and others cannot be pinned. These eligibility facts, storage costs,
request windows and the order of row IDs are fixed. The cache contents
are chosen once before the requests. Ignore hash conflicts.

The reader drops pinned ranks consecutively at both ends and reads
the remaining interval. Number physical ranks $1,\ldots,n$. A request
can include position $0$ or $n+1$ as a mandatory unpinned local neighbor
to block trimming at that end. Such neighbors have fixed costs outside
the objective. If no unpinned position remains, there is no read.

```mermaid
flowchart LR
    W[Weighted intervals] --> N[Counts covering pairs of positions]
    F[Verified dense ranks] --> V[Potential misses in order]
    S[Exception eligibility and prices] --> V
    D[Donor sizes and retries] --> C[Cost of one surviving interval]
    C --> A[DAG arcs between consecutive misses]
    V --> A
    N --> A
    A --> O[Minimum bytes at each slot budget]
```

## From raw requests to a path

Let donor lengths be $d_0,\ldots,d_n$, and let $f_i$ indicate that
projection of reference $i$ requires an ordinary retry. Define a body
cost and a start cost for every physical position.

$$
w_i = 22 + d_i + f_i(d_{i-1}+d_i),\qquad h_i=d_{i-1}.
$$

The two exterior guards have zero body and start cost. The 22 bytes
are the POS descriptor. Active projection pays the second donor at
each position and the first donor at the start. The grouping theorem
proves these are all the primary bytes on a canonical chain except
for a possible forced seam. When $n=2$, projection of rank 1 fails
and $d_0+d_1+d_2>12342$, set $\delta=d_1$. Otherwise set $\delta=0$.
A residual interval pays $\delta$ only if it covers both physical
positions 1 and 2. On a longer chain every two-position subinterval
contains at most one exterior donor, so the bound
$6171+2\cdot2075<12342$ rules out this extra cost.

Let $U$ be the sorted unpinned positions including the two optional
guards. Work with the subsequence inside each request. The reader
pays for the span between its first and last unpinned elements.
For $u\le v$, write $N(u,v)$ for the weight of requests containing
both. Use $N(v)=N(v,v)$.

**Placement theorem.** The exact static minimum requested bytes at
budget $K$ is the shortest path in a resource-constrained DAG. Its
vertices are the positions that can remain unpinned, plus exterior
source and sink vertices. An arc from $u$ to $v$ pins the optional
positions strictly between them, spending the sum of their prices.
An arc cannot jump over a mandatory miss. Add, on arrival at $v$,

$$N(v)(w_v+h_v).$$

For two real vertices including guards, add the following correction
on the arc, with indicator brackets.

$$
N(u,v)\left(
\sum_{u<i<v}w_i-h_v+[u=0]h_1+[u\le 1<v]\delta
\right).
$$

The source and sink have no arc correction. The sink has zero arrival
cost. Freely pinned positions remain in the body sums.

**Proof.** Each placement orders its misses and therefore defines a
unique source-to-sink path. Conversely every allowed path pins exactly
the positions skipped by its arcs. Costs in slots agree. For a single
request, all selected misses inside it are consecutive on this path.
Their arrival charges pay each miss's own body and a provisional start.
Every consecutive pair pays for all intervening bodies and removes
the second position's provisional start. The first physical rank
therefore keeps its start, or receives $h_1$ from the leading guard.
A guard alone costs zero. A residual covering the exceptional seam
crosses it exactly once. Thus the path pays the true physical bytes
for the request. Summing these charges over the multiset gives the
stated $N$ coefficients. Minimizing over feasible paths proves the claim.

The [reference implementation](../bench/vldb/packed_study/patch_oracle.py)
removes free proofs from the vertex list, keeping their payload in
prefix sums. With $m$ remaining vertices, an arc can skip at most
$K$ paid vertices. A sweep of request starts and ends computes only
the $O(m(K+1))$ relevant counts. Dynamic programming processes each
arc at each possible spent budget. With $q$ weighted windows it uses
$O(n+q\log(m+1)+m(K+1)^2)$ time and
$O(n+q+m(K+1))$ space. Multiple independent chains can share a total
budget via a minimum-cost convolution of their curves.

## Independent checks and a post hoc capacity study

A separate evaluator enumerates placements and solves the grouped
read partition for every residual interval. All 13,032 budgets across
2,844 small instances agree. The cases include guards, both endpoint
success states and a forced extra donor. A second check exercises
96 seeded variable-price workloads with overlapping intervals.

On the warm SP² full-prefix scan, each of the 24 complete logical
prefixes has one independent physical chain. The archive records
whether a neighboring inline frame prevents trimming at either end.
Dense ranks are free here because the bitmap is already present.
Each of 128 possible exception records costs one additional slot.
The table excludes 3,506 bytes of unrelated inline payload.

| Available slots | Minimum shared payload | First eligible ranks in order |
|---:|---:|---:|
| 0 | 19,372 | 19,372 |
| 1 | 18,771 | 19,140 |
| 8 | 16,987 | 17,849 |
| 16 | 15,593 | 16,714 |
| 32 | 13,192 | 15,007 |
| 64 | 8,786 | 11,164 |
| 80 | 6,658 | 8,913 |
| 96 | 6,658 | 6,890 |
| 128 | 6,658 | 6,658 |

The two endpoint budgets match the measured shared bytes. Intermediate
budgets are calculations. Only the fixed table was run. The optimum
saturates at 80 records. The other 48 are unreachable in this workload
because a full nonborrowed rank blocks each exit. A different selection
of query windows could use them.

This objective omits the initial proof construction, warm-up order,
finite hash probes, eviction, simultaneous workers, directory traversal,
other stores, clocks and operating system caching. Position weights do
not optimize the number of requests. A cache chosen for a different
workload can perform worse. The oracle does not justify enabling a
runtime policy.
