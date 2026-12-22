# Hidden demand with one retained arrival per endpoint

Consider a sparse table of demands whose first cells form a
perfect matching. Each endpoint is charged once, at its first
partner, and refunded at its final real partner. A payment and
a refund on the same cell still need space on the trial.

Even the complete opening and ending coordinates, all fees, all
degrees and all paid BFS histories can leave a linear uncertainty
in the optimum. In the family below, `k` hidden bits with `t` ones
give exactly

```text
rows = columns = 4k+7
true demands = 10k+13
total purchased BFS events = 8k+14
minimum peak retained arrivals = t+4.
```

This strengthens the [longer traversal construction](crj-lifetime-arrivals.md)
for the information question. Here the graph, the support and
the **entire paid event history** all have linear size. One
common reached marker suffices for every pair. The comparison is
among ordered retained-tape schedules. Alternative query plans may
prove all pairs through that common marker without any retained
tapes.

The [two-occurrence reduction](crj-lifetime-channels.md) establishes
an exact hardness result for ordered queues with many independent
lines. It also separates the queue charge from endpoint trial peaks.

```mermaid
flowchart LR
    subgraph Before
        A[Open a private prefix] --> B[Deep paired extension]
        B --> C[Separate terminal refunds]
    end
    subgraph After
        D[First partners form a matching] --> E[One arrival per endpoint]
        F[Unpaid interior switches] --> G[Ordering constraints]
        G --> H[Optimal peak]
        E --> H
    end
```

## A fixed traversal on any mutual-first support

Use a query with three fixed, distinct predicates.

```sparql
SELECT (COUNT(*) AS ?count) WHERE {
  ?s <urn:a> ?w .
  ?w <urn:b> ?t .
  ?s <urn:p>+ ?t .
}
```

For any square support of real cells with a mutual-first
perfect matching, create disjoint source and target terms
in the given orders. In row-major order, allocate one private
witness term per real cell. Insert its two tag edges for
`a` and `b`.

Use the same `p` graph for every support of a given dimension.
Each source points to a common hub and its own private leaf.
Each target has the common hub and a private predecessor. Give the
hub the lowest ID. Every demanded source and target has a list
of length two, and the private second entries keep their roles
distinct under equality of complete neighborhoods.

Use the [retained positive BFS model](crj-lifetime-hubs.md)
with direct hits, exhaustion and literal meetings. Serve each
real cell once, in increasing partner order on each axis. At a
matched cell both clocks are fresh. Pay one round, reaching the
hub twice. Every other cell has already paid on both sides
and succeeds by that meeting without another event. Refund each
clock after billing its last trial. The answer is the number of
real cells. The paid pivot histories, sorted by pivot ID, are
fixed by the matching. Their execution order may vary. Only
distinct positive entries on resident tapes count toward the
peak. The directory, tape headers, pending work, trial probes
and any log used for verification are excluded.

## A family with hidden interior cells

Take `k≥1`, `g=k+2`. All families use increasing subscript order.
The following are the two full orders. The last column is `B`
and the last row is `R`.

```text
rows     B₀, X₀, S₁…Sₖ, J₁…Jₖ, A, G, F₁…Fₖ, L₁…L_g, R
columns  A₀, G₀, R₀, Z₁…Zₖ, W₁…W_g, H₁,D₁,…,Hₖ,Dₖ, X, B
```

The first partners are mutual. Include these matched cells.

| Rows | First columns |
| --- | --- |
| `B₀, X₀` | `B, X` respectively |
| `A, G, R` | `A₀, G₀, R₀` respectively |
| `Sᵢ, Jᵢ, Fᵢ` | `Hᵢ, Dᵢ, Zᵢ` respectively |
| `Lⱼ` | `Wⱼ` |

Other than these matches, include exactly the following cells.

