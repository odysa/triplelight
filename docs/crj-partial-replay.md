# How much speculative work can a partial replay justify?

A replay can recover a probe allowance even when it cannot finish
the current cell. A cheaper alternative uses only the current
physical prefixes and the amount of unaccounted work. In our
synthetic panel, adding replay and event identities to that
alternative saves another 618 events at the cost of 623,995
additional membership probes. The scope of the theorem is a
completed count priced in paired tape events. It does not imply
a wall-time improvement or prescribe a default operator.

This extends the [synchronized checkpoint](crj-prefix-debt.md) and
uses the [paired event window](crj-paired-guard.md). The
[Python reference](../bench/vldb/crj/rectangle_proof/debt_bfs.py)
uses a full row sweep specifically to expose the cost of replay.
It does not build a cell array during execution.

```mermaid
flowchart LR
  subgraph Before
    A[Replay to current ordinary cell] --> B{Reached?}
    B -->|Yes| C[Refresh distance and allowance]
    B -->|No| D[Keep old bounds]
  end
  subgraph After
    E[Consume retained events in ordinary order] --> F[Last complete pair of advances]
    F --> G[Update distance even inside a cell]
    G --> H[Price unresolved matched cells]
    G --> I[Identify rounds common to both final tapes]
    H --> J[Set allowance before buying another pair]
    I --> J
  end
```

## The partial replay

We count **all** events, including an identical compulsory
opening of cost $A$, in every vector norm and final price below.
The reference and the variant use retained deterministic tapes.
A positive-length hit, a positive-length meeting or exhaustion
settles a cell. The reference settles in a fixed order. The
variant may insert paired advances at unresolved future cells.
At the original position a settled cell costs zero. The next
steps on both roles of an unresolved cell form one atomic
round before any proof check.

Let $q$ be the actual vector with the first $k$ ordinary
obligations processed. Let $d$ be the true reference vector
after the same $k$ obligations. It need not fit inside $q$.
Write $S,T$ for the final event counts of the reference and
variant, and $\delta=|T-S|$. Begin with distance bound $D=0$
and allowance $H=\lfloor A/4\rfloor$. Before **each** insertion
require $D+2\le H$, then add two to $D$. Ordinary settlements
can only contract the distance. All updates to $H$ below take
the maximum with the existing allowance.

Simulate the reference up to position $k$ using retained events
alone. Keep separate membership sets, cursor depths, exhaustion
bits and the current cell. At each unresolved cell require that
**both** next events are already present. If either is absent,
stop before the round. Store the unresolved status. To resume,
test availability again, then consume both events and check
the new proof. The interrupted part of the cell is never
restarted. The resulting vector $u$ satisfies $u\le d,q$ and
can end several complete rounds inside a cell. In particular,
no event from one side of a blocked round enters $u$.

**Lemma 1.** At a checkpoint, successful or blocked, set

$$D\gets\min(D,\ |q|-|u|).$$

Here $|x|$ denotes the sum of the nonnegative coordinates of $x$.
This remains an upper bound on $\|q-d\|_1$.

*Proof.* Finish the reference's partial cell, if any, then all
remaining ordinary cells through position $k$. Apply those same
settlements starting at $q$. Their cells are already settled
there by monotonicity, so $q$ does not change. Each application
is nonexpansive in $\ell_1$. Thus the final distance is at most
$\|q-u\|_1=|q|-|u|$. When $u=d$ the update is exact. ∎

All later insertions and ordinary settlements maintain the
distance bound as before. Thus $\delta\le D_{\rm final}\le
H_{\rm final}$. This part does not need a residual price.

## Lower bounds that can be computed online

Let $b(x)$ be a lower bound on further tokens in **any**
feasible completion extending $x$. It may use events seen in
$q$ when it also accounts for unseen continuations. The following
are simultaneous lower bounds on both $S$ and $T$.

1. $L_1=|u|+b(u)$. Both executions extend $u$.
2. $L_2=|q|+b(q)-D$. For the reference's final vector $X$,
   $\max(X,q)$ is a feasible completion extending $q$. Extending
   $X$ costs at most $\|(q-d)_+\|_1\le D$, since $X\ge d$.
   The variant already extends $q$. This bound needs no replay.
3. If the replay blocked, increase $L_2$ by one. The missing
   event belongs to $d$ and is absent in $q$, so
   $\|(d-q)_+\|_1\ge1$ and $\|(q-d)_+\|_1\le D-1$.
   This also implies $D\ge1$, preserving the variant's bound.