1. The distinguished cell `(A,B)` and the ending `(G,X)`.
2. For `j=1,…,g`, the two cells `(Lⱼ,B)` and `(R,Wⱼ)`.
3. For `i=1,…,k`, the two cells `(Fᵢ,Dᵢ)` and `(R,Hᵢ)`.
4. For each one bit `i` include `(A,Hᵢ)` and `(G,Dᵢ)`.
   For each zero bit include `(A,Dᵢ)` and `(G,Hᵢ)`.

There are `4k+7` matched and `4k+2g+2` other cells.
Every switch in item 4 lies strictly inside both ordered lists.
At each bit two adjacent rows exchange a pair of adjacent
columns. Every first and last partner and every list length
is fixed.

## Why at least `t+4` entries must coexist

Call the purchases at `(Lⱼ,Wⱼ)` low purchases. On the trial
`(A,B)`, all `t` selected columns `Hᵢ` must already have
opened. None can have closed if any low purchase remains.
Indeed, closing even one `Hᵢ` requires row `R` to have passed
every `Wⱼ`. Also every previously purchased row `Lⱼ` is still
live on this trial since its ending on column `B` is later.

* If all low purchases precede `(A,B)`, consider the last one.
  All `g` low rows and the newly purchased low column are live.
  A previous low column is either still present, or has
  finished via row `R`. In the latter case `R` remains live
  since some low purchase was outstanding. This gives `g+2≥t+4`.
* If exactly one low purchase follows `(A,B)`, the trial
  at `(A,B)` bills the `t` selected high columns,
  `g−1` low rows and both `A,B`. Since `g≥3` this suffices.
* If at least two low purchases follow, consider the second.
  No high column has yet closed and `B` must still be present
  until even this new row finishes. The first such purchase
  still has its low column or else row `R` is present. Include
  both new entries on this trial for a total of at least `t+4`.

The extra entry in the first and third cases uses the actual
ending order. It would be unsafe to refund a column before
serving its real terminal partner.

## A matching order

In this description opening a role means serving its mutual
first cell. Include both entries on the opening trial. The
singleton partner of every such role drops immediately except
on a low purchase, where both roles continue.

1. Open `A`. For each bit in order, on a one open `Hᵢ` and
   serve `(A,Hᵢ)`. On a zero open `Dᵢ` and serve `(A,Dᵢ)`,
   then open `Fᵢ` and serve `(Fᵢ,Dᵢ)`. Only the selected high
   columns stay active alongside `A`. During a zero bit at
   most three extra entries coexist, including the temporary
   partner `Zᵢ`. Open `B` and serve `(A,B)`, releasing `A`.
2. Open `R`. For each `j` purchase `(Lⱼ,Wⱼ)`, then serve
   `(Lⱼ,B)` and `(R,Wⱼ)`. Each purchase sees the `t` selected
   columns, `B,R` and both new entries. Each low pair has
   retired before the next purchase. The last row also ends
   column `B`.
3. Open `G` and process high pairs in order. On a zero open
   `Hᵢ` and serve `(G,Hᵢ)` then `(R,Hᵢ)`. On a one, first
   serve `(R,Hᵢ)` to release a selected column. Then open
   `Dᵢ`, serve `(G,Dᵢ)`, open `Fᵢ` and serve `(Fᵢ,Dᵢ)`.
   The early release on a one leaves room for all three
   temporary entries. End by opening `X` and serving `(G,X)`.

Every row and column sees its own partners in order. Only
`A` and `G` compete for the switch positions and each high
or alternate target uses exactly one of the two. The maximum
in step 2 proves attainment. Since the graph and matching
are known, the schedule can be generated using two sequential
passes over the bits.

**Two fixed sweeps.** In row-major order the first two rows
leave `B,X` active. Then all `2k` columns `Hᵢ,Dᵢ` open.
Preparing `A` brings the peak to `2k+4`. Preparing `G` repeats
it. When the low rows start, only `k` high columns remain
along with `B`. The last low purchase reaches `k+g+2=2k+4`
again. In column-major order the first columns leave `A,G,R`
and all `k` rows `Fᵢ` open. Low columns add the `g` low rows.
The first high purchase attains `k+g+5=2k+7`. Each remaining
high group releases its `Hᵢ` before purchasing `Dᵢ` and then
releases its `Fᵢ`. Neither sweep price depends on a bit.