The final event counts are even. Rounding a valid integral
lower bound up to an even number remains valid. For any such
simultaneous price $L$, use $H\gets\max(H,\lfloor L/5\rfloor)$.

### Matched price from the last unresolved cell

The [price tracker](../bench/vldb/crj/rectangle_proof/debt_prices.py)
uses a fixed matching, the first $\min(m,n)$ ordered diagonal
cells. The number $M(x)$ of its still unresolved cells is a
lower bound at $x$. A new token changes at most one such cell.
In particular $|u|+M(u)\le|q|+M(q)$.

For a stronger $b(u)$, retain each diagonal cell's last observed
**unresolved** physical depths $(a,b)$. A check between the two
already purchased events of a round may contribute an intermediate
unresolved rectangle. These checks affect only pricing. The online
rule still pays both events unconditionally. If the cell remains
unresolved on replay at depths $(i,j)$, charge

$$
  \max\{1,\ 1+\min(a-i,b-j)\}.
$$

Any completion needs at least one more token and must leave
the downward-closed unresolved rectangle. The latter requirement
may already hold if the replay has advanced one coordinate
further. A resolved replay cell contributes zero. Sum over the
disjoint diagonal. Each purchased or replayed event updates at
most one stored rectangle or its price. After initialization,
each such update takes constant expected time with membership
maps and constant additional words per matched cell.

## When is it safe to restart the quarter allowance?

A complete ordinary replay alone does **not** turn its entire
cost into a fresh opening. The critical quantity is the number
of whole historical pairs common to both finals. The following
argument also bounds the value of a more expensive calculation.

**Lemma 2.** Consider the tokens present in $q$ and absent
from $u$. Make one vertex for each such token on its respective
shore. Join forward token $(i,x)$ to reverse token $(j,y)$
when cell $(i,j)$ is unresolved at depths $(x-1,y-1)$. For
any matching of size $r$ in this graph put

$$ C=2(|u|+r)-|q|. $$

Then $\delta\le\min(S,T)-C$.

*Proof.* The final reference contains $u$ and must contain at
least one of the two tokens of each matching edge. Otherwise
its depths stay in that edge's unresolved rectangle.
Every subsequent physical round after $q$ forces a token in
the reference by the ordinary paired injection. Those tokens
are all distinct and lie beyond $q$, disjoint from both $u$
and the matching. Therefore

$$
 S\ge |u|+r+(T-|q|)/2,\qquad T\le 2S-C .
$$

Conversely the reference continues from $u$ in whole rounds,
even at an interrupted cell. Its future rounds inject into the
final physical tokens beyond $u$. Thus $S\le 2T-|u|$.
Since $2r\le |q|-|u|$, one has $C\le |u|$. Combining these
two inequalities gives the result. No chronological realization
of the matching itself is required. ∎

Three choices illustrate the bookkeeping.

* With $r=0$ the value is $2|u|-|q|$. Negative values need
  no special handling since the previous allowance is retained.
* Match the tokens of each physical round lying wholly outside
  $u$. These are legal edges because the pivot was unresolved
  immediately before that round. If there are $p$ whole rounds
  inside $u$, $j$ whole rounds outside and $l$ split rounds,
  then $|q|=2(p+j+l)$, $|u|=2p+l$ and $C=2p=|u|-l$.
  Store an ordinal on both physical token records after opening
  and one shared bit per round. Toggle on replay. A second
  toggle credits two events. The implementation uses a byte
  per shared bit, ordinary Python integers for ordinals and
  separate dictionaries for the two replay directions.
* A maximum matching gives the strongest version of this
  particular bound. Its exact size equals the minimum prefix
  cost of the original certificate staircases after subtracting
  $u$ coordinatewise, flooring at zero and clipping at $q-u$.
  Indeed a prefix cover of the token edges leaves no unresolved
  cell before both clipped frontiers. Equivalently, it satisfies
  a clipped corner for each cell. Conversely a clipped corner
  covers all edges in that cell. Earlier tokens on a role have
  supersets of the neighbors of later tokens, so sliding any
  cover toward earlier depths yields a prefix cover at no extra
  cost. Apply the bipartite matching and cover equality. Only
  the independent checker performs this calculation.

**Theorem.** The allowance may also take
$H\gets\max(H,\lfloor C/4\rfloor)$ at any checkpoint, in any
combination with the price updates above. Every completing
schedule obeys $5S/6\le T\le6S/5$.

*Proof.* The largest allowance either comes from a lower bound
$L$, in which case $5\delta\le L\le\min(S,T)$, or from some
$C$ with $4\delta\le C$. In that case Lemma 2 gives
$5\delta\le C+\delta\le\min(S,T)$. The opening $A$ is the
second case at the initial common cut. This proves the claim
also for a zero-cost opening. Every actual round still buys
both next tokens on an unresolved pair, preserving the original
factor two against the unrestricted ordered prefix optimum. ∎

### A false restart on a DAG

Consider six sources with IDs $3,\ldots,8$ and six targets
$9,\ldots,14$, in ascending order. Use unit weights. Index the
two shores from zero. On IDs $1,\ldots,15$ give the predicate
exactly these edges.

$$
  3\to15,\quad4\to1,2,\quad2\to10,\quad
  1\to12,\quad2\to12,\quad5\to4,12,\quad6\to2 .
$$

The ordinary opening pays one event per matched role and the
first pair is already decided. Thus $A=12$. The variant can
spend two events on diagonal rank one. Forward 4 now reaches
2 and reverse 10 ends its root list. Both executions then spend
four events on cell $(3,10)$ until forward 3 exhausts. Reverse
10 has reached 4, with one additional event in the variant.

The reference cut of 16 events fits entirely within the variant's
18, so an ordinary replay succeeds. But two actual rounds are
split by that replay. Its coverage credit is 14, not 16. The
incorrect rule $\lfloor |u|/4\rfloor=4$ permits another two
events on diagonal rank three. Forward 6 ends its root list
and reverse 12 reaches 2. Both executions still need a last
paired round at $(5,12)$. The ordinary cost is 18, also the
exact optimum. The bad rule costs 22, exceeding $6/5$ of 18.
Each of the guarded variants here costs 20. Every complete
count is six. A separate cyclic counterexample costs 58 against
48. The [checker](../bench/vldb/crj/rectangle_proof/debt_checks.py)
preserves both examples.

## Comparison protocol

For all experiments use a fixed, known, directed predicate
with positive-length traversal. The opening buys one paired
event round per matched diagonal and completes the first cell.
The reference then finishes in row order. When affordable the
variant advances a future unresolved diagonal by one paired
round and tests again. Proposals use ascending diagonal rank,
or descending rank when indicated. A diagonal at the current
ordinary position cannot be nominated as speculative work.
The controller need not reconsider a stalled proposal until
the physical frontier moves if the replay itself is blocked.
With no replay it can also wait for a physical change.

Every arm after Probe uses the same proposal order and starts
with the same opening allowance. The following ablations vary
what can refresh it.

| Arm | Replay and price rule |
|---|---|
| Probe | No speculative work |
| Fixed | No refresh |
| Rolling | No replay, use $L_2$ and even rounding |
| Checkpoint | Use only a complete replay to reset distance and price the diagonal matching |
| Partial | Also reset on an interrupted replay and use $L_1$ with $M(u)$ |
| Combined | Partial with $L_2$, the blocked correction and even rounding |
| Prices | Combined with the last unresolved rectangles in $L_1$ |
| Untagged | Combined with $C=2\lVert u\rVert_1-\lVert q\rVert_1$ |
| Tagged | Combined with the actual common rounds instead |

Current tape events enter the retained array once. A replay
reads at most that many records and advances each role
monotonically. A checkpoint may end after any ordinary position.
The implementation tests membership on the shorter retained
set at an initial meeting check, then checks new arrivals
against the other side. The tracker does extra membership tests
on the matched diagonal touched by each event. A blocked cell
resumes from its saved unresolved state. No prior membership
test needs to be repeated. Each view still has up to $mn$
cell starts. With $E$ paid events, storage is $O(m+n+E)$.
The counters omit Python allocation costs, hash construction,
branch costs, word lengths, scalar arithmetic and transport.

### Fixed shapes