## Limits on estimating the peak

Grant the complete `a,p` relations and all the common information
above. The only additional information available before estimating
is a membership test or sorted neighbor at one rank in either
direction of `b`, or the corresponding probe of the demand.
Each bit swaps two tag destinations. Those two outgoing and
two incoming positions are fixed and disjoint from all other
switches. Each probe reveals at most one bit, and one membership
test at `(A,Hᵢ)` suffices for bit `i`. Even supplying the two
fixed sweep prices changes nothing.

Consequently the [exact point-read bounds](crj-lifetime-unpriced.md#one-hidden-bit-per-point-read)
apply with baseline four and increment one.

* For two-sided multiplicative error `R≥1`, deterministic worst
  depth is `max(0, k−floor(4(R²−1)))`. With `a` ones observed
  and `u` bits unknown, a common answer exists precisely when
  `4+a+u≤R²(4+a)`. The zero transcript is hardest.
* For exact recovery with error probability at most `ε` on
  every input, worst expected depth is `max(0,k−ε(k+1))`.
  This follows by the linked uniform-population argument since
  recovering the price is equivalent to recovering `t`.
* For any fixed `R` choose a constant integer `L>4(R²−1)`.
  For `k≥L` the all-zero mask and every mask of weight `L`
  require disjoint answer intervals. Coupling the coins on
  zero and a uniformly hidden `L`-set shows that at least
  `(1−2ε)k/L` expected tests are required at zero for
  `ε<1/2`. A zero path testing `q` distinct bits hits that set
  with probability at most `qL/k`.

The lower bounds concern point access before scheduling. A summary
of the hidden positions, a whole-posting read or the observation
of service decisions supplies different information.

## Independent check via sets of first cells

For any mutual-first product, process paid cells in an arbitrary
order. After each purchase take every enabled unpaid cell until
none remains. This can only decrease the peak for that paid order.
The extra cells are free, advance no paid tape and can only
expedite refunds. If `S` is the set of completed purchases, the
served cells after such a closure are exactly those whose paid
predecessors, including themselves if paid, all belong to `S`.
Topological induction proves both directions.

Propagate the required bit sets in row order by taking the union
at the two immediate predecessors and adding the current purchase
if any. For every charged endpoint record the set on its final
cell. At `S` precisely the already purchased endpoints whose
final sets still contain a missing purchase remain. The next
purchase adds two on trial, before any closure. This gives an
independent subset search rejecting the budget one below the
claim. It uses only the requested cells and their firsts.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_gate_checks
```

The [checks](../bench/vldb/crj/rectangle_proof/lifetime_gate_checks.py)
cover all 254 masks for `1≤k≤7`. Each verifies literal closure
and then replays all three orders in each of six projections,
4,572 runs in all. The verifier checks the joined requests,
the count, every event, every paid position, the partner orders,
each final release, and the hidden rank positions. It rejects
30 smaller budgets by visiting 419,494 subsets, and verifies
the exact peak on six inputs by searching ideals of the full
request DAG.

The [record](../bench/results/crj-rectangle-proof/lifetime-gate.json)
also includes four larger runs of the
[generator](../bench/vldb/crj/rectangle_proof/lifetime_gate.py)
and retained literal replay. These check the two-edge path
directly and run all three schedules without computing the
quadratic closure relation. At `k=4,095` every input has
16,387 endpoints per side, 40,963 demands and 32,774 paid
events, with one common digest of the paid pivot receipts.

| One bits | Row order | Column order | Exact peak |
| ---: | ---: | ---: | ---: |
| 0 | 8,194 | 8,197 | 4 |
| 1 | 8,194 | 8,197 | 5 |
| 2,047 | 8,194 | 8,197 | 2,051 |
| 4,095 | 8,194 | 8,197 | 4,099 |

The entries measure simultaneously retained arrivals. The
verifier executes a model of the tagged query without invoking
a parser or timing a deployed worker.