The [rows](../bench/results/crj-rectangle-proof/debt-panel.jsonl)
repeat the same [51 products](crj-layer-prices.md#schedule-ablation)
under both nomination orders. This means **102 executions per
arm**, including two identical ordinary baselines. Each checks
the weighted scalar and ordered optimum in that registry.
Membership tests sum the main traversal, replay and price
tracker. Replay events are reads of earlier observations and
add no paid events.

| Arm | Paid events | Lower / higher than Probe | Replay events | All proof tests | All membership tests |
|---|---:|---:|---:|---:|---:|
| Probe | 201,368 | 0 / 0 | 0 | 1,429,228 | 7,231,814 |
| Fixed | 197,752 | 86 / 1 | 0 | 1,523,995 | 7,328,408 |
| Rolling | 190,680 | 87 / 0 | 0 | 1,515,422 | 7,358,100 |
| Checkpoint | 192,460 | 87 / 0 | 58,792 | 1,795,330 | 8,057,396 |
| Partial | 191,854 | 87 / 0 | 58,152 | 1,773,545 | 7,999,362 |
| Combined | 190,546 | 87 / 0 | 58,050 | 1,769,509 | 8,002,919 |
| Prices | 190,140 | 87 / 0 | 57,606 | 1,766,018 | 7,996,136 |
| Untagged | 190,546 | 87 / 0 | 58,050 | 1,769,509 | 8,002,919 |
| Tagged | 190,062 | 87 / 0 | 57,424 | 1,760,462 | 7,982,095 |

The single Fixed regression occurs on ascending Evict at
width 12. Tagged adds 171,798 token ordinals and 85,899
shared bits over the panel. It performs 217,135 replay proof
tests, 605,270 replay memberships, 55,301 checks for available
pairs and 57,424 tag probes. It copies 17,700 membership entries
at opening. Replay blocks 26,589 times and completes 2,274
previously blocked cells. None of these are bytes or latency.
Rolling is the lower-overhead candidate under these measurements.
The [growing cut](crj-paired-guard.md#growing-the-compulsory-prefix)
achieved fewer events on these shapes under a different policy.

### Independent checks and negative results

The [receipt](../bench/results/crj-rectangle-proof/debt-checks.json)
uses full independently generated staircases for each role pair.
It verifies observed prices against [exact residual cuts](../bench/vldb/crj/oracle/cut.py),
reconstructs each partial cell from exact reference depths and
the availability of both next events, and checks the candidate
debt against the reference's inaccessible true distance. Full
adjacency access and cuts belong to the checker alone.

* All 512 directed three-ID graphs with padded empty endpoints,
  two orientations, two nomination orders and nine arms give
  18,432 runs. There are 728 price regressions and **zero**
  savings over the respective Probe costs.
* The first 512 seeded inputs add 4,608 runs. Across both
  panels 102,807 checkpoints include 9,826 blocked replays.
  Of those 6,691 stopped after at least one complete round inside
  the current cell. The checker solves 9,755 residual cuts and
  compares 6,035 truncated cuts with independent explicit token
  matchings. The latter give more credit than the direct tags on
  2,281 of 14,549 checked positions.
* The [full event ledger](../bench/results/crj-rectangle-proof/debt-random.tsv)
  retains every run of the 20,000-case seed-7 stream. It samples
  5–20 vertices, 4–10 distinct keys per shore subject to
  the graph size, and uniform edge subsets of the directed square
  including loops. IDs are synthetic opaque integers. Each graph's
  weighted answer is checked by relational closure, and its
  event window is checked independently. The last four columns
  concern the Prices arm. Exact min-cuts are restricted to the
  smaller checks and selected witnesses.

| Arm | Seeded events | Lower than Probe | Higher |
|---|---:|---:|---:|
| Probe | 1,021,470 | 0 | 0 |
| Fixed | 1,014,098 | 3,938 | 1,221 |
| Rolling | 1,003,248 | 6,065 | 1,333 |
| Checkpoint | 1,006,126 | 6,097 | 1,453 |
| Partial | 1,003,544 | 6,450 | 1,456 |
| Combined | 999,790 | 6,719 | 1,445 |
| Prices | 999,728 | 6,739 | 1,450 |
| Untagged | 999,666 | 6,732 | 1,443 |
| Tagged | 999,354 | 6,771 | 1,450 |

Prices beats Combined in 278 cases and loses in 228.
Tagged beats Untagged in 387 and loses in 219.
The last unresolved rectangle and the matching credit are
stronger certificates. Permitting more speculative work can
still produce a worse schedule. For example, in case 19 Prices
costs 42 against Combined's 38 and Probe's 40. These simple
weighted synthetic controls do not establish gains on a workload
of natural graph queries.

The [generator](../bench/vldb/crj/rectangle_proof/debt_panel.py)
was run with Python 3.14.5. The final line of the panel file
holds the totals. The row-wise seeded receipt is required by
the third command.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
python3 -B -m "$proof.debt_panel" --random | cmp - "$out/debt-random.tsv"
python3 -B -m "$proof.debt_panel" | cmp - "$out/debt-panel.jsonl"
python3 -B -m "$proof.debt_checks" | cmp - "$out/debt-checks.json"
```
