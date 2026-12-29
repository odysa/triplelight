# Charging shared posting reads in competitive reachability joins

A query-local posting cache changes the optimization problem. The same read
can advance several otherwise independent breadth-first searches. In the
ten [selected WDBench batches](crj-prefix-inspection.md), ordinary paired
scheduling with a cache made **218,097** distinct reads. Taking cached
steps before buying new ones made **71,016**. The exact offline minimum
for those same deterministic searches was **38,149**. This comparison counts
logical reads in successful embedded executions. It does not estimate time,
physical pages, decoded bytes or server throughput.

[HTTP and Rust experiments](crj-posting-experiment.md) ·
[Independent implementation](../bench/vldb/crj/postings/) ·
[Summary](../bench/results/crj-posting-oracle/report.json) ·
[Worker counts](../bench/results/crj-posting-oracle/dispatch.json) ·
[Offline checks](../bench/results/crj-posting-oracle/wdbench.jsonl)

| Planning question | Result |
|---|---|
| [Can we price each distinct read once?](#exact-conflict-graph-and-cut) | Exact cut and a factor-two online policy |
| [Does the delivery bound also cover distinct cells?](experimental-evidence.md#checking-wdbench-answers-and-traces) | The paired and meeting schedules each used 202 distinct cells against an optimum of 98 on WDBench query 124. |
| [What if cursor updates also cost work?](#pricing-both-readings-and-per-root-work) | Exact mixed-price cut and a tight order of growth for the simultaneous guarantee |
| [How well can one offline plan protect both prices?](../bench/results/crj-price-uncertainty-01/README.md) | Sharp constants on oriented trees and bounds for ten WDBench batches |
| [Do two prices capture the cost of reuse?](../bench/results/crj-price-game-01/README.md) | Sharp loss for the two-price model, exact distributions and a batch requiring three plans |
| [What if final role counts are unknown?](#increasing-the-price-without-knowing-the-batch-size) | Adaptive bids with a square-root bound |
| [How much can already read edges prove?](#a-negative-certificate-using-only-observed-edges) | A compact dual witness and a stronger negative cut |
| [What if roots can borrow proofs?](#when-certificates-can-use-other-roots) | Exact conditional cuts, two NP-completeness reductions and an exhaustive small oracle |

```mermaid
flowchart LR
  subgraph Prefix model
    A[Demand pair] --> B[Two retained BFS prefixes]
    B --> C[Pay for all delivered events]
  end
  subgraph Posting model
    D[Unresolved pair] --> E[Apply available cached events]
    E --> F{Proof available?}
    F -->|Yes| G[Verdict]
    F -->|No available events| H[Buy both missing cells]
    H --> I[Oriented posting cache]
    I --> E
    J[Independent ordered adjacency reader] --> K[Replay and partial profiles]
    K --> L[Prefix implications and shared item costs]
    L --> M[Checked integral cut]
    K --> N[Predicted counters]
    N --> O[Compare with Rust and independent answer hashes]
  end
```

## Model

Use the [same Boolean certificates](crj-theory.md) under a fixed snapshot,
active graph, predicate, orientation, adjacency order and BFS plan. The two
input columns are already bound. Retain a separate search for each source
and each target. A step delivers one neighbor or one end-of-list, including
the end of an empty list. A vertex is expanded at most once per search.
A genuine return to the seed is a positive arrival. Check free star
identities against the active graph and handle missing predicates first.
The one-sided model decides by direct arrival or exhaustion. The meeting
model also accepts compatible interior arrivals. Neither uses another
root's discoveries as its own.

The immutable **cell** for a step is (role, current vertex, previous
neighbor), with a separate start symbol. The value is the next neighbor
in order or the end symbol. Roles have disjoint namespaces even at the
same ID. An inverse link swaps physical orientations. The graph, predicate
and query lifetime are part of the cache scope. Reading the same cell from
a second cursor advances that cursor's own queue and arrival table. Only
the first read is charged. No eviction, concurrent speculative purchases or
free inspection of unpurchased cells is allowed.

Let $P_v(k)$ be the set of cells needed by role-root $v$ through event $k$.
Let $C_{st}$ mean that the two specified prefixes decide the key, including
a negative. For distinct demanded keys $D$ the unit comparator is

$$
U^*=\min_x \left|\bigcup_v P_v(x_v)\right|
\quad \text{subject to}\quad
C_{st}(x_s,x_t)=1\quad\forall (s,t)\in D.
$$

All lengths are nonnegative integers. Each cursor can suspend inside a list.
The union objective is monotone and submodular on the product of prefix
chains. Each cell's indicator contributes if any one of its incident
thresholds has been reached. Taking coordinatewise maxima gives set union
and taking minima gives a subset of the intersection. Adding nonnegative
weighted indicators preserves the inequality.

## Exact conflict graph and cut

Take the [minimal true staircase](crj-theory.md#offline-cut-with-compressed-lengths)
for each demand. Every consecutive corner pair $(p,b),(a,q)$ requires
$x_s\ge a$ or $x_t\ge b$. Thus an inventory $B$ of cells must contain the
entire set $P_s(a)$ or the entire set $P_t(b)$. Equivalently it covers every
edge of the complete bipartite graph between these two sets. Form the union
of all those graphs, with a vertex per cell and roles as the bipartition.
A free decision adds no edges.

**Proposition 1.** The minimum vertex cover cost of this implicit graph
equals the optimum prefix-union cost, also for fixed positive cell prices.

**Proof.** A feasible allocation buys one entire side of each clause.
Conversely, a cover cannot omit a cell on both sides of the same clause.
For each stream take its longest prefix fully contained in the cover.
These lengths satisfy all clauses simultaneously. The actual union can
only be cheaper. Applying both directions proves equality.

The [flow construction](../bench/vldb/crj/postings/cut.py) avoids expanding
the bicliques. Keep the prefix threshold vertices, closure chains and
clause implications. Forward purchases are sink-side and reverse purchases
source-side. Drop the old prefix-gap prices. Instead make a cost vertex for
each distinct cell, charging its price once on the corresponding side.
Within each root the smallest threshold that includes a cell forces its
purchase. Higher thresholds already force that threshold. A forward cell
therefore points to its threshold, and a reverse threshold points to its cell.
Each implication costs more than the entire finite price sum, with checked
capacity bounds. A cell used by only one threshold can charge that threshold
directly. Every feasible purchase gives a cut of its cost. Every minimum cut
satisfies the implications and pays exactly the union of the reconstructed
prefixes. The verifier checks both the union and the staircase predicates.
Network size is linear in inspected event incidences, distinct cells, roots
and clauses. Computing the staircases can require additional intersections.

## Online purchase policy

`memo-paired` and `memo-meeting` keep the original two delivered events
per logical round, using a cache for repeated reads. For `union-paired` and
`union-meeting` the following loop applies after preflight.

1. Check retained proofs for the current pivot. Finish the key if certified.
2. If either next event is cached, deliver one cached event on each available
   side. Leave a blocked side alone. Return to step 1.
3. Both sides are blocked. Buy and deliver both next cells unconditionally,
   even if the first event proves the answer. Return to step 1.

**Theorem 2.** The union policy purchases at most $2U^*$ cells, for either
proof family, in any order of unresolved keys.

**Proof.** At a purchase, let $i,j$ be the two current lengths. Some
staircase clause is violated. Its thresholds exceed $i,j$, so the two
next cells are adjacent in Proposition 1. Each purchase therefore exposes
one edge with two previously unbought endpoints. These edges form a matching.
Every cover pays at least the matching size. The policy buys exactly twice
that many cells, and its final prefixes certify all keys. Equivalently, fix
an optimum inventory and count its remaining unbought cells. Every paid
round removes at least one. A single direct edge on one demand is tight.

The same argument gives a price-aware extension on the implicit graph.
Maintain one residual price per cell. Raise a dual variable on each exposed
edge by the smaller remaining price, subtract it at both endpoints and buy
every endpoint that reaches zero. Each increase is feasible and buys at
least one cell. Each bought cell is tight, so total purchases cost at most
twice the dual sum. Knowing a price before reading the cell is essential.
Charging both sides in full at unequal prices can spend $1+M$ when one
direct step costing one suffices and its reverse costs $M$.

### Invariance under lazy free resolution

For fixed bought set $B$, define $z_v(B)$ as the longest deterministic prefix
using only cells in $B$. Every materialized prefix is bounded by $z_v(B)$.

**Lemma 3.** Fix the pivot order. A shortcut may leave cached events undelivered
if it returns a correct verdict certified at $(z_s(B),z_t(B))$. Provided
ordinary paid rounds remain unconditional and both cursors still advance
through available cached cells before any new purchase, the **ordered pairs
of bought cells** are unchanged.

**Proof.** When the maximal prefixes certify the pivot, ordinary replay
reaches a proof without paying. Either execution can stop earlier with the
same verdict and same inventory. Otherwise monotonicity rules out every
earlier proof. Both sides must reach their maximal prefixes before paying.
Their next missing cells are determined entirely by $B$ and the pivot.
The same two cells enter $B$. Induct over purchases and then pivots.
Verdict-dependent selection also works if it gives the same order. Timing,
frontier size or work-dependent reordering need separate analysis.

For example, after exhausting a root $K$, the set containing $K$ and its
positive discoveries is closed under that orientation. Every list in it,
including its end, is bought. A remaining frontier wholly inside that set
can finish for free. After checking earlier positives, an unseen goal outside
the set is a proved negative. A single pending vertex is a cheap sufficient
test. The lemma also permits several closed sets covering the frontier.
A shortcut cannot suppress the second step of a paid round. These statements
concern the union policy with zero delivery cost. They do not imply invariance
for ordinary lockstep replay or for a model charging per delivery.

## Certifying a bound from partial profiles

[The inspector](../bench/vldb/crj/postings/refine.py) starts fresh cursors
on an independently read ordered relation. For each role-root it inspects
through the larger length reached in the two schedules. It checks both
reconstructed costs. An unfinished stream at length $p$ already determines
the **address** of its next cell, even if the value is unknown.

Use all observed direct and interior proofs. For a still unresolved direct
threshold offer an optimistic answer at $p+1$, priced by **that exact next
address** in the union. A fictitious private unit here would overcharge an
address shared by other streams. Every true witness is observed or extends
at least one coordinate beyond the inspected box. In the latter case its
extended axis is either already sufficient or covered by the optimistic
point. Thus the resulting cut is a lower bound. Increasing inspected lengths
can only strengthen that bound. All paid matching edges are still necessary
in the optimistic graph since every selected pivot was uncertified within
the inspected box.

The cheaper observed schedule gives an upper bound. Equality of the bounds
proves optimality. A lower cut using only observed prefixes is also exact.
In other cases inspect more of each root whose optimistic plan purchases
the unseen key. Grow its positive length geometrically, or inspect the first
event from zero. A single unit-price BFS never repeats a cell, so an optimal
length cannot exceed the feasible union cost. For aligned groups of at most
$b$ deliveries the analogous cap is $b$ times that cost. A productive pass
extends some finite stream. The implementation caps extra logical inspections,
passes and meeting probes and reports the remaining interval on a limit.
There is no general bound by the union optimum on the number of replayed
events or the cost of computing cuts.

**Closed-list certificate.** A lower plan sometimes buys a cell known on
a different stream and still needs to continue the current root. Start with
all such roots. Follow their oriented edges once per reached vertex, checking
that every list was already inspected through its end on some stream and that
**all** its cells belong to the lower purchase. If this succeeds, each of
those roots can exhaust using the lower plan's cells. This converts the
optimistic solution to a real one without delivering each suffix separately.
A missing list, missing cell or missing end defeats this check. On the
256-vertex dense paired control this proves the exact cost of 65,536 with
one cut, 256 complete lists and zero additional event inspections. Omitting
this check left an interval of 65,536–131,072 after four million additional
inspections in the preliminary run.

**Negative-only bound.** At the final inspected prefixes, remove every
positive obligation and solve the residual optimistic cut. Its cost lower
bounds any solution which still has to justify the negatives in this model.
The negative bound can remain loose even when the main cut is exact.

## Controls and limits

Give $n\ge3$ disjoint demands $(s_i,t_i)$. Each $s_i$ points to a common
hub with $n$ outgoing sinks. Each $t_i$ has $3n$ incoming edges from a
disjoint shared set of otherwise isolated predecessors. All demands are
negative. A forward search lasts $2n+3$ events. Together, the forwards buy
$2n$ source cells, $n+1$ hub cells and $n$ sink ends, or $4n+1$. Just one
reverse exhaustion costs $6n+1$, so all forwards are optimal. Ordinary
memoization still buys $2n+3$ private reverse cells on each target. The
union policy buys both sides through the first negative and only two new
events per side for each remaining demand.

| $n$ | Memo distinct | Union distinct | Optimum |
|---:|---:|---:|---:|
| 3 | 40 | 26 | 13 |
| 32 | 2,273 | 258 | 129 |
| 256 | 132,865 | 2,050 | 1,025 |

Thus memoization alone has unbounded ratio against the union comparator.
The union policy is tight on this family. It can also lose directly to
memoization. On ordered edges $(0,0),(0,1),(1,0)$ with positive-length
demands $(0,1),(0,0),(1,1)$, memoization buys seven cells and the union
policy buys eight.

**Replay can cost more CPU.** Keep only the first target's long incoming
list. Give each other target one predecessor with no incoming edges. With
the long target first, memoization delivers $10n$ events because the short
reverse tests exhaust in three steps. The union policy buys only $8n+2$
cells but delivers $2n^2+7n+1$ events. Cached forward tails keep running
while each short reverse search waits for its third step. Lemma 3 permits
stopping after the two source events using the first exhausted root's closed
set. The experimental unit counts below use ordinary replay without this
shortcut.

### Exhaustive and synthetic checks

[Raw exhaustive counts](../bench/results/crj-posting-oracle/exhaustive.json)
use all 512 directed three-vertex graphs including loops, both orientations,
both closures and both proof families. The four demands use sources 0, 1
and targets 1, 2. An independent BFS records explicit arrival masks. Each
prefix vector is priced by bitwise union with one bit per cost unit. The
3,726,556 vectors per pricing scheme are shared across the four choices of
closure and model. All 4,096 optima per scheme agree with the inspected cuts.
A separate test compares the ordered purchases under completely lazy
saturation against event delivery on all nine demands of every such graph.

| Pricing rule | Worst memo / optimum | Worst union / optimum | Tight union cases |
|---|---:|---:|---:|
| Unit cell | 5/2 | 2 | 1,972 |
| Deterministic cell prices 1–3 | 8/3 | 2 | 1,038 |
| Ordinal groups of three events within a list | 5/2 | 2 | 3,680 |

The last two are model checks. A synthetic group includes its list end
when the ordinal falls in that group. Physical block alignment, prefetching,
compression and seek costs require their own measurements.

The frozen [tiny](../bench/results/crj-posting-oracle/tiny.jsonl),
[training](../bench/results/crj-posting-oracle/train.jsonl) and
[held](../bench/results/crj-posting-oracle/held.jsonl) splits include 18,
54 and 54 cases. Both schedules must agree on every verdict. The generated
fixed-point oracle verifies typed and ordered occurrence hashes, including
duplicates. All 252 model checks reached exact optima. The table includes
only eligible cases. Anchors and repeated-slot controls have induced pair
models in the receipts and remain outside the operator claim. Synthetic
order uses generator labels. Replaying an actual executor trace requires
an export in that worker's ID order.

| Split | Model | Eligible | Memo distinct | Union distinct | Sum of optima |
|---|---|---:|---:|---:|---:|
| Tiny | Paired | 16 | 238 | 236 | 131 |
| Tiny | Meeting | 16 | 183 | 182 | 120 |
| Train | Paired | 48 | 41,646 | 41,640 | 21,249 |
| Train | Meeting | 48 | 5,646 | 5,592 | 3,948 |
| Held | Paired | 48 | 153,030 | 153,024 | 77,361 |
| Held | Meeting | 48 | 11,133 | 11,022 | 7,812 |

The held paired difference is six distinct cells in 153,030. The real
cohort below has a much larger effect dominated by one query. Neither
distribution warrants a policy change on its own.

## Frozen WDBench comparison

The ten selected queries ran against the 1,253,567,798-triple derived
snapshot. They contain 27,227,058 candidate rows and 416,443 distinct keys
summed by batch. The independent oracle checks [the existing private
transcripts](crj-prefix-inspection.md#wdbench-evidence) against the ordered
reader. A memoized control reproduces those ordinary events exactly. The
oracle then predicts the new policy from the same demand order and graph.
It solves each union comparator independently.

The [opt-in Rust worker](https://github.com/odysa/triplelight/commit/06910e1b8f6d10d844ecebb07864936b1aea485f)
ran locally in six modes. Each of the 60 executions matched its
[independent HDT typed bag](../bench/results/crj-reference/independent-v1.json),
732,075 rows per mode. Each eligible batch matched the predicted shape,
events, returned neighbors and rounds. All four posting-aware modes also
matched distinct reads, distinct edge reads, reused values and reused edges.
The recorded seeks equal distinct reads in this cohort. Ordinary controls
seek once per event. The new Rust checks compare **aggregate counters**.
Event-by-event validation of the inputs uses the pinned earlier traces.
These are untimed correctness checks on a shared host.

| Query | Keys | Memo paired | Union paired | Memo meeting | Union meeting | Optimum in each model | Negative lower bound |
|---|---:|---:|---:|---:|---:|---:|---:|
| 123 | 78 | 262 | 228 | 262 | 228 | 136 | 136 |
| 124 | 28 | 202 | 188 | 202 | 188 | 98 | 98 |
| 125 | 494 | 334 | 318 | 334 | 316 | 171 | 169 |
| 126 | 72 | 259 | 212 | 256 | 196 | 124 | 116 |
| 127 | 72 | 260 | 206 | 262 | 206 | 136 | 136 |
| 129 | 483 | 333 | 318 | 333 | 316 | 171 | 169 |
| 132 | 494 | 334 | 318 | 334 | 316 | 171 | 169 |
| 133 | 532 | 339 | 322 | 339 | 320 | 173 | 171 |
| 143 | 413,014 | 215,416 | 68,548 | 215,309 | 68,446 | 36,790 | 36,512 |
| 234 | 1,176 | 358 | 358 | 358 | 358 | 179 | 179 |
| **Sum** | **416,443** | **218,097** | **71,016** | **217,989** | **70,890** | **38,149** | **37,855** |

Both models happened to have the same optima on these inputs. Meeting
has a different comparator in general. Even giving all positive proofs
away could reduce the aggregate optimum by at most 294 cells, about
0.77%, with the present negative rules. Independent component, support
or domain information could change the negative constraints. This
observation does not bound the possible improvement to **online** work.

For paired, delivered events went from 668,034 to 605,321. For meeting,
they went from 666,578 to 602,923. Query 143 contributes 146,868 of the
147,081 fewer distinct reads under paired. Removing it gives 2,681 versus
2,468. The largest recorded worker resource charge rose from 764,115,768
bytes in the ordinary controls to 772,504,376 in the memoized controls.
The union modes recorded 763,853,624. These are worker counters under the
same one-GiB query budget. The oracle runs outside the worker. No conclusion
about latency, process RSS or the full WDBench suite follows.

## Relationship to established algorithms

[Koufogiannakis and Young, Algorithm 2 and Corollary 1](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf)
already give a deterministic online guarantee for upward-closed constraints
under submodular cost. Two coordinates per demand give the relevant factor
two. The cell matching argument explains how to implement a sufficient
update without revealing later thresholds. Weighted dual raises also have
a classical [weighted vertex cover precedent](https://www.sciencedirect.com/science/article/abs/pii/0196677481900201).
The implications use standard [graph closure](https://publications.polymtl.ca/6051/).
The general approximation factor and flow method are prior work.

[MS-BFS](https://www.vldb.org/pvldb/vol8/p449-then.pdf) shares graph
traversal work across origins. [Orionet](https://www.cs.ucr.edu/~ygu/papers/SPAA25/ppsp.pdf)
organizes batched shortest paths around a query graph including root-cover
strategies. The graph in Proposition 1 instead represents conflicts between
specific resumable **reads**. The proposed contribution is the combination
of that comparator, operational policy, closure certificates and independently
auditable reachability measurements. Priority of this combination remains open.

## Reproduction

Run from the repository root with Python 3.10 or later. The public checks
need no store or Rust build. They recompute arithmetic, frozen workload
commitments and cross-ledger agreement. The exhaustive command regenerates
the small-model proof counts.

```sh
set -eu
umask 077
p=bench/vldb/crj/postings
r=bench/results/crj-posting-oracle
python3 -B -m unittest discover -s "$p" -t .
python3 -B -m bench.vldb.crj.postings.report
python3 -B -m bench.vldb.crj.postings.exhaustive | cmp - "$r/exhaustive.json"
```

For local regeneration choose a fresh private working directory in
`PRIVATE`. The native flow proposal is optional. The checker independently
validates capacities, flow conservation, residual reachability and decoded
costs. Regenerate all original generator sizes without changing their order.

```sh
rustc --edition=2024 -O bench/vldb/crj/prefixes/flow.rs -o "$PRIVATE/flow"
for split in tiny train held
do
    python3 -B -m bench.vldb.crj.postings synthetic "$split" --flow "$PRIVATE/flow" > "$PRIVATE/$split.jsonl"
    cmp "$PRIVATE/$split.jsonl" "$r/$split.jsonl"
done
```

For private tiny graph replay use `python3 -B -m bench.vldb.crj.postings
replay graph.json trace.jsonl --manifest manifest.json`. The optional
manifest requires every eligible batch, including the absent predicate.
Do not feed a trace cut off by recording limits. The solver reports an
interval on an inspection cap. The default per-run budget is two million
online events, four million extra inspections, 500 million candidate
intersection checks and 64 refinement passes. These offline limits leave
headroom over the frozen checks and keep a malformed or difficult case
from silently becoming a reported optimum. A zero optimum has null ratio.

Follow the [prefix inspection reproduction steps](crj-prefix-inspection.md#reproduction)
for `SOURCE`, `STORE`, the private ordered `READER` executable and the
`original` and `expanded` capture directories. The 143 batch uses the
expanded limits. The command verifies each raw trace digest against the
frozen public commitments before evaluating the private input.

```sh
python3 -B -m bench.vldb.crj.postings wdbench "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" --flow "$PRIVATE/flow" > "$PRIVATE/wdbench.jsonl"
cmp "$PRIVATE/wdbench.jsonl" "$r/wdbench.jsonl"
```

Build `wdbench-ids` in a separate checkout of the measured opt-in revision
with `cargo build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml`.
Set `WORKER` to that binary. The capture uses a fresh embedded worker per
policy, two Rayon threads, 1,024 MiB cache, 1,024 MiB query memory, a
60-second timeout, one million output rows and a 512 MiB answer limit.
Use a new directory, since worker probes contain private data. The projection
verifies all arms and emits a sanitized ledger. Binary and private run
digests can differ across rebuilds. The arithmetic checker cannot establish
provenance of an unpublished recording on its own.

```sh
python3 -B -m bench.vldb.crj.postings.capture "$SOURCE" "$STORE" "$WORKER" "$PRIVATE/check"
python3 -B -m bench.vldb.crj.postings.dispatch "$PRIVATE/wdbench.jsonl" "$WORKER" \
    "$PRIVATE/check/probe" --revision 06910e1b8f6d10d844ecebb07864936b1aea485f > "$PRIVATE/dispatch.json"
```

## Pricing both readings and per-root work

[Controlled comparisons and limitations](crj-posting-prices.md)

Let $U$ count distinct oriented cells and $E$ count events actually delivered
to cursors. The two endpoints above can prioritize different feasible plans.
For fixed nonnegative integer prices $\alpha,\beta$, at least one positive,
consider

$$
J^*_{\alpha,\beta}=\min_x \{\alpha U(x)+\beta E(x)\}.
$$

A cache hit still costs $\beta$. Every event requires **two** tokens,
its shared cell and its private delivery (role, root, ordinal). Replace
$P_v(k)$ by the union of these tokens for the prefix. Proposition 1 applies
unchanged. The cut adds $\beta$ times each gap length back to its threshold
while retaining the shared cell prices. This also gives the ordinary prefix
cut at $(0,1)$ and the unit posting cut at $(1,0)$. A future optimistic
event needs its actual next cell and its own token. With $\beta>0$ the
free closed-list shortcut is disabled. No prefix longer than the current
feasible cost divided by $\beta$ can improve the optimum.

**Theorem 4.** In either proof family, the following policy pays at most
$2J^*_{\alpha,\beta}$, including when the two next events have different
outstanding costs.

1. Retain unused credit per cell and per current private token. Give every
   new token its full unpaid price. While the selected pivot lacks a proof,
   sum the remaining cell and delivery prices on each side.
2. Let $\delta$ be the smaller sum. Reduce **both** sums by $\delta$,
   spending credit on the cell first and then on its private delivery.
   An already funded cell retains zero balance until the batch ends.
3. Deliver every event whose two balances reach zero, even when the first
   delivery suffices for a verdict. Test the proof again.

**Proof.** Before step 2 a violated clause requires either both forward
tokens or both reverse tokens, and possibly more. In the expanded conflict
graph every currently missing forward token is adjacent to every currently
missing reverse token. Split $\delta$ at the points where either allocation
switches from its cell to its private token. Each substep raises a dual
variable on such an edge, never beyond either token's capacity. Thus
$Y=\sum\delta$ is a lower bound. The total credit spent is $2Y$, and at
least one deterministic event advances on every iteration. All consumed
tokens are fully covered. Writing $F$ for fully funded distinct cells,
even those awaiting delivery, gives

$$
Y\le J^*_{\alpha,\beta}\le\alpha U+\beta E
 \le\alpha F+\beta E\le 2Y\le 2J^*_{\alpha,\beta}.
$$

The gap before $2Y$ can include partially covered tokens. With $\beta=1$
integrality precludes a partially funded delivery. A cell can still be
fully funded when a proof on the other side prevents the read. Crediting
such a cell as an actual read would miscount the work.

### A simultaneous guarantee with known sharing bound

**Theorem 5.** Assume unit cells, and let $r\ge1$ bound the number of
distinct roots in one role that could require any one cell. The larger
distinct endpoint count suffices. Choosing the price ratio
$\alpha/\beta=\sqrt r$ gives a $2\sqrt r$ approximation to **each** of
$U^*$ and $E^*$ and therefore to every nonnegative linear combination
of the two costs, without knowing which combination will be evaluated.

**Proof.** A root reads a cell at most once. Every feasible plan satisfies
$U\le E\le rU$. Apply Theorem 4 against a plan minimizing the relevant
coordinate. Converting both sides using this sandwich gives

$$
E\le 2\frac{\alpha+\beta}{\alpha/r+\beta} E^*,
\qquad
U\le 2\frac{\alpha+\beta r}{\alpha+\beta} U^*.
$$

Both factors equal $2\sqrt r$ at the stated ratio. For integral prices
take $(\lceil\sqrt r\rceil,1)$ and use $r\le\lceil\sqrt r\rceil^2$ to get
$2\lceil\sqrt r\rceil$. Summing the coordinate bounds at any evaluation
prices works because the sum of separate minima lower-bounds the joint
minimum. The argument extends to exact real prices with exact arithmetic.
All recorded runs use integers.

### No constant simultaneous guarantee from delivered prefixes

**Theorem 6.** The $\sqrt r$ dependence is necessary even offline, including
for randomized plans evaluated in expectation.

Use $n=k^2$ disjoint negative demands $s_i\to t_i$ for $k\ge3$. Each
$s_i$ points to a common hub having $n$ sink neighbors. A disjoint set of
$k$ common predecessors points to every $t_i$. The two sides cannot meet.
Every feasible proof in either model must exhaust one search per demand.
Select one exhaustion per demand, discarding any extra work. If $m$ use
the hub side, the resulting plan has

$$
\begin{aligned}
 U_m &= 2m + (2n+1)\mathbf 1_{m>0}
       + (n-m)(k+1) + k\mathbf 1_{m<n},\\
 E_m &= m(2n+3)+(n-m)(2k+1).
\end{aligned}
$$

The hub and sink lists contribute $2n+1$ cells once. Reverse roots each
have $k+1$ private cells including the end, plus $k$ common empty lists.
Every mixed plan is realizable. For fixed prices the scalar cost is linear
in $m$ except for nonnegative setup costs each triggered by using a side.
It lies on or above the chord between the endpoints. Hence the better
endpoint is always an exact optimum. In particular $U^*=4n+1$ and
$E^*=n(2k+1)$.

If $m\ge n/2$ the delivery ratio is at least $(2n+3)/(4k+2)$.
Otherwise the distinct ratio is at least $n(k+1)/(2(4n+1))$.
Each bound exceeds $k/8$. For randomized plans the same two inequalities
use the expected $m$. Here $r=n$. Transposing the graph and demands
exchanges the roles without changing the argument.

**Scope.** This lower bound requires every certificate to arise from
the specified per-root **delivered** prefixes. In particular the frontier
seal of Lemma 3 falls outside it. After the first hub-side exhaustion a
seal may skip subsequent deliveries through that closed component.
Root-independent support, a transitive index, a different BFS order or
a different negative proof system require their own comparator.

### Fixed-price checks

[All 60 real rows](../bench/results/crj-posting-oracle/mixed/wdbench.jsonl) ·
[Worker ledger](../bench/results/crj-posting-oracle/mixed/dispatch.json) ·
[Aggregates](../bench/results/crj-posting-oracle/mixed/report.json) ·
[Square family](../bench/results/crj-posting-oracle/mixed/tradeoff.jsonl) ·
[Posting and tail controls](../bench/results/crj-posting-oracle/mixed/tails.jsonl)

Use $\beta=1$ throughout this table. The first two controls are the
same schedules as the unit comparison, evaluated at the displayed price.
All costs are sums over the same ten WDBench batches. Separate means
$\alpha U^*+E^*$, a lower bound that would allow two incompatible plans.

| Model | α | Separate | Joint optimum | Memo | Union | Weighted | Weighted reads | Weighted deliveries |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Paired | 1 | 449,078 | 478,316 | 886,131 | 676,337 | 760,190 | 156,666 | 603,524 |
| Paired | 4 | 563,525 | 652,060 | 1,540,422 | 889,385 | 1,017,750 | 111,511 | 571,706 |
| Paired | 16 | 1,021,313 | 1,188,887 | 4,157,586 | 1,741,577 | 1,939,724 | 85,312 | 574,732 |
| Meeting | 1 | 447,742 | 477,158 | 884,567 | 673,813 | 757,884 | 156,365 | 601,519 |
| Meeting | 4 | 562,189 | 650,838 | 1,538,534 | 886,483 | 1,014,894 | 111,341 | 569,530 |
| Meeting | 16 | 1,019,977 | 1,188,863 | 4,154,402 | 1,737,163 | 1,933,816 | 85,111 | 572,040 |

The weighted policy beats memo on all six aggregates. Pure union is cheaper
on all six at the same evaluation prices. The joint minimum exceeds the
sum of separate minima in each aggregate. The optimal cost is the lower
envelope of affine functions of $\alpha$, one per feasible plan. The
checker verifies nonincreasing secant slopes bounded below by $U^*$ and
checks each reported optimum against every observed schedule.

The untimed Rust checks use `24c8d51d634c999d47ec6ba97911ae18f77c0809`.
All 60 eligible batches agreed with the independent typed answers, the
replayed counters, $\alpha$, dual sum and funded-cell count. At price one
the paired worker fully funded 159,410 cells and read 156,666. The Python
cut and policy were implemented separately at
`001732c9b60e1fdd7060a6bb688ef0fc577b1721`. The additional
[small-graph checks](../bench/results/crj-posting-oracle/mixed/exhaustive.json)
enumerate 3,726,556 prefix vectors per fixed price, comparing all 4,096
graph, orientation, closure and witness combinations with the cut at each
price. Tests also exercise partial private credits with larger $\beta$.

The synthetic ledger uses all 15 `tails` and 6 `tradeoff` cases, both
proof models and five objectives per model. It checks the generated graph
and request commitments, ordered and typed answers, and the analytic optima
for both orientations of the square family. These are model predictions.
For paired `cheap-misses-128`, pure union delivers 33,665 events while
weighted at $\alpha=1$ delivers 1,407, against memo's 1,280. Conversely,
at `shared-sinks-128` memo reads 33,665 distinct cells against union's
1,026. In `tradeoff-forward-256` the separate optima are 1,025 reads and
8,448 deliveries. Pure union takes 2,050 and 125,391. Memo takes 4,911
and 16,896. At $\alpha=16$ the weighted policy takes 5,151 and 74,256,
exactly twice the joint optimum in scalar cost and worse than memo in
**both** coordinates. These prices test the guarantees. They have no
calibration against elapsed time.

### Reproducing the fixed-price checks

Use the variables from [reproduction](#reproduction). Set `GENERATOR` to
the `bench/vldb/crj/workloads/generate.py` file from a separate checkout
of `2bf004273573266fb3e3551b017d743bc7596833`. The alternative native
push-relabel proposal in `eb6abc2c405da61b2d54ccf5303ebde0c8532669` uses
the same independently verified flow interface. Both backends produced
identical rows in overlap checks including paired query 143 at price one.
The optional native path reads the network and residual arcs into RAM.
Allow additional memory for the Python profiles and integrity checks.

```sh
python3 -B -m bench.vldb.crj.postings.mixed | cmp - "$r/mixed/report.json"
python3 -B -m bench.vldb.crj.postings.mixed --exhaustive | cmp - "$r/mixed/exhaustive.json"
rustc --edition=2024 -O --test "$p/push.rs" -o "$PRIVATE/push-test"
"$PRIVATE/push-test"
rustc --edition=2024 -O "$p/push.rs" -o "$PRIVATE/push"
for split in tails tradeoff
do
    python3 -B "$GENERATOR" "$PRIVATE/$split" --split "$split"
    python3 -B -m bench.vldb.crj.postings.frontier "$PRIVATE/$split" \
        --flow "$PRIVATE/push" > "$PRIVATE/$split.jsonl"
    cmp "$PRIVATE/$split.jsonl" "$r/mixed/$split.jsonl"
done
```

For the private real-data replay reuse the original capture directories.
Build `WORKER` at the fixed-price Rust revision above for a fresh check.

```sh
for a in 1 4 16
do
    python3 -B -m bench.vldb.crj.postings wdbench "$SOURCE" "$STORE" "$READER" \
        "$PRIVATE/original" "$PRIVATE/expanded" --flow "$PRIVATE/push" --alpha "$a"
done > "$PRIVATE/mixed.jsonl"
cmp "$PRIVATE/mixed.jsonl" "$r/mixed/wdbench.jsonl"
python3 -B -m bench.vldb.crj.postings.capture "$SOURCE" "$STORE" "$WORKER" \
    "$PRIVATE/price" --weighted
python3 -B -m bench.vldb.crj.postings.dispatch "$PRIVATE/mixed.jsonl" "$WORKER" \
    "$PRIVATE/price/probe" --weighted --revision 24c8d51d634c999d47ec6ba97911ae18f77c0809 \
    > "$PRIVATE/price-ledger.json"
```

## Increasing the price without knowing the batch size

The fixed-price result takes an overlap bound in advance. The
[balanced policy](../bench/vldb/crj/postings/balanced.py) sees the requests
one by one. Open both endpoint roles of each distinct request, including
identities decided during preflight. Let $m$ be the larger count of distinct
roots opened in either role so far. On a bid use phase $j=\lceil\sqrt m\rceil$
as the cell price and one as the delivery price. A partly covered cell keeps
its credit and owes the difference to the new price. A fully funded cell
stays funded, even if its first delivery happens in a later phase.
The diagnostic `alpha=0` denotes this policy. `alpha_max` is the largest
price **used by a bid**, zero when there are no bids.

**Theorem 7.** With $K$ the last active bid phase, the balanced policy
satisfies

$$
E\le 2(K+1)E^*,\qquad
U\le F\le4K U^*.
$$

Thus it simultaneously approximates every fixed nonnegative linear price
within $4\lceil\sqrt M\rceil$, where $M$ is the final larger role count.
The empty case costs zero. This uses no future cardinality information.
The dependence on $M$ is necessary in the worst case by Theorem 6.

**Proof.** Let $Y_j$ be the cumulative dual through phase $j$, with empty
phases carried forward and $Y_0=0$. Let $m_j$ be the largest role count
at any bid so far. Theorem 4's dual construction is feasible at cell price
$j$ for all bids through this phase. A frozen cell has received at most
$j$ credit and no private token has received more than one. For an
arbitrary final proof plan with costs $(u,e)$ restrict it to roots opened
so far. It still covers all these bid conflicts. Its restricted distinct
cost is at most $u$ and its delivered work at most $\min(e,m_j u)$.
Consequently

$$
Y_j\le j u + \min(e,m_j u).
$$

Since $u\le e$, evaluating the last phase on an event-optimal plan gives
$E\le 2Y_K\le 2(K+1)E^*$. Evaluating each phase on a posting-optimal
plan gives $Y_j\le (j+j^2)U^*$. A fully funded cell received one unit
of normalized credit or more when each increment is divided by its
contemporaneous price. It received its saturation price in total, entirely
at prices no larger than that price. Summation by parts gives

$$
F\le2\sum_{j=1}^{K}\frac{Y_j-Y_{j-1}}j
\le2U^*\sum_{j=1}^{K}
  \frac{j(j+1)-(j-1)j}{j}
=4K U^*.
$$

The middle inequality holds for cumulative bounds because $1/j$ is
decreasing. It does not require the same bounds on individual increments.
There is a tighter check. Assign each cell a **different delivery in
the bid that first exposed it**. If both cells are new, equal initial
prices force both deliveries. If just one is new, at least one delivery
occurs, possibly on the other side. A cell funded in phase $j$ thus has
$j$ shared credits plus a distinct private credit, all spent by that
phase. This avoids assuming that the cell's own first delivery occurred
immediately. The assignment works even for a cell never read. Normalizing
by the contemporaneous phase plus one gives

$$
F\le2\sum_{j=1}^{K}\frac{Y_j-Y_{j-1}}{j+1}
\le4 U^*\sum_{j=1}^{K}\frac{j}{j+1}.
$$

### How much can phase totals certify?

Each bid phase reports the largest role count and total dual increment.
For arbitrary evaluation prices $(a,b)$ minimize $a u+b e$ over integers
with $u\le e$ and all inequalities $j u+\min(e,m_j u)\ge Y_j$.
This is a lower bound on $J^*_{a,b}$, even when the policy never bid
at these evaluation prices. The smallest allowed $u$ is the maximum of
$\lceil Y_j/(j+m_j)\rceil$. For each candidate $u$ the smallest $e$ is
$\max(u,\max_j(Y_j-ju))$. The resulting discrete objective is convex.
Beyond the largest $\lceil Y_j/(j+1)\rceil$ it cannot decrease. The checker
uses binary search on first differences. It also checks the phase prices,
dual mass, reserved credit and both normalizations. The public ledger
alone cannot establish that bids correspond to real conflicts.

[All 20 worker checks](../bench/results/crj-posting-oracle/balanced/dispatch.json) ·
[Phase histograms](../bench/results/crj-posting-oracle/balanced/wdbench.jsonl) ·
[Aggregates](../bench/results/crj-posting-oracle/balanced/report.json) ·
[Tradeoff predictions](../bench/results/crj-posting-oracle/balanced/tradeoff.jsonl) ·
[Tail predictions](../bench/results/crj-posting-oracle/balanced/tails.jsonl)

The Python replay at `2b4770bcd2a56e2bc79423caf07c9bac21f856a6` and
the independent Rust worker at `8410c57193ff663b1d01ca26b9eb13a406cb7b08`
agree for both models on the frozen ten batches, including the typed
answer check, phase maximum, funded count, dual sum and all earlier
counters. Peak bid price was 127 on query 143. The phase histogram is
computed by the Python replay. The Rust worker exposes aggregates. The
additional normalized funded-count check uses the same observations.

| Model | Reads | Deliveries | Funded | Dual sum | Phase lower for reads | Phase lower for deliveries |
|---|---:|---:|---:|---:|---:|---:|
| Paired | 74,822 | 598,853 | 74,847 | 3,112,962 | 849 | 25,926 |
| Meeting | 74,769 | 595,955 | 74,794 | 3,112,118 | 846 | 25,883 |

The aggregate phase bounds are weak compared with the exact optima.
Adaptive paired uses 3,806 more reads and 6,468 fewer deliveries than
pure union. At evaluation prices $(1,1)$ its cost is 673,675 versus
676,337. At $(4,1)$ the ordering reverses, 898,141 versus 889,385.
On synthetic `cheap-misses-128` it uses 2,309 deliveries, while on
`tradeoff-forward-256` it uses 57,648 and reads 5,148 cells.
These are untimed work comparisons. The online policy does not run the
offline cut or use the validation traces.

Regenerate with the existing `tails` and `tradeoff` input folders above.
Use a fresh `WORKER` build of the balanced revision for the last two commands.
The [exhaustive check](../bench/results/crj-posting-oracle/balanced/exhaustive.json)
recomputes both endpoints over 3,726,556 prefix vectors per endpoint.
There were no bound violations across 4,096 small cases.

```sh
python3 -B -m bench.vldb.crj.postings.balance_report | cmp - "$r/balanced/report.json"
python3 -B -m bench.vldb.crj.postings.balance_report --exhaustive | cmp - "$r/balanced/exhaustive.json"
for split in tails tradeoff
do
    python3 -B -m bench.vldb.crj.postings.balance_report --predict "$PRIVATE/$split" \
        > "$PRIVATE/balanced-$split.jsonl"
    cmp "$PRIVATE/balanced-$split.jsonl" "$r/balanced/$split.jsonl"
done
python3 -B -m bench.vldb.crj.postings wdbench "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" --balanced > "$PRIVATE/balanced.jsonl"
cmp "$PRIVATE/balanced.jsonl" "$r/balanced/wdbench.jsonl"
python3 -B -m bench.vldb.crj.postings.capture "$SOURCE" "$STORE" "$WORKER" \
    "$PRIVATE/balanced" --balanced
python3 -B -m bench.vldb.crj.postings.dispatch "$PRIVATE/balanced.jsonl" "$WORKER" \
    "$PRIVATE/balanced/probe" --balanced --revision 8410c57193ff663b1d01ca26b9eb13a406cb7b08 \
    > "$PRIVATE/balanced-ledger.json"
```

## A negative certificate using only observed edges

The aggregate phase totals lose the identity of shared obligations.
The [observed-edge proof](../bench/vldb/crj/postings/closure.py) keeps a
subgraph $H$. Insert every delivered edge in the orientation of the query,
reversing reverse-cursor events. Count each edge just once. Skip all free
preflight answers. This proof needs the negative verdicts and the actual
delivered discoveries. It never requests a further adjacency. As with the
other offline comparisons, verifying that the inputs and verdicts are
authentic remains a separate task.

For each remaining negative $(s,t)$, every direct or meeting certificate
must exhaust the forward root $s$ or the reverse root $t$. Exhaustion
requires all vertices reachable in that role in $H$, including its seed.
Each such vertex $v$ requires at least $d_H(v)+1$ distinct cells in that
role, where the degree is oriented and the unit accounts for the list end.

**Proposition 8.** The minimum posting cost of this necessary negative
subproblem equals a cut on two copies of $H$. It lower-bounds $U^*$.

**Proof.** Forward purchases are sink-side and reverse purchases
source-side. Add a forward-to-reverse implication per negative and cost
$d_H(v)+1$ per selected vertex copy. For each $u\to v$ of $H$, add the
infinite arc $v\to u$ in both copies. This requires forward successors of
selected forward vertices and reverse predecessors of selected reverse
vertices. A valid negative proof selects its exhaustion closures, paying
at least this much even for edges discovered using the opposite role.
Conversely, any finite cut selects closed sets containing at least one
required root per demand. Exhausting just those roots in $H$ incurs at
most the cut cost. This proves equality for the subproblem. Edges outside
$H$ or additional positive obligations can increase the true optimum.

A compact alternative pairs mandatory vertices directly. Each record
$(i,u,v,w)$ identifies the negative demand at position $i$, a vertex
reached from its source, one reached backwards from its target, and a
positive integer weight. Either endpoint obligation pays for its vertex.
Require total incident weight at each role-vertex to be at most its degree
plus one. Summing records lower-bounds every solution. The verifier checks
membership and capacities in one pass. The greedy generator uses only
already retained discoveries plus the seed and exhausts at least one
remaining capacity per record, so support is at most twice the number of
vertices. This verifier consumes a private witness stream. The published
evidence contains counts and totals only.

For mixed prices attach one extra choice node per eligible root. Its price
is $\beta$ times a lower bound on its private work. Choosing it forces its
shared seed node. Shared vertex prices are scaled by $\alpha$, and the
negative clauses join the choice nodes. The first private bound sums
oriented degree plus one over that cursor's discovered vertices and seed.
A stronger bound continues from its pending queue in $H$, adding each
newly required vertex once per root. The combined allowance for this
continuation equals the number of delivered events over the whole run.
A stopped walk only weakens its bound. Zero-price terms may be omitted.

**Scope of a seal.** A guard that physically exhausts a search pays for
its entire reachable closure. If another frontier is covered by such
closures in the same role, its remaining events can be delivered
virtually without adding postings. The posting cut is still a lower
bound. Private delivery prices cannot be extended this way. For example
let three starts point to a common hub with three leaves. A disjoint chain
$b_0\to b_1\to b_2\to b_3$ ends in edges to three ordered targets.
The request $b_0\to t_3$ exposes those edges in nine forward events.
On the three disjoint start-to-target requests the first forward search
exhausts in nine events and the other two seal at the hub after two events
each. Total deliveries are 22. Yet every direct negative proof requires
nine events per pair, and the observed negative-only private cut gives 27.
The [regression](../bench/vldb/crj/postings/test_negative.py) checks this
difference explicitly.

### Observed-edge results

[Private cohort aggregates](../bench/results/crj-posting-oracle/closure/report.json) ·
[Per-query counters](../bench/results/crj-posting-oracle/closure/wdbench.jsonl) ·
[Enumeration](../bench/results/crj-posting-oracle/closure/exhaustive.json)

The untimed replay at `20ca1f3e06fca21611adc818c4a2af6fc9e0bf0f`
reproduces the same balanced rows and ordered-reader request counts.
Across the paired arm the greedy packing gives 35,018 with 25,028
records, about 91.8% of the exact posting optimum. The posting cut gives
37,121, about 97.3%. The corresponding meeting counts are 35,026 with
25,029 records, and 37,129 from the cut. Seen-only delivery lower bounds
are 140,625 and 140,034. Continuing through known edges improves both.

| Evaluation prices (α, β) | Paired lower | Paired optimum | Meeting lower | Meeting optimum |
|---|---:|---:|---:|---:|
| (1, 0) | 37,121 | 38,149 | 37,129 | 38,149 |
| (0, 1) | 258,749 | 410,929 | 258,449 | 409,593 |
| (1, 1) | 319,254 | 478,316 | 318,900 | 477,158 |
| (4, 1) | 498,174 | 652,060 | 497,692 | 650,838 |
| (16, 1) | 1,155,242 | 1,188,887 | 1,155,546 | 1,188,863 |

For paired 143 there were 32,056 observed edges and 404,307 negative
demands. The posting cut had 65,350 nodes and 533,767 arcs. The private
completion visited 262,676 known edges. All pending walks fit the
allowance on this query. Those work counts exclude cache lookups, solver
time and proof verification. The public checker revalidates aggregate
consistency. Regenerating the per-edge checks needs the private inputs.
The exhaustive test covers 20,480 comparisons, all without a violation.

```sh
python3 -B -m bench.vldb.crj.postings.negative | cmp - "$r/closure/report.json"
python3 -B -m bench.vldb.crj.postings.negative --exhaustive | cmp - "$r/closure/exhaustive.json"
python3 -B -m bench.vldb.crj.postings wdbench "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" --closure --flow "$PRIVATE/push" > "$PRIVATE/closure.jsonl"
cmp "$PRIVATE/closure.jsonl" "$r/closure/wdbench.jsonl"
```

## When certificates can use other roots

A shared immutable cell and a reusable proof have different optimization
consequences. Cell sharing retains two demand coordinates and an exact
flow cut. Choosing which other roots supply proofs introduces new decision
variables. The following results concern the explicitly defined **offline
delivery** problem. The [small solver](../bench/vldb/crj/postings/guards.py)
and [finite checks](../bench/results/crj-posting-oracle/guard-checks.json)
run separately from the measured operators.

### Protocol

* Open the source and target roles of nonfree demands. Buy a deterministic
  prefix per role-root. Pay one per delivered neighbor or list end, even
  on a previously visited list, with no posting term or eviction. Charge
  helper work exactly once. A planner can advance either direction alone,
  postpone a reverse probe or pay for an otherwise unnecessary prefix,
  even beyond an earlier verdict. This is a static allocation problem.
  It imposes neither paired financing nor online request order.
* A **guard** is an actually exhausted root $K$ in the same role. Its
  closed set $C_K$ includes $K$ and every positive discovery. For a negative
  claim about goal $g$, use only guards with $g\notin C_K$, after testing
  earlier positives. `sole` requires a checkpoint with one pending vertex
  inside one such set. `one` accepts any frontier contained in a single
  eligible set. `union` lets different eligible sets cover different
  pending vertices. These rules can differ. The current partially scanned
  vertex counts as pending. A discharged suffix costs zero and contributes
  **no** additional arrival, guard or delivered event. A root can later pay
  for the remaining physical events to qualify as a guard.
* A **positive relay** composes a nonempty discovery from the current root
  to another opened root $v$ with a physically delivered nonempty discovery
  from $v$ to the goal, in the same role. `arrival` permits immediate use
  after discovery. `head` requires the first prefix to have reached $v$ as
  the current queue head. Both retain proof checkpoints and allow checking
  them after the helper has advanced. No inferred result is fed back as a
  new physical discovery. An optional ordinary meeting only uses the two
  original endpoint prefixes. A root seed alone is never a positive return.
* The opt-in implementation at `b09ac5f90380ad13d1e87045fc55317ba410835f`
  uses paired steps, tests a live queue head on a pivot or list boundary,
  and retains a particular exhausted guard plus targeted root information
  in relay mode. Earlier successful verdicts remain settled. The oracle
  allows more freedom in ordering, financing and availability. Its exact
  work need not be attainable by that implementation.

### Conditional min-cut and an exact small solver

For a chosen set of available guards let $C$ be their goal-excluding
union. A negative axis may stop at exactly the largest end-of-list rank
among reachable vertices outside $C$, or at zero if there are none.
Indeed, once the pending queue is inside $C$, all of its future expansions
stay there by closure. Conversely, after every outside list has ended
no outside vertex can remain pending. This argument holds on directed
cycles. In particular an acyclic seed equal to the goal still needs its
own list end before a guard can rule out a nonempty return.

A relay helper is available once its own prefix reaches a specified
positive rank. Given these foreign threshold truths, each successful
relay lowers one direct axis to a known arrival or queue-head rank. The
ordinary meeting corners remain valid. With foreign purchases fixed,
the remaining problem is the [two-axis cut](crj-theory.md#offline-cut-with-compressed-lengths)
with adjusted thresholds and bounds.

**Proposition 9.** Branching on foreign thresholds suffices for exact
optimization. For prefix intervals $[l_v,h_v]$, temporarily grant every
foreign test $x_v\ge q$ with $h_v\ge q$. Subtract the floors from
each axis, saturating at zero, and charge their sum. Replace any rank
above its ceiling by a penalty exceeding the cost of all complete
searches. The relaxed cut lower-bounds all feasible plans in these
intervals. The direct plan without propagation provides an initial
upper bound.

If the resulting lengths actually justify their guards and relays, they
attain the bound. Otherwise a failed proof used at least one optimistic
test with $x_v<q\le h_v$. Branch on $x_v\ge q$ versus $x_v\le q-1$.
The branches partition all integer plans and settle that test permanently
on each path. Prune when the lower bound reaches the incumbent.
For $q$ distinct foreign tests this requires at most $2^{q+1}-1$
relaxed cuts, plus the initial direct solve. Limits of 500,000 profile
events, one million estimated support tests or stack entries and 10,000
relaxed cuts keep the oracle for small instances. A limit raises an
explicit error. A diagnostic three-element negative instance exceeded the
cut limit. The largest completed negative example took 4,997 cuts.

Free foreign assurances alone can give an arbitrarily poor bound.
Two roots in the same directed two-cycle with separate expensive
unreachable targets can each appear protected by the other. The first
relaxation costs zero. One real exhaustion costs four and saves the
second exhaustion. For positive demands $(0,0),(1,0)$ on that cycle,
direct and head-relay costs without meetings are both three. Arrival
relay costs two by combining the two genuine arcs.

### Hardness boundary

**Theorem 10.** Deciding whether a delivery budget suffices is
NP-complete already on directed acyclic graphs with only negative
demands and physically exhausted guards. Independently, the same holds
on all-positive directed acyclic graphs with a single same-role relay,
with or without ordinary meetings. The constructions use one positive
closure operator (`+`) and active endpoint IDs. There are no free star
identities or missing predicates.

Membership follows by listing and verifying prefixes. Each root scans at
most one copy of each edge and each expanded vertex's end marker.
For both reductions use [Karp's Set Covering, item 6](https://www.cs.umd.edu/~gasarch/BLOGPAPERS/Karp.pdf#page=14)
with $n\ge1$ elements and $m$ nonempty sets $S_j$ whose union is the
universe, and $1\le k\le m$. Empty or trivial inputs can be settled
beforehand. All introduced lengths are polynomial in these dimensions.

**Negative construction.** Choose positive integers $L,R$ with
$2L>k(3n+9)$, $A=2L+3n+9$, and $2R>kA$. Put the budget at
$B=2nR+m+kA$.

1. Each element vertex $u_i$ points to a common hub with $L$ sink
   neighbors. Give each element $R$ distinct private starts, each with
   only one edge, to $u_i$. Each start requests a common disjoint target
   $t$ with $B+1$ private predecessors.
2. A candidate $h_j$ points to exactly its set's element vertices and
   starts an additional private directed chain of four edges. It requests
   a private $z_j$ with no incoming arc and one outgoing arc to a fresh
   sink. All $z_j$ can share that sink. The reverse probe at $z_j$ ends
   immediately. The private chain is deeper than the common leaves and
   keeps a private vertex pending until $h_j$ exhausts.

Given a cover, exhaust each chosen candidate forward for
$2L+3|S_j|+10$ events. Use the one reverse event for every other candidate.
Each replica now needs just its edge and end before its sole pending
vertex is covered. Total cost is at most $B$. This schedule defers the
distracting reverse EOL when buying a helper. It never needs to continue
past a verdict. Mandatory paired progress would stop the helper early.

Conversely $t$ cannot complete within budget or be guarded by a $z_j$.
Each replica must at least finish its private list, and each candidate
needs at least one event. Above this $2nR+m$ baseline, every fully
exhausted forward root costs at least $2L$ extra. There can be at most
$k$ such roots. A candidate covers its set, while an exhausted replica
covers only its own element and can be replaced in the Set Cover answer
by any containing set. If an element remains uncovered, each of its
replicas must also finish the element list, costing at least $2R>kA$
extra. Thus the sets cover all elements. The argument permits any union
of physically exhausted guards and completeness needs only a sole pending
vertex.

Recursive promotion would change the problem. With two singleton sets,
$k=1,L=8,R=16$ the budget is 97 and the physical optimum is 104.
If a shortcut itself issued a guard, pay two reverse EOLs, exhaust the
first replica for 21, and close the first replica of the other element
after four events at the common hub. Promoting that closure lets all 30
other replicas stop after two events, for a feasible 87. This is a
counterexample to extending the reduction to that richer rule.

**Positive construction.** Let $D=k(n+3)+m+3+3nm$ and choose
$2L>D$. The budget is $B=2L(k+1)+D$.

1. Give each element a start $s_i$ and a distinct sink $t_i$. Add
   $s_i\to h_j$ exactly for $i\in S_j$. The $m$ candidates and an extra
   start $z$ all point to $c_0$. A chain of $L$ edges reaches $c_L$,
   which points to every $t_i$ and a further sink $p$. Order $p$ last
   in that forward list and $z$ last in the reverse list at $c_0$.
2. Ask for all $h_j\to p$, $z\to p$, and $s_i\to t_i$.

Given a cover, advance each selected $h_j$ forward to $p$ for $2L+n+3$
events, discovering every target before the final event. Run the reverse
search at $p$ to $z$ for $2L+m+3$ events, settling the other candidate
demands. Each $s_i$ reaches a selected $h_j$ at the front of its queue
in at most $3m$ events. Its own list costs at most $m+1$, and at most
$m-1$ earlier candidates cost two each. The helper's positive prefix
already exists at that moment. This gives cost at most $B$ even with
live head checks and no purchases after a verdict.

For soundness count each $h_j$ with forward work at least $2L$ as a
chosen set. Every uncovered $s_i$ lacks a useful helper, since reaching
$t_i$ from an incident $h_j$ requires more than $2L$. No reverse target
can reach another reverse root. A discovery at distance $d\ge1$ requires
at least $2d-1$ events, including the ends needed before advancing to
the next vertex on a path. Two meeting segments require at least
$2d-2$ in total. Thus every uncovered element costs at least $2L$
in its own disjoint pair of roles. The demand $z\to p$ has no relay and
requires at least $2L$ in two further roles. Since $B<2L(k+2)$, the
chosen sets plus one containing set per uncovered element form a cover
of size at most $k$.

The lower argument also extends to a relay followed by a meeting with the
original reverse cursor. Such a path has at most three nonempty segments,
each witnessed from an eligible root. If $x_i,y_i$ denote the element's
two private lengths and $w_j$ the helper lengths, distance gives
$x_i+y_i+\max_{j:i\in S_j} w_j\ge2L$. Draw one common uniform threshold
in $(0,1]$ and include each set with $z_j=\min(1,w_j/(2L))$ at least that
threshold. Add a containing set for each uncovered element. Expected size
is at most

$$
\sum_j z_j+\sum_i\left(1-\max_{j:i\in S_j}z_j\right)
\le \frac{B-2L}{2L}<k+1.
$$

Some threshold therefore gives a cover of size at most $k$. This extension
is analytical. The solver only composes two physically realized segments
or meets the original searches. Arbitrary path suffix transfer, recursively
inferred guards, mandatory two-sided financing and a single fixed remembered
guard are outside the hardness claims.

Two-hop covering already has its own hardness literature.
[Cohen, Halperin, Kaplan and Zwick, Theorem 4.1](https://web.cs.ucla.edu/~ehalperin/cozygene/publications/papers/labels.pdf#page=4)
state hardness for minimizing a cover of designated directed shortest
paths by hops. Here the cost is the sum of retained deterministic BFS
prefix lengths including list ends. Each newly usable certificate has an
explicit delivery prerequisite at another eligible root. These reductions
locate a boundary for this cost model. Broader priority remains open.

### Finite verification

[Independent checks](../bench/vldb/crj/postings/guard_checks.py) at
`de8ea79b4f4ce276806bc2efdd6ce4e46571a7b2` use literal queues, pending
sets, earlier sole-frontier checkpoints and nonempty arrival masks.
They cover all directed graphs on three vertices with the same four
demands, both orientations and both path closures. The 3,726,556 prefix
vectors yield 18,432 comparisons over nine combinations of guard,
relay and ordinary meeting rules. There were zero discrepancies and
2,196 improvements over the corresponding model without foreign proofs.
On that stencil each role has only one potential partner. An additional
[test](../bench/vldb/crj/postings/test_guards.py) with three source roots
separates one guard from a closed union, at costs 14 and 13.

| Instance | Budget | Direct including ordinary meetings where indicated | Free availability bound | Exact with propagation |
|---|---:|---:|---:|---:|
| Negative, two elements in one set, $k=1$ | 96 | 196 | 65 | 96 |
| Negative, two singleton sets, $k=1$ | 97 | 199 | 66 | 104 |
| Negative, two singleton sets, $k=2$ | 288 | 581 | 194 | 264 |
| Positive, three two-element sets on three elements, $k=1$, head and meetings | 119 | 178 | 54 | 139 |
| Same positive family, $k=2$, head and meetings | 183 | 202 | 60 | 157 |
| Same positive family, $k=2$, arrival and meetings | 183 | 202 | 54 | 153 |

Sizes change with $k$ because each reduction constructs a different
graph. On the positive family with a single set covering 32 elements,
the ordinary meeting optimum is 4,619 events. Head relay costs 372,
and arrival relay 340. These are oracle counts on generated graphs.
The opt-in Rust implementation has a different scheduling contract.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_guards
python3 -B -m bench.vldb.crj.postings.guard_checks | cmp - "$r/guard-checks.json"
```

## One fixed auxiliary per direction

The [independent replay](../bench/vldb/crj/postings/relay.py) follows
`09dbc461019ae9c449faf77016c9333c4e4a5d80`. Here and below costs count
delivered root events. The ordinary optimum $B$ permits direct hits,
physical exhaustion and, if enabled, ordinary meetings. The augmented
optimum $A$ also permits the following positive proof on either side.

1. A principal prefix physically reached its first discovery $h$ other
   than its seed. This is a fixed property of the ordered adjacency.
2. The same-role cursor rooted at $h$ physically discovered the goal.
   The cursor may exist solely for this purpose. All uses of a role-root
   share one prefix, including its use as a principal elsewhere.

There are no guards, recursive proofs or meetings with an auxiliary.
A positive return to the seed still counts as a nonempty delivery for
a direct verdict. The offline solver can buy auxiliary prefixes in
advance and pays for them even when they have no principal demand.
Its existing branching rule now includes these extra threshold variables.
Only the principal variables appear as axes in its conditional cut.

The schedule checks ordinary proofs and already available relay proofs
before each unresolved round. If a principal already reached $h$ and
that helper is unfinished, count one exposure for that role-root.
Every $d$th exposure triggers one helper step. Carry this phase across
pivots and intervening principal advances. Step both due helpers before
advancing both principals unconditionally. A discovery in this round
can first expose a helper in the next. The paired variant omits meetings
and uses $d=1$. The meeting variants use $d=1,2,4$.

### Sharp finite bounds

Write $R$ for principal rounds and $E$ for all deliveries including
assistance. If $R=0$ there is no work. Otherwise for any integer $d\ge1$,

$$
 R\le B,\qquad R\le1+d(A-1),\qquad
 E\le2R+2\left\lfloor (R-1)/d\right\rfloor .
$$

In particular

$$
 E\le 2B+2\left\lfloor (B-1)/d\right\rfloor,\qquad
 E\le (2d+2)A-2d .
$$

**Proof.** At the opening of an unresolved round, every ordinary plan
must extend a current principal prefix. Otherwise its proof would already
be available. Both next principal tokens are delivered in this round,
so a fixed ordinary optimum can pay a distinct token per round.

For the augmented plan consider those two next tokens and each next
token of an exposed unfinished helper. If neither principal needs an
extension, the plan's relay contact occurred within the current prefix.
That helper must still need a further delivery, since a cached hit would
end the pivot. Thus every augmented plan buys a token in this set. Pick
one such token of an optimum each round. Any one token can occur in at
most $d$ rounds. It waits at most $d-1$ exposures, and then either a due
exposure or use as a principal delivers it. An intervening principal
advance consumes the token even when it leaves the phase unchanged.
Round one has no exposed helper and consumes its selected principal token
immediately. This gives the stronger first-round correction. In each
orientation at most $R-1$ exposures occur in total, so at most
$\lfloor (R-1)/d\rfloor$ helper steps occur. Substitution gives both
claims. Only ordered event positions enter the argument. No seek,
CPU, memory or latency bound follows.

**Simultaneous equality.** For one demand $(s,t)$ and $k\ge1$, let $s$
point in order to $h$, then $dk-1$ dead leaves, then $t$. Let $h$ point
to $k-1$ other leaves and then $t$. Give $t$ exactly $dk$ inert incoming
blockers before $h,s$, and the first blocker $k$ private incoming edges.
The reverse helper cannot return a proof and stays active. No ordinary
meeting beats the $dk+1$st forward event. Thus $B=dk+1$ and $A=k+1$,
the latter by paying one contact and $k$ helper events. Round $dk+1$
is the first possible win. Its scheduled forward helper and principal
both arrive at $t$. Each orientation used exactly $k$ auxiliary steps.
This gives $E=2(dk+1)+2k$, attaining both bounds on the same ordered DAG.

**Why carry matters.** Take $n$ sources each pointing first to one common
$h$ and then to the same $n$ ordered targets. Also let $h$ point to those
targets. Give each target $2n+1$ low-ID inert predecessors. Request all
targets, row by row in order. A plan with $n$ first contacts and $n$
auxiliary events covers everything. If counters restart on each pivot
and $d\ge2$, the common forward helper never moves. Each source's first
pivot takes two rounds, but its first round has no forward helper. All
other pivots take one round. The only possible reverse helper step is an
empty list end at the common first blocker. The reverse principals see
only blockers. The principals alone cost $2n(n+1)$.
Hence resetting destroys even a constant guarantee for fixed $d>1$.

### Even a fixed first contact makes exact planning hard

The decision problem $A\le Z$ is NP-complete with or without ordinary
meetings, even on a DAG with only positive requests. This limits the
scope for a general polynomial-sized min-cut construction. Membership
follows by checking a vector of physical prefix lengths. For hardness
start from [Karp's Node Cover, item 5](https://www.cs.umd.edu/~gasarch/BLOGPAPERS/Karp.pdf#page=14).
Use an undirected simple graph with $m>0$ edges and cover budget
$1\le k\le |V|$. Put

$$
 C=4m+1,\qquad L=Ck+4m+1,\qquad Z=mL+Ck+4m .
$$

Create targets $t_i$ for graph vertices. For each edge $e=(i,j)$ with
$i<j$ create two sources $a_e,b_e$, a private target $u_e$, and requests
$(a_e,u_e),(a_e,t_i),(b_e,t_j)$.

* The ordered list of $a_e$ starts with $b_e$, followed by $L-2$ dead
  leaves, $t_i$ and $u_e$. The list of $b_e$ has $L-1$ dead leaves,
  $t_j$ and $u_e$. Both sources see their own public target at rank $L$.
* Give every public target $C-1$ inert incoming blockers before any
  source. Give each private target $Z+1$ such blockers. They have no
  incoming edges. Leaves and targets have no outgoing edges. All lists
  respect one global ID order, with blockers first, $b$ before leaves
  and public targets before private targets. Sharing dead leaves or
  blockers across edges is harmless.

Given a cover of size at most $k$, pick one covered endpoint per edge.
Buy $L+1$ steps for the **other** endpoint's source. That reaches its
own public target and the private target. If that source is $b_e$, also
buy one step for $a_e$ to enable its relay through $b_e$. For all chosen
vertices take the reverse lists through the incident sources. The cost
is at most $m(L+2)+k(C-1)+2m\le Z$.

Conversely, within budget the private reverse lists see only blockers,
so they supply no hit, relay or meeting. Each private demand therefore
forces at least one of its two source prefixes to length $L+1$. Since
$Z-mL<L$, the other has length below $L$. It cannot prove its public
demand forward. A short $a_e$ has only $b_e$ as first contact and that
root cannot reach $t_i$. A short $b_e$ has only a dead leaf. Until the
corresponding public reverse length reaches $C$, its arrivals are only
blockers, disjoint from the forward discoveries and useless as reverse
helpers. Thus vertices with reverse length at least $C$ cover every
edge. There are at most $\lfloor(Z-mL)/C\rfloor=k$ such vertices. All
sizes are polynomial. This reduction concerns the static prefix problem.
It does not impose a forced early verdict or a particular query order.

### Verification of fixed assistance

[Independent checks](../bench/vldb/crj/postings/assist_checks.py) use
literal queues and enumerate all prefix vectors that can improve the
current common upper bound. Early pruning is valid because a nonempty-path
plan without meetings works for the other three variants on this active
stencil. Over all 512 directed three-vertex graphs, both orientations,
both path closures and both meeting rules, 149,520 tested vectors gave
4,096 optima. All agreed with the conditional-cut search. First contacts
improved 1,310 optima over their ordinary counterparts. All 8,192 schedule
checks agreed with independent reachability and respected both bounds.
The [results](../bench/results/crj-posting-oracle/assist-checks.json)
also cover the tight family, reset counterexample and 16 cover thresholds
including both outcomes. These are deterministic event counts.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_assist
python3 -B -m bench.vldb.crj.postings.assist_checks | cmp - "$r/assist-checks.json"
```

## Limits of passive relay

This section concerns the paired `relay-meeting` schedule at
`b09ac5f90380ad13d1e87045fc55317ba410835f`. Here $H$ and $J$ denote
the static head and arrival optima with ordinary meetings. The following
examples are positive, so the guard option makes no difference. They are
**algorithm-specific** gaps. The unrestricted online lower bound below
uses a different family.

### A sharp order of growth

Let $F$ be the longest physical cursor, at most $|E_G|+|V_G|+1$ including
an off-graph start. Against either optimum, even allowing closed-union
guards, passive paired relay costs at most $2F$ times optimum.

To see this, take a feasible plan costing $P$. Mark each principal with
a paid prefix. Every nonfree demand touches a marked root except possibly
a negative covered by a guard union at zero prefix. For each such demand
mark its covered endpoint too. Its seed must belong to some actually
exhausted same-role guard. Charge this additional root to the end of
its seed's list within that guard. Different extra roots can use distinct
tokens, and those tokens are disjoint from the first tokens charged
for positive-length prefixes. In particular a guard's own first event
cannot be the list end of a different vertex. There are at most $P$
marked roots. Every paired round advances at least one of them and each
can advance at most $F$ times. This counting proof needs no ordering
assumption about the requests.

The factor can grow as $\Theta(|V_G|^2)$ on simple DAGs with just two
disjoint demands. Use `dense(n)` in the [generators](../bench/vldb/crj/postings/relay_cases.py)
for $n\ge2$. Put $P=n^2+2n$ in the following construction.

* Use the chain $s\to h\to u\to v\to w\to t$ and $w\to p$, with $t$
  before $p$. The requests are $(h,p)$ then $(s,t)$.
* After $h$ in the list of $s$, add $b$ pointing to $n$ vertices, each
  pointing to the same $n$ leaves. Before $w$ in the reverse list of $t$,
  put $n$ blockers, each with the same $n$ private predecessors. These
  two subgraphs are disjoint. There are $4n+8$ vertices.
* The first request meets at $v$ in three rounds. Thus $h$ has no retained
  hit for $t$ when the second request reaches $h$. In the forward stream
  $v$ arrives at $n+7$, and $w$ at $P+9$. In reverse, $w$ arrives at
  $n+1$, $v$ at $P+3$. No earlier common vertex or direct verdict is
  possible. The second request therefore uses $P+3$ paired rounds.
  Total delivery count is $2(P+6)$.
* A directional plan can advance $h$ through $t$ at rank seven and $p$
  at rank eight. Then it takes just three steps from $s$ to make $h$ the
  head or one step to discover $h$. This is feasible even in the given
  request order, without advancing past an earlier decisive answer.
  To use this relay requires the seven helper steps and at least one
  more event to certify $(h,p)$. The only other possible proofs are
  ordinary. On the second pair the first possible forward/reverse ranks
  for the common chain vertices $(h,u,v,w)$ are
  $(1,4,n+7,P+9)$ and $(P+n+7,P+n+5,P+3,n+1)$. Direct ranks are
  $P+n+11$ forward and $P+n+9$ reverse. Thus $B=P+n+14$ including six
  ordinary events on the first pair, $H=11$ and $J=9$.

A single earlier dead leaf at $s$ (`decoy`) also separates **fixed**
assistance from arbitrary relay. It moves the useful contact to rank two
and its head to rank five, giving $J=10$ and $H=13$. The first forward
helper of $s$ now has just one list end. The reverse helper has $n$
edges and $n+1$ list ends. Neither can answer the demand. The first pair
uses its six principal and four auxiliary events. The second still meets
at $P+3$, with both useless helpers exhausted by then. Hence the $d=1$
assisted schedule costs $2n^2+6n+18$. This does not contradict the bound
against $A$, which restricts the planner to the same first contacts.

### Sparse controls

For `fan(n)` with $n\ge4$, use $s\to h\to u\to t$, also $u\to p$
after $t$, a branch at $s$ after $h$ pointing to a fan of $n$ leaves,
and $n$ private predecessors of $t$ ordered before $u$. The same first
pair meets after one round. The second meets when reverse reaches $u$ at
$n+1$, after forward reached it at four. The resulting $2n+4$ deliveries
compare with $H=7$ and $J=5$ by buying the helper through $t,p$ in four
events. The first pair needs four combined events if the helper reaches
$t$. Without the relay the ordinary minimum is $n+7$ over the two pairs,
by meeting at $u$ on each.

For `binary(k)`, $k\ge2$, even maximum in- and out-degree two suffice
for a gap of order $N/\log N$ on $N=2^k+2k$ vertices. Use a path
$x_0=s,\ldots,x_{2k}=t$, put $h=x_1$, and add $x_{2k-1}\to p$ after
$t$. Attach two complete binary trees occupying distances $1,\ldots,k-1$,
one outgoing after the path at $s$, one incoming before it at $t$.
The first pair meets in $2k-1$ rounds, without discovering $t$ forward.
Both second-pair cursors complete levels $0$ through $k-2$ in

$$
 W=3+2(k-2)+3(2^{k-2}-1)
$$

events. The path leads in forward order, so the midpoint appears at
$W+1$. Reverse processes $2^{k-2}$ leaf ends first and sees it at
$W+2^{k-2}+1=2^k+2k-3$. Until then reverse has not attained depth $k$
and forward cannot exceed depth $k$. Total cost is $2^{k+1}+8k-8$.
The helper reaches $t$ at $4k-3$, then $p$ at $4k-2$. Any plan using
the relay needs those combined $4k-2$ events plus the head or arrival
contact, giving $H=4k+1$, $J=4k-1$. Ordinary proofs alone cost at least
$(4k-4)+(4k-2)$ since each traversed path edge beyond the first per
direction also needs a list end.

## A streaming repair with variable prices

[`relay_cover.py`](../bench/vldb/crj/postings/relay_cover.py) is an
executable reference algorithm for the larger certificate model. Give
it the two role domains of nonfree demands in advance, and a one-pass
iterator of pairs in arbitrary order. A factored input can supply these
domains without enumerating its product. Future pivot order is unknown.
The routine processes every requested pair, even if its answer has
already been certified. It can count positives or call a sink per input
row. This avoids a demand matrix and a verdict table. It does not bound
the time needed to visit the requested pairs.

A token is a next event of one role-root, at a given rank. The positive
integer tariff for that token is known before delivery. Prefixes persist,
and deliveries at different roots are separately priced. Detect all free
and ordinary proofs, any relay at a retained contact, and, if enabled,
coverage of the whole current frontier by completed guards excluding
the goal. A head once attained stays eligible. In arrival mode every
non-seed discovery at a root in the role domain is eligible.

For an unresolved pair form one set of distinct next tokens.

* Include both principal cursors.
* Include all unfinished same-role helpers contacted by either principal.
* With closed-union negatives enabled, also include each unfinished
  candidate guard that has yet to see the goal, including in its seed.
  These can include previously unrelated roots. Without this option
  contacts alone suffice.

**Every feasible allocation hits this row.** A plan extending either
principal hits it directly. Otherwise all of the plan's principal progress
is already visible. A successful relay then requires an observed contact
whose helper still lacks the requisite arrival. For a negative, consider
the union of the plan's complete guards excluding the goal. Each such set
is closed under outgoing edges in its orientation. If a smaller principal
prefix was entirely covered, every later pending vertex is still in the
union. Direct positives have already been checked. Since the present
frontier has not been certified, some supplying guard must be unfinished.
It could not have seen the goal, even at its seed. Its next event is in
the row. A shortcut never manufactures a completed guard.

An example forcing the third bullet has $1\to0$, four unrelated
predecessors of both $2$ and $3$, and requests $(0,2),(1,3)$. The unique
optimum buys just the three forward events of root 1, including the
empty list of 0. The first pivot has no contacts. Its two principal
tokens alone miss that optimum. This example also explains the role
domain requirement when competing against future guards.

**Payment.** Each token starts with residual price equal to its tariff.
Raise a row bid $\delta$ by the least residual of any row token. Deduct
$\delta$ from all row tokens and deliver every token reduced to zero.
Carry all partial credit forward, even when another pivot intervenes.
At least one step occurs per bid. This is simultaneous advancement for
unit prices. Ordinary exhaustion ensures termination on a finite graph.

Let $D$ be peak row size, $Y$ the sum of bids and $C^*$ the optimum
for the enabled certificates and tariffs. The rows hitting every proof
and the per-token capacities give

$$
 Y\le C^*,\qquad
 \mathrm{cost}\le\sum_i\delta_i|\mathrm{row}_i|\le DY .
$$

The first inequality follows by charging each bid to one row token
bought by an optimum. The others follow since every delivered token
has been fully paid. The optional charge callback streams the dual
certificate for checking. The proof is the standard sparse covering
argument, consistent with
[Koufogiannakis and Young](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf).
The model-specific step is finding a hitting row from the currently
visible BFS prefixes, especially for negative certificates.

Extra state consists of one cursor and a residual price per role-root,
its discoveries, contacts and pending queue, and one temporary row and
frontier. Contact sets contain only physically discovered roots. All
term sets together can still be large. Full union guards can require
scanning both entire role domains and their reached sets. Arrival and
head modes without guards confine a row to two principals plus their
exposed helpers. For `dense(n)`, row width is at most three. Arrival
repair takes 20 events and head repair 24. The first pair consumes six.
The second spends one or three ordinary rounds before exposing $h$,
then four rounds of three deliveries to take $h$ from rank three to
seven. This is a prefix result, separate from the measured Rust policy.

### Linear dependence is intrinsic in the prefix-only information model

Assume the only observations are ordered next tokens at the declared
role-roots. Even with unlimited computation and known demand order, a
randomized certifier against these optima can have expected ratio
$\Omega(d)$ for $d$ available candidate helpers. This lower bound does
not cover arbitrary adjacency probes, jumps, precomputed reachability
indexes, a revealing dictionary order or an oracle for the right helper.
It concerns **all** always-correct algorithms limited to those streams
and the stated proof rules. The earlier dense counterexample alone
would not imply it.

Use `hidden(d,L,w)`, $L\ge d\ge2$, and write $M=2L+1$. There are
requests $(h_i,z)$ for $i=0,\ldots,d-1$ followed by $(s,t)$. Root $z$
is active with an empty reverse list. The first $d$ requests are
negative and can share that one list end. Root $s$ points in order to
all $h_i$. Each $h_i$ leads down its own chain of $L$ edges. Its last
vertex points to $t$ if $i=w$ and to an irrelevant sink otherwise.
In the reverse list of $t$ put $dM$ inert predecessors ahead of the
winning terminal. The order and all vertex IDs are fixed across winners.

The terminal edge of any $h_i$ is its $M$th token. The first $dM$ tokens
from $s$ are identical across winners, as BFS must scan all earlier
levels. The same holds at reverse $t$. Thus until the algorithm has
spent $dM$ on one of these principals, it can detect the winner only
by paying through candidate terminals. A positive certificate requires
the winning terminal even if the other $d-1$ candidates are ruled out.
This remains true with closed-union guards.

For a uniformly hidden winner and fixed random tape, order the candidates
by first terminal tests along the sequence of misses, appending untested
candidates arbitrarily if a principal reaches $dM$. For winner of rank
$j$ in that order, the spend is at least $jM$. Partial interleaving
cannot lower it. Averaging over winners and then tapes gives expected
work at least $(d+1)M/2$. In contrast the exact arrival and head optima
for zero-based winner $w$ are

$$
 J_w=1+M+w+1,\qquad H_w=1+M+d+1+2w .
$$

The winning relay needs its $M$ tokens and the stated contact rank at
$s$. A separate event is necessary to solve all the other negative
requests. Reverse $z$ suffices. Direct and meeting alternatives need
at least $dM+1$ at one principal to touch the hidden part, no cheaper
for these parameters. There is no other useful relay. The static plans
may pay for a helper beyond the earlier verdict on $(h_w,z)$.

For some fixed winner the expected ratio is at least the lower bound
on average spend divided by average optimum. With $L=d^2$ this is
asymptotic to $d/2$ for either contact rule. Deterministic algorithms
can face the last candidate. There are just $d+3$ role-roots in total.
No logarithmic-in-domain bound is possible here from price balancing
or randomization alone. This leaves room for algorithms using other
information channels.

### Finite checks of the gaps and repair

The [public receipt](../bench/results/crj-posting-oracle/relay-checks.json)
includes all winners at $d=2,4,8,16$, checking identical observations
through the indicated prefixes and both exact optima. At $d=16$, summed
search work is at least 69,768 versus the summed arrival optima of 8,360.
At $n=128$ on the dense family the ordinary optimum is 16,782, passive
relay uses 33,292 events and the static head optimum is 11.

For every directed three-vertex graph, orientation and path closure,
[the checker](../bench/vldb/crj/postings/relay_checks.py) exercises head
or arrival contacts, guards on or off, meetings on or off, and two fixed
tariffs. It replays each request sequence and its reverse in one stream.
All 32,768 schedules agree with independent reachability. Every row
intersects an exact unit-cost prefix plan, and no token exceeds its
tariff. For unit costs the dual and actual payments bracket the exact
optimum. A [separate weighted test](../bench/vldb/crj/postings/test_relay.py)
checks every feasible prefix vector of a small cyclic instance. No
weighted optimum is inferred from the unit-cost solver.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_relay
python3 -B -m bench.vldb.crj.postings.relay_checks | cmp - "$r/relay-checks.json"
```

## Comparing passive, paced and guarded workers on the frozen ten

This [ledger](../bench/results/crj-posting-oracle/relay/) compares worker
counters with an [independent simulation](../bench/vldb/crj/postings/relay_dispatch.py).
It covers 160 successful runs, one per strategy per query. Each replay
first checks the exact ordinary trace at its frozen digest, then runs
the corresponding policy on the same ordered pairs and disk adjacency.
Every verdict matches the ordinary replay. Worker result counts and typed
digests agree with the independent HDT reference. Each worker's event,
edge, round, relay, guard, exposure, auxiliary step and citation counts,
where emitted, agree with the simulation. No eligible batch fell back.
On this cohort physical seek counts equal events. The timing and data
structures needed per event can differ substantially.

The records use four opt-in revisions, independently of later integration.

| Ledger | Worker commit | Evidence |
|---|---|---|
| relay | `b09ac5f90380ad13d1e87045fc55317ba410835f` | [Closure and passive relay](../bench/results/crj-posting-oracle/relay/relay.jsonl) |
| assist | `09dbc461019ae9c449faf77016c9333c4e4a5d80` | [First contact](../bench/results/crj-posting-oracle/relay/assist.jsonl) |
| frontier | `deac314db805069e7c4cc3351cc6824a72f8e923` | [Several pending exits](../bench/results/crj-posting-oracle/relay/frontier.jsonl) |
| cited | `24bb50bc5e3125eb87695814fb533561289bf473` | [Earlier verdicts](../bench/results/crj-posting-oracle/relay/cited.jsonl) |

Frontier modes test at a new pivot and after a completed list on the
relevant side. Scan up to four or sixteen unexpanded vertices, including
the current one, skipping the already scheduled seed on a nonempty
return. A retained positive at any inspected exit suffices. A negative
requires *all* pending exits, including those beyond a truncated scan,
to have been checked and covered. The worker uses direct exhaustion at
that exit's root or a remembered closed set excluding the goal. The latter
comes from the completed root with the largest nonempty discovery count
seen so far, keeping the first on ties. Guarded modes use four exits plus
the fixed first helper every 1, 4 or 16 eligible exposures.

Cited modes additionally look up each unresolved non-seed exit $v$ in
the table of strictly earlier final decisions. For forward search use
$(v,t)$, for reverse use $(s,v)$. A positive certifies a composition
with the physical path to that exit. A negative closes just that exit.
This is sound by induction on decision order, including earlier results
that used the same rule. Earlier direct hits are tested first and a
negative scan must still be complete. A newly allocated slot, the
current decision and speculative future answers are ineligible. A
citation adds no physical delivery and cannot itself create a physically
exhausted guard.

The table sums ten runs per policy. Opened root counts include auxiliary
roots. The principal-only totals are 16,432 forward and 17,751 reverse.
The [predictions](../bench/results/crj-posting-oracle/relay/predictions.jsonl)
keep the principal counts at batch level and opened counts within each
policy, mirroring the worker's `sources` and `targets`.

| Policy | Events | Edges | Positive relays | Seals | Auxiliary events | Forward roots | Reverse roots |
|---|---:|---:|---:|---:|---:|---:|---:|
| closure-paired | 610,014 | 376,069 | 0 | 15,834 | 0 | 16,432 | 17,751 |
| closure-meeting | 606,908 | 373,931 | 0 | 15,769 | 0 | 16,432 | 17,751 |
| relay-paired | 481,972 | 290,975 | 558 | 31,192 | 0 | 16,432 | 17,751 |
| relay-meeting | 481,670 | 290,800 | 187 | 31,180 | 0 | 16,432 | 17,751 |
| assist-paired | 705,786 | 431,017 | 255 | 0 | 86,074 | 17,457 | 20,365 |
| assist-meeting | 704,846 | 430,430 | 98 | 0 | 85,540 | 17,455 | 20,366 |
| assist-half | 692,529 | 425,377 | 91 | 0 | 57,465 | 17,477 | 20,456 |
| assist-quarter | 681,608 | 420,548 | 83 | 0 | 33,874 | 17,492 | 20,499 |
| frontier4 | 391,204 | 229,824 | 280 | 43,752 | 0 | 16,432 | 17,751 |
| frontier16 | 378,934 | 222,128 | 311 | 46,804 | 0 | 16,432 | 17,751 |
| guarded | 345,052 | 199,281 | 552 | 81,639 | 69,282 | 17,524 | 20,190 |
| guarded4 | 352,887 | 206,575 | 419 | 57,397 | 28,711 | 17,550 | 20,347 |
| guarded16 | 371,318 | 217,920 | 325 | 44,470 | 8,852 | 17,553 | 20,388 |
| cited4 | 381,054 | 223,237 | 335 | 44,767 | 0 | 16,432 | 17,751 |
| cited16 | 369,340 | 215,940 | 371 | 47,350 | 0 | 16,432 | 17,751 |
| guarded-cited | 342,247 | 197,502 | 559 | 83,219 | 68,955 | 17,525 | 20,197 |

Ordinary meeting consumed 666,578 events and its summed prefix optimum
was 409,593. Some stronger certificate models can beat the latter.
The ordinary optimum is therefore unsuitable as their lower bound.
The original round upper bound still applies whenever the preflight
detects every ordinary proof. Likewise, extra shortcuts preserve the
paced upper bounds against first-contact plans provided every first
contact proof is still tested and unfinished exposures still count.

Pure assistance spends more events than ordinary meeting on these ten.
Guarded cuts 136,618 events from relay-meeting, but 136,274 of this
difference comes from `c2rpqs/143`. Each wins five queries. Adding
citations to guarded saves 2,805 more events overall, improving three,
tying three and regressing four. Excluding `c2rpqs/143`, it *adds* 1,680.
These are pooled counts on a small fixed cohort. They do not support a
general latency ranking or a default change.

| Policy | Citation misses | Prior negative | Prior positive | Predicted misses at unopened roots |
|---|---:|---:|---:|---:|
| cited4 | 321,480 | 2,607 | 29 | 299,770 |
| cited16 | 794,409 | 3,184 | 29 | 752,260 |
| guarded-cited | 214,452 | 1,742 | 13 | 187,498 |

The last column is a replay-only diagnostic. In these retaining workers
every earlier decision opened both principals, even a zero-cost answer.
Thus a missing same-role root proves that a lookup would miss. The
measured cited commit made those lookups. Counts include unsuccessful
attempts inside scans that never completed a proof.

### Reproducing the dispatch ledger

The public checker reads only redacted records. Regenerating the
forecasts uses the same private captures and reader as the earlier
reproduction. Keep the worker checkout separate from the checker.
Each private probe uses a fresh output directory. Supply the worker
built from the exact revision of the chosen label in the table.
Repeat capture and projection for each of the four labels. Binary and
run file digests vary across builds. Never publish the probe files or
the graph reader's private responses.

```sh
d=bench.vldb.crj.postings.relay_dispatch
python3 -B -m unittest bench.vldb.crj.postings.test_frontier
python3 -B -m "$d" report
python3 -B -m "$d" forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" > "$PRIVATE/predictions.jsonl"
cmp "$PRIVATE/predictions.jsonl" "$r/relay/predictions.jsonl"

label=cited
revision=24bb50bc5e3125eb87695814fb533561289bf473
python3 -B -m "$d" capture "$label" "$SOURCE" "$STORE" "$WORKER" "$PRIVATE/$label"
python3 -B -m "$d" project "$label" "$PRIVATE/predictions.jsonl" \
    "$WORKER" "$PRIVATE/$label/probe" --revision "$revision" > "$PRIVATE/$label.jsonl"
```

### Checking the unopened-root filter separately

The [follow-up ledger](../bench/results/crj-posting-oracle/relay/skip.jsonl)
covers `2383586f45a203f0deed208f7dd47d0ed7b1cb4c`. Use `label=skip` and
that revision with the same capture and projection commands. The public
report also checks these runs. The checker subtracts only the previously
predicted misses at unopened same-role roots. No measured counter from
the filtered build enters that prediction.

| Policy | Earlier verdict lookups | With filter | Lookups removed |
|---|---:|---:|---:|
| cited4 | 324,116 | 24,346 | 299,770 |
| cited16 | 797,622 | 45,362 | 752,260 |
| guarded-cited | 216,207 | 28,709 | 187,498 |

All 30 runs match those per-query predictions. The total across these
three strategies drops from 1,337,945 to 98,417 lookups. Each run keeps
its earlier hits, certified exits, principal rounds, auxiliary steps,
graph events and typed answer. This is a count of verdict-table probes.
It predicts neither a proportional speedup nor an I/O saving.

## Recovering a two-coordinate cut with earlier verdicts

There is a tractable alternative to choosing independent helper prefixes.
Fix the order of **distinct** demands within one batch, predicate, path
closure and direction. For demand $i$, the table $T_i$ contains exactly
the truth values of earlier demands $1,\ldots,i-1$. Unknown is a third
state, never a negative. No future verdicts are available. The planner
must prove the earlier rows too. It may choose the physical prefixes
but cannot change this ordering. Repeated inputs reuse their first
decision and retain their ordinary bag multiplicity.

### Frozen seed lists

For a pivot $(s,t)$, each original BFS stream starts by scanning the
seed's posting. Use width $w\ge1$. Keep the first $w$ distinct non-self
neighbors from this posting in each orientation, $U$ forward and $V$
reverse, even after both traversals reach deeper levels. Each arrival
is eligible immediately. A side becomes **complete** only after the
seed's own list end, if its number of non-self neighbors is in $[1,w]$.
An empty non-self list is then physically exhausted and needs no extra
rule. Retain the first $w$ positives even if the list overflows. Never
use a truncated side as a complete negative cut.

Always check direct hits, ordinary physical exhaustion and meetings
first. Additional certificates are as follows.

* A true earlier answer on $(u,t)$, $(s,v)$ or $(u,v)$ for a retained
  $u\in U,v\in V$ gives a positive. In the first two cases only the
  indicated endpoint needs a discovery.
* With $U$ complete, all earlier answers on $U\times\{t\}$ false suffice
  for a negative. The symmetric rule uses complete $V$ and
  $\{s\}\times V$.
* With both complete, all earlier answers on $U\times V$ false suffice.
  Every cell must be known. Neither a missing verdict nor a skipped
  diagonal can be counted as a negative.

**Soundness.** Proceed by induction on the demand order. A positive
uses one or two original edges and an earlier correct answer. Thus it
has nonzero length even when the earlier answer allowed identity.
For the negative rule, assume a path exists and choose a shortest
witness of the required kind. Zero-length identities were already
handled. A one-edge path is a direct discovery on a complete side.
For a longer shortest path, the first and last edges are non-self,
including when a shortest positive cycle is required. With one side
complete, deleting that first or last edge leaves a nonempty path in
contradiction to its negative citation. With both sides complete and
a two-edge path, the middle vertex already gives an ordinary meeting.
Otherwise the middle subpath is nonempty and contradicts one of the
rectangle's earlier negatives. The meeting check is essential. On
$s\to u\to t$ with no other edges, an earlier plus verdict for $(u,u)$
is false, yet $(s,t)$ is true. Seed self-loops still count as direct
positive returns, even though they are excluded from the lists.

**Persistence.** Each eligible discovery has a fixed event rank.
Completion becomes permanent at a fixed list end or is never eligible.
The table for this pivot is fixed. Once a witness exists it remains
available at every larger prefix pair. Unlike a live queue, the frozen
lists need no history of earlier frontier states. The implementation
at `e3fcee753313bb380856af72d18b6cd5131fd384` stores a saturated count at
the seed list end, including on a deciding round. It reconstructs the
neighbors from the retained discovery order. A deeper arrival can never
change the original count.

When a new pivot opens, test the retained lists again against its current
earlier table. Within the pivot, only newly eligible entries and the
complete flags can change the result. For $a$ new left entries test
them against the right seed and current right list, and symmetrically
test new right entries against the left seed and old left list. Avoid
testing new-new pairs twice. Tracking whether each of the three possible
negative covers still consists entirely of false cells needs three
Booleans. There are at most $w^2+2w$ verdict probes per distinct pivot
and $O(w)$ temporary cells. This is a bound on extra table lookups,
separate from physical graph events. No product table is constructed.
A missing retained role proves that no earlier verdict could have
opened it. Skipping such a probe must still disable its negative cover.

### Exact optimum and paired guarantee

Let $D_w$ be the least total number of delivered prefix tokens proving
all demands under these rules. This comparator retains the ordinary
certificates and the above chronological rules. It excludes independent
physical helper proofs and other guard policies. Denote a direct
neighbor rank by $a_u$ or $b_v$ and the complete seed list end by
$e_s$ or $e_t$. Form the ordinary staircase for each pair, then add the
following points when their respective prior facts exist.

| Extra witness | Forward and reverse threshold |
|---|---|
| True earlier left, right or joint contact | $(a_u,0)$, $(0,b_v)$ or $(a_u,b_v)$ |
| All false at a complete left or right side | $(e_s,0)$ or $(0,e_t)$ |
| All false at both complete sides | $(e_s,e_t)$ |

Drop dominated points. Every threshold is on the two principal streams.
Although proving an earlier answer costs work, its truth is fixed by the
graph. A plan satisfying every such staircase can realize the chosen
proofs in order. At each pivot its cited rows have already been proved,
possibly by other citations. Conversely any feasible plan satisfies
every staircase. Thus no third-root activation variable is needed.
This is precisely where the fixed-first-physical-helper hardness
reduction stops applying. The ordinary threshold cut is exact.

Let $R$ be the number of paired rounds when all these rules are checked
before another step. Every feasible plan extends one of the current
principal prefixes at an unresolved pivot. Otherwise monotonicity and
the common earlier table would make its proof available already. Both
next tokens are consumed, so each round charges a distinct optimum token.
The delivered prefixes themselves certify the entire sequence. Hence

$$
 R\le D_w\le 2R,\qquad D_{w+1}\le D_w\le B .
$$

The ratio two is attained by one unresolved demand with an empty
forward list and a known predicate. Increasing the width preserves
every previously eligible contact and complete list. These comparisons
are for a fixed order. They do not imply monotone online work in width.

[The solver](../bench/vldb/crj/postings/spoke_cut.py) also supports the
[partial prefix method](crj-prefix-inspection.md). An unobserved witness
must require at least the next unknown event on one side. In particular
a visible but unfinished seed posting never supports a negative without
its list end. Earlier truth values remain fixed during refinement. The
optimistic and witnessed staircases therefore give valid lower and upper
bounds. The solver purchases extra *inspection* events separately from
the operator count until the two cut values agree or a limit is reached.

Transitivity and using prior reachability information have substantial
precedent. For example, [O’Reach, section 4.2](https://drops.dagstuhl.de/storage/00lipics/lipics-vol190-sea2021/LIPIcs.SEA.2021.13/LIPIcs.SEA.2021.13.pdf#page=8)
uses reachability sets around preselected vertices for both positive
and negative decisions. Here the available facts are exactly earlier
mandatory demand verdicts. The claim concerns the specific cost and
ordering model above, including both-sided negative certificates.

### Early bridges and order dependence

There is an unbounded gain over the ordinary prefix optimum even at
width one. For $n\ge2$ create a pair $(u,v)$ and then $n$ disjoint
pairs $(s_i,t_i)$, with $s_i\to u$ and $v\to t_i$. Give $u$ exactly
$n$ leaf children and $v$ exactly $n$ source parents distinct from the
other vertices. In the positive version also add $u\to v$ last in
both endpoint postings. In the negative version omit that edge.

| Version | Ordinary optimum | Chronological optimum | Paired chronological events |
|---|---:|---:|---:|
| Positive | $(n+1)+n(n+4)$ | $(n+1)+2n$ | $2(n+1)+2n$ |
| Negative | $(2n+1)+n(2n+3)$ | $(2n+1)+4n$ | $2(2n+1)+4n$ |

In the positive version the first pair needs $n+1$ deliveries by either
direction. Each outer pair ordinarily needs $n+4$, by meeting at $u$
or $v$ with ranks 1 and $n+3$. No other vertex is common and direct
discovery cannot be earlier. The earlier true pair reduces this to
one event at each side. In the negative version the first pair needs
$2n+1$ events on a side for exhaustion. An outer pair needs $2n+3$
without citations. The unique available rectangle instead needs two
steps per side, including each seed list end. All principal roots are
distinct, and earlier outer pairs supply no contacts for later ones.
The costs therefore add. Moving $(u,v)$ to the end eliminates both
improvements, so a fixed-order theorem cannot silently change order.

Even though $D_w$ is nonincreasing, wider windows can increase online
work. Use edges $0\to1,2,5$, $2\to3$, $3\to6$ and $5\to6$, also
$4\to6$. Request $(2,3),(0,6),(0,5),(5,6)$. Width one advances to the
ordinary meeting at 5, preparing both later answers. Width four uses
the earlier true rectangle one round sooner and then needs two separate
rounds. The optimum drops from seven to six, but paired events grow
from eight to ten.

### Verifying frozen windows

The [finite checker](../bench/vldb/crj/postings/spoke_checks.py) tests
all 512 directed graphs on three vertices with the stencil
$(1,2),(0,0),(1,0),(0,2)$ forward and in reverse request order.
It uses both graph orientations, both path closures and widths one and
four. Literal adjacency slicing, independent pending queues and prior
truth masks agree with the threshold staircases on 1,640,832 physical
prefix pairs. All 8,192 partial-inspection optima agree with the complete
cuts and bracket the schedule between one and two times optimum.
Chronological proof reduced 688 of those optima. These [counts](../bench/results/crj-posting-oracle/spokes/checks.json)
also include the order-dependent families. Additional tests cover
truncation, initial self-loops, deciding list ends, later deeper
discoveries, missing predicates, off-graph identities and the seven-node
width counterexample.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_spokes
python3 -B -m bench.vldb.crj.postings.spoke_checks | cmp - "$r/spokes/checks.json"
```

### Measured chronological schedules and exact cuts

The [private replay driver](../bench/vldb/crj/postings/spoke_dispatch.py)
uses the same ten first-distinct batches and the meeting trace commitments.
The [public ledger](../bench/results/crj-posting-oracle/spokes/runs.jsonl)
covers all 30 worker runs at `e3fcee753313bb380856af72d18b6cd5131fd384`.
All typed answers agree with the independent reference. No eligible
batch fell back. Every event, edge, round, prior-table hit or miss, seal,
relay and two-sided verdict agrees with the independent replay. The
[cut receipts](../bench/results/crj-posting-oracle/spokes/predictions.jsonl)
include the successive lower and upper bounds. All 20 chronological
optima closed exactly. Only the offline inspection uses those extra
events. The ordinary optima come from the earlier prefix inspection.

| Policy | Worker events | Edges | Rounds | Exact optimum | Extra offline inspections |
|---|---:|---:|---:|---:|---:|
| meeting | 666,578 | 413,589 | 333,289 | 409,593 | See original prefix receipts |
| spokes1 | 587,922 | 357,717 | 293,961 | 361,926 | 208,359 |
| spokes4 | 571,764 | 344,761 | 285,882 | 352,586 | 198,813 |

| Policy | Prior misses | Prior negative | Prior positive | Seals | Two-sided seals | Two-sided positives |
|---|---:|---:|---:|---:|---:|---:|
| spokes1 | 8,169 | 2,699 | 38 | 2,083 | 17 | 2 |
| spokes4 | 22,772 | 4,704 | 49 | 2,385 | 19 | 3 |

The two widths reduce total graph events relative to ordinary meeting
by 11.80% and 14.22%, respectively. Each improves seven queries and ties
three. On `c2rpqs/143` the exact optima are 397,758, 351,671 and 342,344
in table order. That one query supplies 93,426 of the 94,814 saved events
at width four. These are work counts, with no wall-time guarantee.
The two-sided columns count which proof was selected. Assessing the
marginal benefit requires replaying the schedule without those proofs
because a different stop changes later prefix lengths.

The public command rechecks per-query comparisons and the arithmetic
of bound refinement. Privately regenerating the cuts also checks the
native proposed flow on each pass. Use the original `SOURCE`, `STORE`,
`READER`, ordinary trace directories and `flow` helper specified above.
Set `WORKER` to a separately built `wdbench-ids` at the indicated revision.

```sh
s=bench.vldb.crj.postings.spoke_dispatch
python3 -B -m "$s" report
python3 -B -m "$s" forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" "$PRIVATE/flow" > "$PRIVATE/spokes.jsonl"
cmp "$PRIVATE/spokes.jsonl" "$r/spokes/predictions.jsonl"
python3 -B -m "$s" capture "$SOURCE" "$STORE" "$WORKER" "$PRIVATE/spoke-worker"
python3 -B -m "$s" project "$PRIVATE/spokes.jsonl" "$WORKER" \
    "$PRIVATE/spoke-worker/probe" --revision e3fcee753313bb380856af72d18b6cd5131fd384 \
    > "$PRIVATE/spoke-runs.jsonl"
```

## Blind scheduling across demand orders

Suppose the entire finite demand table is known. The graph is initially
hidden. A scheduler can advance deterministic endpoint streams and inspect
all deliveries retained so far. It can finalize demands in any order.
Every citation must still point to an **already finalized** demanded pair.
Stable row replay restores multiplicities and the input order. There is no
charge for finding a table entry in this graph-delivery model.

Write $D^*_w=\min_\pi D_w(\pi)$ for the best directional prefix plan
over all permutations of the distinct pairs. A plan can choose its order
and prefixes with full graph knowledge. It must supply the same proofs as
before, with that permutation determining the earlier facts. In particular
a cycle of unsupported citations cannot stand in for a proof. The following
[policy](../bench/vldb/crj/postings/sink.py) needs no graph advice.

1. Start a depth-first search at the earliest unfinished pair in input
   order. On entry to any pair, check the zero rule, then ordinary
   direct, meeting and exhaustion proofs. Then test its delivered seed
   windows against the table. Probe $U\times\{t\}$, $\{s\}\times V$,
   then $U\times V$ in forward-major discovery order. A complete axis
   works even if the opposite cursor has never advanced. As before,
   a diagonal contact would already imply a direct or meeting witness.
2. If any visited pair can be certified, finalize that one pair, discard
   the traversal and restart. Otherwise its outgoing links go to every
   **unfinished demanded** contact just inspected. Include contacts
   from incomplete lists. Their signs need not be known. An absent
   demand gives no link and cannot count toward an all-false cover.
3. Use [Tarjan's strongly connected components algorithm](https://doi.org/10.1137/0201010)
   until its first component pops. This is a sink among all unfinished
   pairs. Any outgoing link would have been explored, and no other
   component has popped yet. Take the members in pop order. Visit each
   member's forward and then reverse role, keeping the first occurrence
   of each distinct oriented root. Deliver one next token to each such
   root, even if one step is already decisive. Restart.

Each traversal sees an immutable state. Thus early exit on any available
proof needs no incremental maintenance of the dependency graph. There
is no speculative acceptance of unresolved contacts.

### Charging against every order

Let $R$ count component rounds, $d_i$ count distinct oriented roots of
the chosen component at round $i$, $d=\max_i d_i$ (zero if empty) and
$E=\sum_i d_i$. For the realized finalization order $\hat\pi$,

$$
 R \le D^*_w \le D_w(\hat\pi) \le E \le dR \le dD^*_w.
$$

**Proof.** Fix any feasible ordered plan, independently of the online
traversal. Consider the first member of the chosen component in that
plan's order. If neither of its planned principal prefixes extends the
corresponding current one, all the plan's required physical witnesses,
seed contacts and permanent list-end flags are already visible. Each
earlier fact the plan uses is either finalized by the algorithm or
appears as an unfinished outgoing link. Such a link stays inside the
sink, contradicting the choice of first member. All required facts must
therefore be finalized, in which case the traversal would have found
a proof and exited. Hence the plan contains at least one of this
round's next tokens.

The tokens are disjoint across rounds because every listed role advances
once, including when it belongs to several members. So $R$ lower-bounds
every plan. Conversely the realized prefixes and finalization order
themselves form a plan. This proves the inequalities. Every unresolved
pair has two live principal streams, as exhaustion alone would suffice.
The finite process must therefore terminate.

If all selected components are singletons the ratio is at most two.
With cycles, $E/R$ gives a possibly much sharper retrospective bound
than the largest $d_i$. One can also use the minimum of $E$ and the
optimum for **any** fixed order as an upper bound on $D^*_w$. These
are bounds on total work for the distinct batch. They assume access to
the full table of requests, unlike an online arrival model.

### Traversal cost and interruption

With $m$ distinct pairs, each visited frame makes at most $w^2+2w$
table probes. Retaining only links to demanded pairs needs
$O(m(1+w)^2)$ space in the worst traversal, plus retained BFS state.
No table of all pairs of role roots is needed. There are $m+R$
traversals and at most $m(m+R)$ frame entries. The cost of checking
ordinary meetings against retained arrivals is additional. A good
event bound alone does not imply a good CPU or memory bound.

A limit before a round leaves the disjoint-row lower bound intact.
If execution stops within a round, include its full set of candidate
tokens once in the lower-bound argument. They are disjoint from all
earlier rows and the actual deliveries in that last round are at most
its size. The work already spent is thus still bounded by $dD^*_w$,
including that candidate row in $d$. A retry from scratch must add its
own cost. For instance a fresh ordinary paired schedule adds at most
$2B$, which may be unbounded relative to $D^*_w$ on the bridge family.
The [checker](../bench/vldb/crj/postings/test_sink.py) raises a limit
error instead of emitting a partial answer or claiming a successful run.

### Hidden exit lower bound

For $2\le k\le L$, demand $(h_i,t)$ for each of $k$ distinct vertices
in cyclic order. The posting of $h_i$ starts with $h_{i+1\bmod k}$,
continues with $L-2$ private leaves, and ends in a single edge. Exactly
one hidden winner ends in $t$. Every other posting ends in a shared
dead end. Give $t$ another $kL$ parents with no incoming edges, ordered
before every $h_i$ in the reverse posting. Select IDs so all posting
orders agree with ascending ID. All answers are positive.

$D^*_w=L+k-1$ at any positive width. Expose the winning edge with
$L$ deliveries, then cite around the cycle in predecessor order for
one delivery per other source. For the reverse inequality, until
the $(kL+1)$st reverse token no reverse prefix helps. Every source
needs a forward delivery, and the first proof needs at least $L$
on its principal stream. The reverse alternative costs at least as much.

The blind policy first has $k$ singleton rounds, discovering one
dependency at a time. It then takes $L-1$ cycle rounds of $k+1$ roles
each. After a direct proof at the winner all other rows follow by
citation. Thus $R=k+L-1$ and $E=2k+(k+1)(L-1)$. The ratio approaches
$k+1$ at fixed $k$ as $L$ grows. With $k=16,L=256$ the policy pays
4,367 against 271 deliveries.

The linear dependence is intrinsic to this access model. Even a policy
that can advance roles individually must expose an exit before it can
give the first proof. Until a hit, terminal-edge tests follow a fixed
miss transcript for a deterministic policy. Each distinct tested
posting costs at least $L$ deliveries, even if reached through a
different source. The reverse alternative costs more than $kL$.
Placing the winner last forces at least $kL$. With a uniformly hidden
winner the mean cost is at least $(k+1)L/2$, by summing its possible
positions in the miss order. If the policy switches to the reverse
alternative, it pays at least as much for every remaining position.
Averaging this argument over random tapes gives a fixed input with at
least that expected cost for every always-correct randomized policy.
For $L=k^2$ this is an $\Omega(k)$ ratio even at width one. The proof
excludes arbitrary graph probes, order advice and inferences from a
promise that all answers are positive.

### Finite all-order checks

The [independent enumerator](../bench/vldb/crj/postings/sink_checks.py)
constructs literal prefix certificates for each set of earlier facts
and solves the directional cut for every permutation. It checks that
every charged row intersects each resulting optimum and that the
realized order is feasible. The [receipts](../bench/results/crj-posting-oracle/sink/checks.json)
cover both path closures, both orientations and widths one and four.

| Graph family | Instances | Permutations evaluated | Charged rows | Non-singleton rows | Largest observed ratio |
|---|---:|---:|---:|---:|---:|
| All three-vertex graphs, four-pair stencil above | 4,096 | 98,304 | 9,016 | 0 | 2 |
| Two disjoint two-cycles with optional loops and bridges | 2,048 | 4,096 | 8,312 | 3,128 | 20/9 |

The second family has mandatory edges $0\leftrightarrow1$ and
$2\leftrightarrow3$, any subset of the four self-loops and four edges
from the first cycle to the second, and demands $(0,2),(1,3)$. The
checker separately tests every winner in the hidden-exit families at
$k=2,4,8,16$ and $L=k^2$. Additional tests cover missing predicates,
duplicates, empty batches, off-graph identities, returns, partial lists
and simultaneous advancement of a shared role.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_sink
python3 -B -m bench.vldb.crj.postings.sink_checks | cmp - "$r/sink/checks.json"
```

## Isolating joint versus one-sided citations

A [second worker build](../bench/results/crj-posting-oracle/spoke-ablations/runs.jsonl)
at `b7d9cd4931c572cfeeb9d786565ff817b10eb525` reran all three
controls and added four restricted schedules. The axis rule keeps both
one-sided tests. The cross rule keeps only $U\times V$. Every arm
retains ordinary proofs, the same input order, and all earlier answers,
including those resolved without a citation. All 70 attempts completed
without fallback. The typed references and independent predictions
agree, including the original controls' graph and verdict counters.

| Schedule | Events | Edges | Rounds | Exact directional optimum |
|---|---:|---:|---:|---:|
| meeting | 666,578 | 413,589 | 333,289 | 409,593 |
| seed-axis1 | 588,362 | 357,978 | 294,181 | 362,138 |
| seed-cross1 | 665,634 | 413,043 | 332,817 | 409,230 |
| spokes1 | 587,922 | 357,717 | 293,961 | 361,926 |
| seed-axis4 | 572,218 | 345,034 | 286,109 | 352,811 |
| seed-cross4 | 665,586 | 413,015 | 332,793 | 408,967 |
| spokes4 | 571,764 | 344,761 | 285,882 | 352,586 |

Relative to the one-sided rule, joint tests saved 440 events at width
one, all on `c2rpqs/143`. They saved 454 at width four, with 450 from
that query and four from `c2rpqs/126`. The exact optima decreased by
212 and 225. In isolation joint tests saved 944 and 992 events relative
to meeting. Thus the bridge family's asymptotic separation coexists with
a small marginal benefit here. These counts alone cannot justify paying
the extra lookups in production.

The [independent cuts](../bench/results/crj-posting-oracle/spoke-ablations/predictions.jsonl)
omit the excluded witnesses. The same threshold proof applies. The
online schedules share no progress with each other. The offline
inspector processes cross1, cross4, axis1 and axis4 in that order. It
may reread an already inspected prefix past the current arm's own
online work. Each such prefix extension counts as `warm_events` against
that arm's inspection budget before its first cut. These extensions and
subsequent new inspections are independent of execution costs.

```sh
s=bench.vldb.crj.postings.spoke_dispatch
python3 -B -m "$s" --ablate report
python3 -B -m "$s" --ablate forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" "$PRIVATE/flow" > "$PRIVATE/ablate.jsonl"
cmp "$PRIVATE/ablate.jsonl" "$r/spoke-ablations/predictions.jsonl"
python3 -B -m "$s" --ablate capture "$SOURCE" "$STORE" "$WORKER" "$PRIVATE/ablate-worker"
python3 -B -m "$s" --ablate project "$PRIVATE/ablate.jsonl" "$WORKER" \
    "$PRIVATE/ablate-worker/probe" --revision b7d9cd4931c572cfeeb9d786565ff817b10eb525 \
    > "$PRIVATE/ablate-runs.jsonl"
```

## Independent sink replay

The [five-arm ledger](../bench/results/crj-posting-oracle/sink/runs.jsonl)
covers the ten frozen batches on worker
`87cae88ea6e894e8087413adf04b22248e0c39c9`. The
[model](../bench/vldb/crj/postings/sink_dispatch.py) starts from
first-distinct input order and ordinary trace commitments. It detects
meetings independently by computing intersections from scratch. The Rust
worker tracks incremental arrival marks on revisits. All 50 attempts
completed, with no fallback, identical typed answers, and matching
[logical counters](../bench/results/crj-posting-oracle/sink/predictions.jsonl).
The three controls reproduced their earlier work counts.

| Width | Fixed-order events | Sink events | Sink edges | Component rounds | Frame visits | Contact probes | Live contacts |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 587,922 | 561,578 | 339,118 | 280,677 | 721,146 | 883,742 | 32,335 |
| 4 | 571,764 | 541,232 | 323,232 | 270,504 | 723,387 | 3,531,283 | 60,835 |

Both widths reduced deliveries on nine batches and tied on
`c2rpqs/234`. At width four the reduction was 5.34% from the fixed
order and 18.80% from ordinary meeting. Query `c2rpqs/143` accounted
for 26,686 of the 30,532 deliveries saved over fixed order. Width
four itself incurred 22 and 46 more deliveries than width one on
`c2rpqs/129` and `c2rpqs/133` respectively.

There were 112 non-singleton rounds at each width, all on
`c2rpqs/143`. The maxima were three members, four distinct roles,
and DFS depths 11 and 14 at widths one and four respectively. Across
each ten-batch sum, $E/R$ is below 2.001, a certificate against the
sum of the best per-batch arbitrary-order prefix costs. This is a
worst-case bound. The realized ratio can be smaller.

| Width | Misses including live | Final false | Final true | Negative covers | Joint negatives | Joint positives |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 798,865 | 84,649 | 228 | 8,165 | 48 | 2 |
| 4 | 3,347,860 | 183,080 | 343 | 11,056 | 60 | 7 |

A live contact is a successful lookup of an unfinished demand. It
still counts as a miss for prior facts. Contact probes now include
all non-diagonal candidates on each visit, even when the contact's
role has never opened. This is substantially more table traffic
than fixed order. Any latency claim requires separate measurement.

```sh
s=bench.vldb.crj.postings.sink_dispatch
python3 -B -m "$s" report
python3 -B -m "$s" forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" > "$PRIVATE/sink.jsonl"
cmp "$PRIVATE/sink.jsonl" "$r/sink/predictions.jsonl"
python3 -B -m "$s" capture "$SOURCE" "$STORE" "$WORKER" "$PRIVATE/sink-worker"
python3 -B -m "$s" project "$PRIVATE/sink.jsonl" "$WORKER" \
    "$PRIVATE/sink-worker/probe" --revision 87cae88ea6e894e8087413adf04b22248e0c39c9 \
    > "$PRIVATE/sink-runs.jsonl"
```

### Continuing through a singleton

A width-one or width-four `solo` traversal can stay on a visited pair
with no live links. Advance its two principals and check ordinary proofs
and new seed contacts until a proof or a live dependency appears.
Commit the proof immediately. With a new live link, discard the DFS and
restart from the earliest unfinished ordinal. With live links already
present at the initial check, follow the ordinary sink algorithm.

**Guarantee.** While the pair lacks a proof and has no live link it
constitutes a singleton sink, even if another stack frame now has a
proof. The charging argument applies to each individual round. Neither
the fact table nor the eligibility of existing seed contacts changes
during such a continuation. Testing each new contact once and retaining
the three negative-cover flags suffices. Thus the $w^2+2w$ bound on
probes per frame includes the entire continuation. The policy may
change the order because an ancestor's proof can be delayed.

The [independent forecasts](../bench/results/crj-posting-oracle/solo/predictions.jsonl)
match all [70 worker attempts](../bench/results/crj-posting-oracle/solo/runs.jsonl)
at `8f6589ac10023674618aa41445c0376ec1982805`, including the five fresh
controls, typed answers and absence of fallback.

| Policy | Events | Edges | Rounds | Frames | Probes | Live | Negative covers | Relays |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| solo1 | 561,918 | 339,317 | 280,847 | 424,425 | 67,235 | 9,909 | 8,106 | 224 |
| solo4 | 541,288 | 323,292 | 270,532 | 431,427 | 271,941 | 25,692 | 11,044 | 341 |

Both reduced total table lookups by over 92%, at the cost of 340 and
56 additional graph deliveries. At width four the differences were
$-2,+6,-56,+108$ deliveries on `129`, `133`, `123` and `143`, respectively,
with six ties. Both widths still had 112 non-singleton rounds with
at most four roles. The same [literal all-order tests](../bench/results/crj-posting-oracle/solo/checks.json)
pass on both graph families.

A five-vertex counterexample uses edges $0\to4$, $1\to1,2$ and
$2\to1,4$ with positive-length demands $(2,4),(1,3),(1,4)$.
At either width, ordinary sink needs six events and four probes.
Continuation needs eight events and eight or nine probes. Conversely
with edges $0\to5$, $1\to3,4$, $2\to1,5$ and demands
$(2,5),(1,4),(1,5)$, continuation reduces twelve deliveries to ten.
The best directional prices are five and six respectively.

```sh
python3 -B -m bench.vldb.crj.postings.sink_checks --solo | cmp - "$r/solo/checks.json"
s=bench.vldb.crj.postings.sink_dispatch
python3 -B -m "$s" --solo report
python3 -B -m "$s" --solo forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" > "$PRIVATE/solo.jsonl"
cmp "$PRIVATE/solo.jsonl" "$r/solo/predictions.jsonl"
python3 -B -m "$s" --solo capture "$SOURCE" "$STORE" "$WORKER" "$PRIVATE/solo-worker"
python3 -B -m "$s" --solo project "$PRIVATE/solo.jsonl" "$WORKER" \
    "$PRIVATE/solo-worker/probe" --revision 8f6589ac10023674618aa41445c0376ec1982805 \
    > "$PRIVATE/solo-runs.jsonl"
```

## When an optimal order can be computed with advice

Consider the subproblem with one common target $t$ and a set of distinct
sources. Reversing the graph and the requests gives the common-source
version. A different target in a right or a joint contact can never be
a demand. Only the left axis can supply a citation here. First remove
free rows, which can always be finalized immediately. A left contact at
$t$ itself would already yield direct success.

Fix a reverse prefix length $y$. Let $d_s(y)$ be the least forward
length that, with that reverse prefix, gives an ordinary physical proof
for $(s,t)$. It is the first feasible point on $s$'s ordinary
staircase. The following decomposition assumes access to the completed
profiles and truth values.

* For a **positive** source, create a virtual root with an arc to $s$
  of cost $d_s(y)$. For each retained non-self neighbor $v$ with a
  positive demanded answer, add $v\to s$ of cost its discovery rank
  at $s$. An order must pay for one such incoming edge per vertex and
  cannot use a directed cycle. Conversely a rooted spanning branching
  gives a feasible parent-before-child order. The positive optimum is
  the minimum branching cost, a classical polynomial-time problem
  [solved by Edmonds](https://nvlpubs.nist.gov/nistpubs/jres/71B/jresv71Bn4p233_A1b.pdf).
* For a **negative** source, if the shared reverse stream has exhausted,
  every such row is free at this $y$. Otherwise its ordinary price is
  the full forward length $L_s$. A shortcut is eligible only on a
  complete nonempty window with all its non-self neighbors demanded
  and negative. Draw arcs from the source to **all** these prerequisites.
  Set $b_s=e_s$ for these sources (the seed end rank), $b_s=L_s$ for
  the rest. The negative optimum equals $\sum_s b_s$ plus the minimum
  cost of a directed feedback vertex set with weights $L_s-b_s$.

For the second equality, vertices with an unmet prerequisite at their
turn must pay full price. They intersect every directed cycle since the
first vertex in that cycle is such a vertex. Conversely process a feedback
set first at full price, then remove sinks of the remaining acyclic graph
one by one at their base prices. All required predecessors are available.
The two signs have no cross-dependency. A negative source cannot reach a
positive source in one step, and positive citations use only true facts.
Minimize $y$ plus the two costs over zero and the reverse thresholds.
If every row is negative, paired execution for any fixed order costs
exactly twice its directional optimum. Each round buys one shared
reverse step. Until that cursor is exhausted, the current distinct
source needs its full or shortcut price, independently of the
other forward streams. Exhaustion stops all remaining work.

### Width one

Here every vertex has at most one potential prerequisite. Let $p_s$
be its price, infinity when absent. The directed cycles of this partial
function are vertex-disjoint. Write $b_s(y)=\min(d_s(y),p_s)$. The
exact all-order directional cost is

$$
\min_y \left[y+\sum_s b_s(y)
    + \sum_C\min_{s\in C}\big(d_s(y)-b_s(y)\big)\right].
$$

Every cycle $C$ must retain one ordinary anchor. Paying its smallest
penalty suffices, since the other cheaper choices now form an acyclic
graph. Ties can use the ordinary proof. The
[algorithm](../bench/vldb/crj/postings/spoke_order.py) sweeps $y$ in
increasing order. Each change decreases one $d_s$. Its anchor penalty
is nonincreasing, so a cycle minimum can be updated in constant time.
For $M$ staircase changes and $n$ sources the sweep, including sorting
and order reconstruction, costs $O(n+M\log(2+M))$ after the profiles
are available.

The [checker](../bench/vldb/crj/postings/order_checks.py) validates
each advised prefix allocation, its reconstructed order, a separate
fixed-order cut and a real paired schedule. Across the three-vertex
graphs, all targets, orientations and closures, the 6,144 optima agree
with all 36,864 order evaluations. There are 896 instances with at
least one prerequisite cycle.

The following [measurements](../bench/results/crj-posting-oracle/sink/order-checks.json)
use the hidden-exit family with $L=k^2$ and the last source as winner.
The paired column assumes the order was supplied. Computing that advice
from full forward profiles and the one shared reverse profile consumes
the deliveries in the final column, even if their results are cached.

| $k$ | Best directional price | Paired with advice | Blind sink policy | Full profile deliveries |
|---:|---:|---:|---:|---:|
| 2 | 5 | 10 | 13 | 54 |
| 4 | 19 | 38 | 83 | 642 |
| 8 | 71 | 142 | 583 | 9,186 |
| 16 | 271 | 542 | 4,367 | 139,074 |

### Hardness from width two

Both deciding an all-order directional budget and deciding a best
paired-execution budget are NP-complete at every fixed width at least
two. This holds for positive-length queries on one target with only
negative demands. For membership, guess an order and prefixes, or
simulate the paired execution in a guessed order. Each physical
stream is polynomial in the explicit graph size.

Reduce from [Karp's Node Cover, item 5](https://www.cs.umd.edu/~gasarch/BLOGPAPERS/Karp.pdf#page=14).
Use simple connected undirected instances with at least two vertices.
Connectivity can be enforced by a fresh universal center with $k+2$
additional leaves and budget $k+1$, for a nontrivial original budget
$k$. The center is forced.

Replace each undirected vertex with a root and a directed binary
fan-out chain to its neighbors' roots. For degree above two, send one
arc to a neighbor and the other to the next private chain vertex,
until the last vertex has two neighbor arcs. For degree one pad the
root with a private dead-end child. The resulting $n$ core vertices
form a strongly connected graph. Each has two outgoing edges, including
any edge to one of the $p$ dead ends. Every full core traversal costs
$F=3n+p$, since it sees $2n$ edges and $n+p$ list ends.

The minimum directed feedback set size equals the original vertex
cover size $\tau$. Each undirected edge gives a directed cycle contained
in its two endpoint gadgets. Projecting any feedback set to the owners
of its vertices therefore covers every original edge. Conversely remove
the roots of a vertex cover. Internal chain vertices can lie on a cycle
only with their own root, because they have a unique incoming chain
edge. A remaining cycle would use an edge between uncovered roots.

Demand every core vertex and dead end against a fresh target with
$nF+p+1$ otherwise isolated incoming parents. No reverse prefix within
the full forward budget helps. A dead end needs one delivery. Every core
vertex needs three if both its children are earlier in the order and
$F$ otherwise. Thus

$$
 D^*_w=p+3n+(F-3)\tau.
$$

Test this expression with $k$ in place of $\tau$, or twice that value
for the paired decision problem. This proves hardness even without
joint contacts. The finite checker instantiates edges, a path, a
triangle, a degree-three star and a four-cycle at widths two and four.
It tests every core order after the dead ends, which can always move
first without increasing cost.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_order
python3 -B -m bench.vldb.crj.postings.order_checks | cmp - "$r/sink/order-checks.json"
```

## An exact arbitrary-order oracle

The [search](../bench/vldb/crj/postings/ground.py) combines a cut
relaxation, a test for chronological feasibility at the resulting
allocation, and branching only when that test fails. The objective is
$D^*_w$. It prices directional prefix deliveries. Choosing a single
order minimizing the realized paired work is a different objective.

### Relax, then require a first proof

1. Grant all distinct demanded facts at their correct truth values,
   independently of their position. Still require actual principal
   prefixes for the chosen citation, including each required seed end.
   The same two-role staircases and minimum cut apply. Every ordered
   solution satisfies this relaxation. Conditional subproblems may
   forbid selected contacts when constructing a particular row's
   staircase.
2. At the allocation returned by the cut, mark the rows with ordinary
   physical or free proofs. For each other row, collect all its
   affordable alternatives. Each alternative needs either one positive
   fact or the full set of negative facts for a cover. Repeatedly
   mark a row when all members of **one** alternative have been marked.
   Counters and reverse incidence lists suffice, as in
   [Dowling and Gallier's Horn propagation](https://doi.org/10.1016/0743-1066%2884%2990014-1).
3. If everything is marked, marking order realizes all proofs at the
   cut price. If propagation stalls, each unmarked row's every
   affordable proof needs another unmarked row. Draw arcs to those
   prerequisites and find any sink component $C$. For each $v\in C$
   create a child that forbids $v$ to cite **any** member of $C$.
   Leave other choices intact, including earlier exclusions.

**Why this works.** Every chronological proof must eventually be
marked, by induction in its chosen order. Conversely the marking order
is itself such an order. This characterizes feasibility at fixed
prefixes even if a single pair has multiple alternative proofs.
If propagation stalls, every ordered plan at any prefix lengths has
a first member of $C$. In the child for that member its proof is still
allowed. The children thus cover all feasible plans of the parent.
Every child removes at least one currently usable contact and rules
out the parent's particular allocation for its selected row. The
search terminates on full finite profiles. This argument also covers
the case where a different minimum cut at the same price would work.
A failed propagation alone cannot raise the lower bound.

The search explores the smallest inherited lower bound first. A
feasible ordinary replay supplies the first upper bound. Prune any
branch at or above the current feasible price. On budget exhaustion
the minimum active lower bound, capped at the incumbent, is still
valid. This can be exponential. There are at most $w^2+2w$ possible
citation contacts per pair. No source-by-target table of candidate
demands is constructed.

**A necessary branch.** On the positive hidden-exit family a circular
chain of first-neighbor facts costs just $k$ in the relaxation, against
$L+k-1$ in every valid optimum. There is an all-negative example too.
Use disjoint cycles $0\to1\to2\to0$ and $3\to5\to4\to3$ and demand
$(0,3),(1,4),(2,5)$. Each joint proof needs two steps on each side,
then cites the next demand. The relaxed cost is 12. An actual first
proof requires six steps of exhaustion on one side, after which two
joint proofs suffice. The exact optimum is 14. The
[tests](../bench/vldb/crj/postings/test_ground.py) exercise both cases
and the vertex-cover construction.

### Which orders work

At fixed lengths, the subsets that can be grounded form an
[antimatroid](https://arxiv.org/abs/1508.05465) on the reachable facts.
The empty set is allowed, deleting the last proved member preserves
feasibility, and concatenating two valid sequences while skipping
duplicates proves their union. Thus finalizing **any** available row
cannot block a continuation. This conclusion also applies to remaining
work after sunk deliveries. Any extension of the already paid prefixes
retains the currently enabled proofs.

At an optimum allocation, choose one affordable proof per row. If its
prerequisite-to-consumer arcs are acyclic, **every** topological order of
those arcs attains $D^*_w$. Conversely every optimal ordered allocation
has such a support DAG, obtained by recording its actual justifications.
As a sufficient case, if the union of all potentially useful arcs is
acyclic, every topological order of that union attains the unrestricted
cut optimum. The union need not be known to a blind operator.

Even acyclic dependencies do not guarantee that the blind policy's
particular order has an optimal directional cut. Use edges $0\to3$,
$1\to3$, $2\to2,3,4$ and $3\to4$. Request $(2,4),(2,3),(3,4)$.
The only potentially useful contacts serve the first demand. Its
reverse cursor immediately sees 2 while the forward cursor sees just
the self-loop. At widths one and four the blind policy sees no live
contacts and finishes in that order with six events. The fixed-order
directional optimum is four. Moving $(3,4)$ first allows one forward
event at 3 and two at 2 to prove everything for three. A free choice
made after delivery need not have been free to a planner starting
from scratch.

### Partial profiles and private receipts

The [driver](../bench/vldb/crj/postings/ground_dispatch.py) starts
each width independently with the lengths delivered by the ordinary
meeting control. For a missing physical proof on an unfinished axis,
the next uninspected token is an optimistic threshold. Every unseen
contact or meeting likewise needs at least one such extension. If
the minimizing cut crosses an uninspected boundary, inspect a
geometric chunk at every such role. From length $l$, try to reach
$\max(1,2l)$, stopping at exhaustion, the incumbent price or the
remaining inspection budget. Recompute the relaxation. When the
chosen allocation is entirely visible, test its actual premises.
Filtering out an alternative already dominated by an ordinary
threshold cannot lose a witness at a visible allocation.

The [public receipts](../bench/results/crj-posting-oracle/sink/ground.jsonl)
use a four-node search budget, including the root, with the
[large prefix budgets](crj-prefix-inspection.md) per batch and width.
All 20 optima closed at the root after refinement. No ordering
assumption about the real graph was needed. A supported optimum
can exist even though the blind policy encounters cyclic dependencies.

| Width | Fixed-order optimum | Best over orders | Blind deliveries | Blind / best | Cut passes | Extra inspections |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 361,926 | 346,080 | 561,578 | 1.6227 | 68 | 219,912 |
| 4 | 352,586 | 331,394 | 541,232 | 1.6332 | 71 | 126,459 |

The fractions divide pooled events by summed per-query optima.
All individual ratios are at most two on this cohort. Ordering reduces
the optimum by 4.38% and 6.01%. On `c2rpqs/143` alone, the arbitrary-order
optima are 337,664 and 323,127. Its 413,014 distinct demands took 13
and 14 cut passes respectively.

Each extra inspection is one **new event position** beyond the
meeting control's retained prefix for that specific role root within
the batch. Edge deliveries and list-end markers both count, including
repeated neighbors. Repeated scans of the same inspected positions add
nothing. The same physical cell inspected by two roots counts twice.
Across all ten batches the starting lengths cost 666,578 at either
width. The two separate inspectors thus see 886,490 and 793,037 event
positions respectively, including their starting inputs. This
accounting excludes flow computation, rule propagation and reading
cached data again. It is separate from graph seeks, elapsed time and
the optimum's own prefix lengths.

The [finite checks](../bench/results/crj-posting-oracle/sink/ground-checks.json)
compare the search with literal all-order enumeration on both graph
families used for the blind bound. All 6,144 optima agree. Among the
three-vertex instances 784 needed branching in this solver. The
public report replays the numerical search history, validates trace
commitments and intersects the results with independently obtained
bounds. Privately regenerating the receipts checks each proposed
native flow, the actual graph witnesses and their grounding.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_ground bench.vldb.crj.postings.test_ground_dispatch
python3 -B -m bench.vldb.crj.postings.ground_checks | cmp - "$r/sink/ground-checks.json"
s=bench.vldb.crj.postings.ground_dispatch
python3 -B -m "$s" report
python3 -B -m "$s" forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" "$PRIVATE/flow" > "$PRIVATE/ground.jsonl"
cmp "$PRIVATE/ground.jsonl" "$r/sink/ground.jsonl"
```

### Executing the optimal witnesses

A [second replay](../bench/vldb/crj/postings/ground_replay.py) independently
executes all 20 optimal allocations from fresh cursors. It first reproduces
the private cut search and checks the published bound histories. In each
winning plan ordinary and free rows come first in control verdict order.
Other rows follow in queue order as their premises become available.

For each new role, the verifier delivers exactly its specified prefix
at first use. It proves the current row using ordinary cursor state or
the [online seed-window checker](../bench/vldb/crj/postings/spokes.py).
A fact is inserted only **after** the verifier proves it. The answer
map must then equal that of the ordinary trace. A further run discards
the prefix lengths, keeps only the advised order and executes mandatory
paired progress with fresh cursors.

| Width | Verified optimal events | Edges | Relays | Negative covers | Paired events on that order | Blind events |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 346,080 | 184,255 | 660 | 3,889 | 566,334 | 561,578 |
| 4 | 331,394 | 175,813 | 943 | 4,643 | 542,252 | 541,232 |

The blind policy saved 4,756 and 1,020 paired events relative to these
particular permutations. An order attaining the best directional price
need not minimize mandatory paired work. Neither column for replaying
advice includes the cost of obtaining it. All three schedules here are
checked by the reference model. The earlier worker ledger also measures
the blind schedule.

The [receipts](../bench/results/crj-posting-oracle/sink/witnesses.jsonl)
commit to the plan with SHA-256 over triples of little-endian unsigned
64-bit integers, one triple per pair in proof order. Its fields are the
zero-based first-distinct input ordinal and the two assigned prefix
lengths. No term IDs or physical paths are included. The public report
checks arithmetic and coverage. Checking the commitment against actual
deliveries requires private regeneration.

```sh
s=bench.vldb.crj.postings.ground_replay
python3 -B -m "$s" report
python3 -B -m "$s" forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" "$PRIVATE/flow" > "$PRIVATE/witnesses.jsonl"
cmp "$PRIVATE/witnesses.jsonl" "$r/sink/witnesses.jsonl"
```

## Mixed prices with arbitrary order

Use the same chronological proofs as in the blind sink policy. With
all permutations allowed let $J^*=\min(\alpha U+\beta E)$, where
$U$ counts distinct oriented posting cells and $E$ counts deliveries.
Prices are nonnegative integers with positive sum. In particular a
delivery of a cached cell still has price $\beta$. The online policy
uses the full DFS restart after each step of a component.

### Grouped funding

The [ledger](../bench/vldb/crj/postings/sink_price.py) keeps two types
of residual balance. Each distinct posting starts with debt $\alpha$
and each individual next event with debt $\beta$. Multiple members
using the same role root have **one** event. Different role roots may
have different private events but exactly the same next posting.

For the current sink, let $d_i$ count distinct oriented roots. Write
$g(j)$ for the posting required by role $j$, $p_g$ for a posting's
residual and $q_j$ for the residual on the role's private next token.
Group those roles by $g(j)$, with $m_g$ distinct members of each group.

1. Set $\delta_i=\min_j(p_{g(j)}+q_j)$.
2. For each distinct posting, reduce $p_g$ by $h_g=\min(\delta_i,p_g)$
   **once**. For each role in that group reduce $q_j$ by $\delta_i-h_g$.
3. Deliver every event whose two residuals vanish. Preserve all other
   balances. A zero bid can advance several already paid events.
   Recompute the current dependency graph before bidding again.

This procedure never overpays and advances at least one cursor. It
can fund a posting without yet reading it. Only actual deliveries
contribute to $U$ and $E$.

**Theorem.** Let $Y=\sum_i\delta_i$, $d=\max_i d_i$ and $T$ be all
credit committed, including unused credit. Then

$$
Y\le J^*\le\alpha U+\beta E\le T
=\sum_i\left[d_i\delta_i-\sum_g(m_g-1)h_g\right]\le dY .
$$

Any all-order feasible plan includes at least one of the offered
next events by the first-member argument. The posting and the private
token for that event together received exactly $\delta_i$ this round.
Even if the same posting appears across many roles or many rounds,
its lifetime receipts cannot exceed its price. Summing just the
increases on tokens of a feasible plan therefore bounds $Y$ by that
plan's cost. The formula for $T$ follows by adding each posting
contribution once and every private contribution separately. All used
tokens have been fully paid. For unit delivery and zero posting price
this recovers the original unweighted sink schedule. If only the posting
has a price, a cached next event advances without charging the row.

**Unused credit.** For each offered but undelivered next event charge
$\beta-q_j$ to its role. For each offered but unread posting charge
$\alpha-p_g$ once. The sum is exactly $T-(\alpha U+\beta E)$.
If $Q$ roles have an unfinished offer at the end, this difference is
at most $Q(\alpha+\beta-\gcd(\alpha,\beta))$. For $\beta>0$ a pending
role retains a strictly positive private balance, since it can receive
private credit only after its posting is fully paid. All residuals are
multiples of the gcd. Assign each unread posting's credit to one such
pending role and sum. For $\beta=1$ the private unused credit is
identically zero. At either uniform single-price endpoint, positive
bids have the full nonzero price and the unused credit vanishes.

**Tightness.** The hidden-exit example needs at least $L+k-1$ distinct
postings as well as that many deliveries. Before reverse rank $kL+1$
each source needs its own first posting and some forward stream needs
one full block of $L$ distinct postings. The advised optimum attains
both minima. Until the hidden exit is revealed the policy only sees
new cells, so every offered event advances in every charged round.
Its ratio therefore approaches $d=k+1$ at all these prices.

### Cross-price certificates

For a family of runs with the same proof rules and width, any feasible
integer counts $(u,e)$ obey every inequality
$\alpha_i u+\beta_i e\ge Y_i$ and $u\le e\le ru$, where $r$ bounds
roots per role. Minimize a new scalar price over this intersection for
a joint lower bound. With unit or zero delivery bids, the smallest
eligible integer $u$ is $\max_i\lceil Y_i/(\alpha_i+r\beta_i)\rceil$.
For each such $u$, the smallest $e$ is the maximum of $u$ and the
lines $Y_i-\alpha_i u$ for unit delivery bids. This lower envelope of
feasible costs is convex as a function of integer $u$, permitting binary
search on first differences. Beyond
$\max_i\lceil Y_i/(\alpha_i+\beta_i)\rceil$ no further decrease is
possible. A tiny non-unit delivery control enumerates the integer
range to avoid assuming convexity after rounding. The exact $D^*_w$
can strengthen the system with $e\ge D^*_w$. Each observed schedule
and the bound $(\alpha+\beta)D^*_w$ give feasible price ceilings.

The [finite checker](../bench/vldb/crj/postings/sink_price_checks.py)
prices **both** request permutations by the union cut for each fixed
order. For the three-vertex graphs it requests $(0,2),(1,2)$. The
four-vertex family retains the coupled cycle demands. At prices
$(0,1),(1,0),(1,1),(4,1),(16,1),(2,3)$ the
[checks](../bench/results/crj-posting-oracle/sink/price-checks.json)
cover 36,864 schedules and 73,728 priced orders. In 544 schedules
the joint lower bound was strictly above both the arm's own dual and
the price-weighted sum of the separate endpoint duals.

**A posting collision.** Use edges $1\leftrightarrow2$, $1\to3$,
$2\to3$ and $v\to39$ for $5\le v\le38$. Request $(1,39),(2,39)$
at width one. The principal queues can simultaneously reach the start
of the posting for 3. At $(4,1)$ the policy reads 12 cells, delivers
19 events and pays 67. It commits 70, with three units of unused
posting credit. The grouping discount is four. The exact optimum
exhausts both forward searches, delivering 14 events over seven cells
for 42. Reversing the graph and requests gives the same counts.

### Independent real-batch forecasts

The [private replay model](../bench/vldb/crj/postings/sink_price_dispatch.py)
reconstructs the original meeting demands, and every simulation must
match the ordinary answer map. These [untimed forecasts](../bench/results/crj-posting-oracle/sink/prices.jsonl)
charge the full restart policy. The intervals below intersect all
five dual certificates and the exact all-order directional bound,
and take the least price ceiling **per query** before summing.

| Width | $(\alpha,\beta)$ | Postings | Deliveries | Paid | $Y$ | Strengthened lower | Upper |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | (0,1) | 181,016 | 561,578 | 561,578 | 280,677 | 346,080 | 346,080 |
| 1 | (1,0) | 70,714 | 538,364 | 70,714 | 35,355 | 35,355 | 70,535 |
| 1 | (1,1) | 137,514 | 521,141 | 658,655 | 330,431 | 382,913 | 595,344 |
| 1 | (4,1) | 105,370 | 503,140 | 924,620 | 464,234 | 493,412 | 820,099 |
| 1 | (16,1) | 83,881 | 512,225 | 1,854,321 | 934,424 | 935,386 | 1,666,745 |
| 4 | (0,1) | 170,001 | 541,232 | 541,232 | 270,504 | 331,394 | 331,394 |
| 4 | (1,0) | 70,598 | 527,558 | 70,598 | 35,297 | 35,297 | 70,419 |
| 4 | (1,1) | 133,818 | 506,908 | 640,726 | 321,391 | 368,697 | 583,214 |
| 4 | (4,1) | 104,898 | 490,869 | 910,461 | 457,024 | 480,606 | 809,030 |
| 4 | (16,1) | 83,778 | 500,041 | 1,840,489 | 927,505 | 928,232 | 1,654,076 |

At width four and $(4,1)$ there are 75 rounds with overlapping next
postings, reducing the total credit by 48. The committed 914,288
includes 3,827 units of unused posting credit. Charging only postings
at that width results in 452,275 zero-bid rounds out of 487,572.
A reduction in distinct postings need not reduce iteration cost.

```sh
python3 -B -m bench.vldb.crj.postings.sink_price_checks | cmp - "$r/sink/price-checks.json"
s=bench.vldb.crj.postings.sink_price_dispatch
python3 -B -m "$s" report
python3 -B -m "$s" forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" > "$PRIVATE/prices.jsonl"
cmp "$PRIVATE/prices.jsonl" "$r/sink/prices.jsonl"
```

### Worker check for mixed component prices

The [redacted worker ledger](../bench/results/crj-posting-oracle/sink/bids.jsonl)
records 130 runs of `495c42b3d8a2cc7815b634fc997534a4c758be7a`.
For each of ten requests the [checker](../bench/vldb/crj/postings/sink_bid_dispatch.py)
compares all 16 reported price and search counters in each of the ten
priced arms against the preceding predictions. It also checks the three
same-binary controls, probe counts, demand shapes and independent typed
answers. All match. The worker reports unused posting credit and uses
private prices zero or one, so it needs no partially paid private event
counter. Allocation peaks are observations. This compares logical work
and seeks without estimating wall time.

```sh
s=bench.vldb.crj.postings.sink_bid_dispatch
python3 -B -m "$s" report
# Optional private rerun with the worker built at the revision above.
python3 -B -m "$s" capture "$SOURCE" "$STORE" "$WORKER" "$PRIVATE/bid-worker"
python3 -B -m "$s" project "$WORKER" "$PRIVATE/bid-worker/probe" \
    --revision 495c42b3d8a2cc7815b634fc997534a4c758be7a > "$PRIVATE/bid-worker.jsonl"
python3 -B -m "$s" report --ledger "$PRIVATE/bid-worker.jsonl"
```

## Sign equivalence and simultaneous exclusion

Fix the distinct demanded pairs, one orientation, one predicate, two
variable endpoints and either plus or star. An offline plan chooses one
deterministic prefix per role root. It can buy the prefixes in either
direction and discharge the demands in any proof order. Charge a posting
cell once per orientation and a delivery once per role root using it.
No unobserved adjacency signs, external answers or free traversals are
available. A known absent predicate and the active-domain test for a star
diagonal retain their original zero-work rules.

### Which negative facts can be shared?

Let $p=(s,t)$ and let $A_s,B_t$ be the first $w$ distinct non-self
neighbors in the forward and reverse seed postings seen so far. A side
is complete only after its seed list end, with a nonempty untruncated
window. Draw $p\to q$ when a distinct, non-diagonal demand $q$ belongs to

$$
(A_s\times\{t\})\ \cup\ (\{s\}\times B_t)\ \cup\ (A_s\times B_t).
$$

Every such arc says that **true** $q$ implies true $p$. The witnessed
edge or edges concatenate with the path for $q$. Thus **false** $p$
implies false $q$. The arcs persist even if a cursor later overflows its
window. Every strongly connected component (SCC) has one sign. Ordinary
chronological proofs already transmit a grounded positive along reverse
arcs. Contracting an SCC also transmits a grounded negative. An arbitrary
cycle on its own supplies neither sign.

Consider a second rule. Each member of a proposed negative group must
have **its own** complete cut. It chooses either complete axis, or their
cross product when both sides are complete. Every corresponding demand
must be previously false or in this group. Missing pairs and skipped
diagonals invalidate the cut. Test the physical direct, meeting and free
certificates first. The whole rule applies to any nonempty group passing
these checks, including the special case of every member of a sink SCC.

**Shortest witness proof.** If some grouped pair is true, choose one with
a shortest witnessing walk among all true group members. A star identity
is already settled. A shortest nonempty walk of length greater than one
cannot start or end with a self-loop, even on a plus diagonal. A one-edge
answer was seen at the complete posting. A two-edge answer at a joint cut
was seen at the common vertex. In all other cases delete the initial edge,
the final edge, or both as specified by the cut. A strictly shorter
nonempty true demand remains. It cannot be previously false or belong
to this group. This proves simultaneous exclusion.

For example, take edges $0\leftrightarrow1$ and $1\to2$. Request
$(0,2),(1,2)$. Reveal the full posting of 0 and just the first
neighbor of 1. The two rows are equivalent. Using that equivalence to
supply the **missing** cut of 1 would prove two true demands false.
Adding a second neighbor outside the retained window is unsafe for the
same reason. No provisional sign may propagate to help justify its own
group.

The [finite oracle](../bench/vldb/crj/postings/signs.py) uses six proof
systems. Every system includes the ordinary direct, meeting, exhaustion
and earlier-demand rules.

| System | Extra negative transfer | Simultaneous exclusion |
|---|---|---|
| `chronology` | None | No |
| `component` | Within witnessed SCCs | No |
| `one_way` | Along every witnessed arc | No |
| `simultaneous` | None | Yes |
| `coupled` | Within witnessed SCCs | Yes |
| `combined` | Along every witnessed arc | Yes |

At fixed prefixes, compute the ordinary positive closure and ground the
physical negatives. For simultaneous exclusion, start with all remaining
unresolved rows. Repeatedly drop each row with no complete cut supported
by previous negatives and surviving rows. No member of any valid group
can be deleted, by induction. The survivors can themselves be discharged
as one group. Alternate exclusion and allowed transfers to a fixed point.
All premises persist. This calculates exact feasibility for a given
prefix vector. In particular it does not force the online scheduler's
choice of which component to inspect first.

### A paid exhaustion invariant

For a final set of paid cells write $F_s$ when every posting cell of
every forward-reachable vertex from $s$, including $s$ itself and all
list ends, is paid. Define $R_t$ symmetrically. Each is exactly the set
of cells sufficient to exhaust that root in its own orientation. **Every
nonfree negative $(s,t)$ in all six systems has $F_s$ or $R_t$.**

A physical exhaustion gives one side immediately. For the other steps
use induction on completed proofs. If $p$ is false, its paid side passes
to any demand $q$ on an outgoing arc because reachability on that side
can only shrink. This includes transfer around an SCC. A free off-graph
star negative cannot occur in a required non-diagonal contact. If the
predicate is absent all demands use the common free rules.

For simultaneous exclusion, let $d_F(s)$ be the shortest distance to a
vertex with **any** unpaid outgoing cell. Use infinity if none exists.
Define $d_R(t)$ on reverse postings. If a newly discharged group violates
the claim, choose a violating member minimizing the finite sum
$d_F(s)+d_R(t)$. A complete forward posting has no missing seed cell,
so $d_F(s)>0$ and some retained non-self neighbor has distance one less.
The reverse case is symmetric. Choose the corresponding shorter premise
on the required axis or both such neighbors for the product. Both
distances stay finite and their sum decreases. This contradicts either
the induction hypothesis on an earlier negative or minimality in the
group. A chronological complete cut is the special case of a singleton
group. This argument uses *distance to an unpaid cell*, separate from
the shortest positive witness argument.

**Conversion to an ordinary plan.** Retain every paid prefix. For each
nonfree negative, finish an exhaustion on a paid side. Such completions
require no additional distinct cells. Positive transfers along reverse
arcs can be replayed from their true witnesses in increasing dependency
distance. These are ordinary chronological proofs. Even the ordinary
negative cuts can now be omitted. Thus the optimal pure posting cost
is identical in all six systems. This statement concerns all-order
directional plans. A particular online schedule can still change both
its reads and deliveries.

Let $r$ bound the number of roots per orientation. Each oriented cell
has at most one delivery per such root. For any stronger certificate
using $U$ cells and $E$ deliveries, $U\le E$ and the converted plan
uses at most $rU$ deliveries. With $J_{\rm strong}$ and
$J_{\rm chron}$ the respective optimal prices,

$$
(\alpha+\beta)J_{\rm chron}
\ \le\ (\alpha+r\beta)J_{\rm strong},
\qquad J_{\rm strong}\le J_{\rm chron}.
$$

The result includes either zero price and is independent of which
physical cursor purchased a shared cell. It does not grant unpriced,
externally resolved negatives. For example, on $0\to1$, handing out
$(1,2)$ as a free negative would let the two cells for 0 settle $(0,2)$
without paying for an exhaustion from 0 or to 2. Seek locality, block
decoding, scheduling work and elapsed time have no price in this theorem.

### Separating the optima

Use plus throughout. Each source has a demand to the same unreachable
target. Give that target more fresh, unrequested incoming leaves than the
total delivery cost of the indicated ordinary forward plan. A reverse
exhaustion is then too expensive at every tariff, and the reverse
contacts cannot supply a cut. Order the indicated first neighbors before
any private chain or shared tail.

* **Ring.** Link $k\ge2$ sources in a directed ring, then attach a fresh
  private chain of length $L\ge1$ to each. Every full forward prefix has
  $P=2k(L+1)$ cells, the same set for every source. No complete cut can
  account for a private child. Chronology and simultaneous exclusion
  alone require $kP$ deliveries. SCC transfer needs $P+k-1$ by exhausting
  one root and taking one first edge from every other. This is necessary
  because any unexhausted member needs an outgoing contact to share a
  component. One-way transfer needs $P+k-2$. One exhausted anchor reaches
  its successor and another $k-2$ first edges propagate to all remaining
  members. Any gap before the last vertex requires another full anchor,
  which costs more. All attain $U=P$. For fixed $k=r$ and growing $L$,
  the ratio against SCC transfer approaches the conversion bound at every
  tariff.
* **Path.** Remove the closing ring edge. For $k=2,L=1$ the forward
  prefixes cost seven and three. SCCs cannot help. A one-way transfer
  from the first exhaustion suffices even if the second prefix is empty.
* **Shared tail.** Use $k$ disjoint pairs $a_i\leftrightarrow b_i$.
  Each of these sources also points to $z$. Add a chain of length $L$
  from $z$. Demand the $2k$ paired sources and $z$. Use width at least
  two. Write $Z=2L+1$. The common pure posting optimum is $Z+6k$.
  Each paired source exhausts in $Z+6$ deliveries. In chronological
  order $z$ needs its own exhaustion, and the first member of each pair
  needs an exhaustion. Its partner then needs a complete seed list of
  three deliveries. Thus $E=Z+k(Z+9)$. SCC transfer replaces each
  partner's three deliveries by one, giving $Z+k(Z+7)$. Unrestricted
  one-way transfer needs $k(Z+6)$ since the first exhaustion can also
  settle $z$, but there is no arc between different pairs. With
  simultaneous exclusion, exhaust $z$ and complete the two seed lists
  in each pair. Their only obligations are each other and the already
  false $z$ demand. This attains the posting lower bound in deliveries
  too. Taking $L=k$ separates simultaneous exclusion from anchored
  transfer by a linear factor in $k$.

Each indicated plan minimizes both coordinates together on these families.
This need not hold in general. On disjoint cycles
$0\to1\to2\to0$ and $3\to5\to4\to3$ request $(0,3),(1,4),(2,5)$.
At width one, completing all six seed lists costs $(U,E)=(12,12)$.
Each pair has only a joint cut to the next pair. Simultaneous exclusion
succeeds with no anchored negative. Its optimum for deliveries alone is
12, for postings alone six and at price $(1,1)$ the optimum is 24.
The two separate minima cannot be combined.

The [checker](../bench/vldb/crj/postings/sign_checks.py) enumerates
every directional prefix vector for all directed graphs on three
vertices with demands $(0,2),(1,2)$ and on two with diagonal demands.
It includes self loops, both path lengths, both orientations and widths
one and four. Across these 4,224 instances and 1,771,520 vectors, each
system has the same delivery minimum. The [separate witnesses](../bench/results/crj-posting-oracle/signs/checks.json)
add 135,317 exhaustive vectors with strict differences. Every vector,
including an incomplete one, must pass the independent graph truth check
and the paid exhaustion invariant for each inferred negative. The
finite oracle caps prefix lengths and vector counts. Exceeding a cap
raises a limit error.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_signs
python3 -B -m bench.vldb.crj.postings.sign_checks | cmp - "$r/signs/checks.json"
```

## Scheduling the stronger inferences against chronology

The [component policy](../bench/vldb/crj/postings/cycles.py) explores
the first live sink as before. It tests a direct answer or ordinary
citation before adding a vertex. On popping a nontrivial sink it may
apply either of two rules.

* `transfer` joins all the members in a permanent equivalence class.
  The first grounded verdict discharges every member with that sign.
  The witnessed arcs are permanent. No class can partially disappear.
* `descent` tests the simultaneous rule on this entire sink before
  advancing. Every pending obligation of a member stays inside the
  sink. The independent replay tests the actual required pairs again.
  The worker retains one conditional flag while scanning each row.
* `both` tries descent first, otherwise joins the class. If a later
  descent discharges a previously joined class, one member is counted
  as an explicit descent and the others as transfers. `priced` uses
  both rules and the grouped bids at $(4,1)$.

These are local rules on the unresolved table. They need not find every
certificate of the corresponding offline systems. Their full-round and
bid lower bounds are for **ordinary chronology**. Indeed the earliest
member of the live sink in any ordinary plan must use a next token of
the sink. Otherwise every earlier fact it needs would already be settled
online, since every visible arc to an unsettled row ends inside the
sink. All fact signs are exact, irrespective of how the online policy
established them. Thus full rounds still hit disjoint delivery tokens,
and the earlier mixed-price charging argument still gives
$Y\le J_{\rm chron}$ and paid cost at most $dY$. The online stronger
proofs need not be feasible at their observed price in the ordinary
model. The conversion bound above gives a comparison to stronger optima
where needed.

### Why advancing a single representative needs a budget

Let $m\ge3$, $s=m+1$, $q=m+2$, $t=m+3$. Put $s\leftrightarrow q$,
$q\to t$, $i\to t$ and $s\to t+i$ for $1\le i\le m$. Request
$(s,t),(q,t)$ in that order. The first two singleton rounds discover
the mutual contacts. A full third round reads three distinct roles
including the cheap second event of $q$. Total delivery count is seven.
`anchor` always takes the first-discovered member's two roles in a
cycle. Its reverse search reaches $q$ only on step $m+1$ and the
forward distractions do not help. It spends $2(m+1)$ deliveries.
The ordinary directional optimum is three by taking the first event
of $s$ and the first two of $q$. No earlier prefix proves $q$ and
both demands cannot be proved by those two events alone. This is
unbounded loss even on a two-member sink at width one.

`reserve` uses both inference rules but only spends an extra pair
when already funded. Let $F$ count previous full rounds, $D$ be their
largest number of distinct roles, and $E$ include all deliveries.
Initially all are zero. Choose the representative alone only in a
nontrivial sink, after fewer than three consecutive representative
rounds and when $E+2\le DF$. Otherwise take a full round, update $D$
and reset the streak. The invariant $E\le DF$ follows by induction.
A full round adds at most the new $D$ deliveries and raises $F$ by
one. A representative pair fits by construction. Full obligations
still have disjoint tokens even with intervening uncharged advances.
Consequently $F\le E^*_{\rm chron}$ and
$E\le D E^*_{\rm chron}$. The streak cap bounds consecutive delays.
It is unnecessary for the price proof.

An alternative per-token cadence illustrates the importance of tracking
a disappearing component. Take the representative every time, increment
one counter per other distinct next token and also advance it on its
$d$th exposure. Clear its counter on **any** advance, preserving all
other counters across pivots. An optimal token appears at most $d$
times. Hence $R\le d E^*_{\rm chron}$ rounds. With $H$ the largest
full offer, all extra deliveries consume disjoint blocks of $d$
non-representative exposures. Their count is at most $(H-2)R/d$.
The resulting factor is $2d+H-2$. This variant is a proof alternative
and has no worker measurements here.

The [schedule check](../bench/vldb/crj/postings/cycle_checks.py)
includes all 4,224 graph cases above, 1,024 six-vertex cases with two
mutual contacts and reverse distractions, and four explicit controls.
For each schedule it reconstructs the delivered prefixes, checks
feasibility in the appropriate stronger system and compares the charged
rows to an optimal plan for each ordinary order. It checks the priced
dual against the exact chronological mixed optimum. The
[31,512 schedules](../bench/results/crj-posting-oracle/signs/cycles.json)
include 5,120 class joins and 208 simultaneous groups in the six-vertex
cases. The reserve also has negative controls. At five pairs, a length
two shared tail and width four it spends 74 deliveries versus 60 for
`both`. The budget is a worst-case guarantee.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_cycles
python3 -B -m bench.vldb.crj.postings.cycle_checks | cmp - "$r/signs/cycles.json"
```

### Cycle worker replay

The [independent reconstruction](../bench/vldb/crj/postings/cycle_dispatch.py)
repeats the first-pop DFS and checks the witness set at every collective
exclusion. It replays the frozen ten batches at each width, with the
ordinary answers as a separate check. The [170 runs](../bench/results/crj-posting-oracle/signs/runs.jsonl)
of worker `58e8aa9a49cecc5c8e2157014d5375e004054af2` match their typed
HDT witnesses. The five controls reproduce the earlier results. Each
of the 120 new runs matches the [forecasts](../bench/results/crj-posting-oracle/signs/predictions.jsonl)
including counters for reads, offers, contacts, transfers and exclusions.

| Rule | Width 1 deliveries | Width 4 deliveries | Width 4 rounds | Width 4 DFS visits |
|---|---:|---:|---:|---:|
| Ordinary sink | 561,578 | 541,232 | 270,504 | 723,387 |
| Transfer | 561,578 | 541,232 | 270,504 | 723,383 |
| Descent | 561,578 | 541,256 | 270,567 | 723,371 |
| Both | 561,578 | 541,256 | 270,567 | 723,369 |
| Permanent anchor | 561,802 | 541,456 | 270,728 | 723,712 |
| Reserve | 561,746 | 541,346 | 270,654 | 723,542 |

All differences in these delivery counts come from `c2rpqs/143`.
Transfer alone saves four frame visits at each width and no deliveries.
At width four, one simultaneous group discharges three negative demands.
With both rules, one receives the explicit proof and two receive transfers.
Earlier resolution changes the subsequent schedule. It adds 24 deliveries
against the ordinary sink. The reserve spends 84 and 54 representative
rounds at widths one and four, respectively. Neither improves deliveries.

Under $(4,1)$ component bidding, width one retains 503,140 deliveries
and 105,370 reads. Width four changes from 490,869 to 490,922 deliveries
and from 104,898 to 104,907 reads, adding 89 price units. In the priced
schema `sink_roles` counts offers and `full_rounds` includes every bid
round, even if only one role advances. The delivery-only bound on $F$
does not apply to those rounds. These are logical measurements. None
of these comparisons establishes a wall-time improvement.

```sh
s=bench.vldb.crj.postings.cycle_dispatch
python3 -B -m "$s" report
# Optional private reconstruction from the original meeting transcripts.
python3 -B -m "$s" forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" > "$PRIVATE/cycle-predictions.jsonl"
cmp "$PRIVATE/cycle-predictions.jsonl" "$r/signs/predictions.jsonl"
# Build the worker at the revision above before capturing the 17 arms.
python3 -B -m "$s" capture "$SOURCE" "$STORE" "$WORKER" "$PRIVATE/cycle-worker"
python3 -B -m "$s" project "$PRIVATE/cycle-predictions.jsonl" "$WORKER" \
    "$PRIVATE/cycle-worker/probe" --revision 58e8aa9a49cecc5c8e2157014d5375e004054af2 \
    > "$PRIVATE/cycle-runs.jsonl"
```

### Why the early negative increases work on query 143

The [trajectory check](../bench/vldb/crj/postings/cycle_effect.py)
holds the graph, role order, demand order, width four and price fixed.
It independently switches on component transfer and simultaneous
exclusion in a two-by-two design. All four unit-delivery arms have
worker measurements. At price $(4,1)$ the ordinary and combined arms
have measurements. The two interventions in between are simulator
counterfactuals. Every arm must reproduce the complete ordinary answer
map. The [receipt](../bench/results/crj-posting-oracle/signs/effect.json)
contains aggregates only. All comparisons of actual role identities,
cursor positions and immutable posting keys run privately.

There is exactly one eligible group, with three forward roots and one
common reverse. Holding transfer enabled, the sequence of role steps and
round boundaries is identical until the collective proof. Without the proof
the scheduler continues advancing this component. With it the scheduler
moves immediately to other demands. Every bypassed position is delivered
later. In both treatments the **four component roles end at exactly
the same lengths**. The intervening schedule changes other prefixes.

| Tariff | Common rounds | Common deliveries | Initially bypassed rounds | Initially bypassed deliveries | Deliveries until all bypassed positions recur |
|---|---:|---:|---:|---:|---:|
| $(0,1)$ | 37,635 | 75,392 | 51 | 204 | 369,411 |
| $(4,1)$ | 51,321 | 65,337 | 47 | 151 | 11,597 |

Compare the final prefix of each role with and without exclusion.
Shorter prefixes remove suffixes. Longer prefixes add suffixes. In
the next table the price of a repeated arrival still counts as one
delivery. A fresh arrival means the first occurrence in that role,
including a genuine return to its seed. A cell is a distinct oriented
posting position in the global union. The cell count on the uncached
policy is an offline statistic.

| Tariff | Changed roles | Suffix deliveries | First arrivals | Repeats | List ends | Distinct cells |
|---|---:|---:|---:|---:|---:|---:|
| $(0,1)$ removed | 3 | 83 | 61 | 4 | 18 | 28 |
| $(0,1)$ added | 6 | 107 | 82 | 3 | 22 | 32 |
| $(4,1)$ removed | 6 | 35 | 11 | 4 | 20 | 4 |
| $(4,1)$ added | 8 | 88 | 40 | 1 | 47 | 13 |

The net 24 extra deliveries include 21 first arrivals, four list ends
and **one fewer** repeat. At price $(4,1)$, 29 extra first arrivals
plus 27 extra list ends and three fewer repeats explain the 53 extra
deliveries. The nine added distinct cells cost 36 more units. Transfer
alone has a separate zero-net effect at this tariff. It trades one
first arrival for another across two more roles. Comparing the
measured ordinary and combined policies directly therefore adds 89
and removes 36 deliveries. Isolating exclusion adds 88 and removes 35.

**Seven-vertex witness.** Take edges $a\leftrightarrow b$,
$x\to t$, $y\to t$, $x\to u$ and $u\to v$. Request
$(a,t),(b,t),(a,u),(b,v),(u,t)$ in that order. All answers are false.
After seven deliveries the first two rows have a complete mutual cut.
Continuing them to exhaustion takes six deliveries and resolves the
remaining work for free. Excluding both early saves those six deliveries
at first, but later demands replay all six alongside two new deliveries
on each of reverse $u$, reverse $v$ and forward $u$. The original three
roles end at lengths four, four and five in both runs. Total deliveries
rise from 13 to 19 even with zero repeated arrivals. With $(4,1)$
bids, deliveries rise from 14 to 15, postings from ten to eleven and
the bill from 54 to 59.

```sh
s=bench.vldb.crj.postings.cycle_effect_dispatch
python3 -B -m "$s" small
python3 -B -m "$s" report
# Optional private reconstruction from the expanded trace.
python3 -B -m "$s" forecast "$SOURCE" "$STORE" "$READER" \
    "$PRIVATE/original" "$PRIVATE/expanded" | cmp - "$r/signs/effect.json"
```

## Paying for implications through earlier answers

The chronological lower bound does **not** automatically extend to
the component comparator. A later plan can advance an already answered
pair to expose new implications.

### A retired center

Fix $k,m\ge1$ and width $w=k$. Make two disjoint bidirectional stars,
with centers $s_0,t_0$ and corresponding children $s_i,t_i$ for
$1\le i\le k$. Add $m$ private outgoing leaves at every source and
$m$ private incoming leaves at every target. Place mutual edges before
leaves. Each search within the appropriate star exhausts after

$$
P=(k+1)(2m+1)+2k
$$

deliveries. Give a fresh $x$ exactly $P$ fresh outgoing leaves.
Request $(x,t_0)$ first, then $(s_i,t_i)$ for $0\le i\le k$, all
plus. Optionally prepend a pair $(a,b)$ in two new disconnected fans
of equal full search length $B>P$ in their respective directions.
Take $B=0$ without these fans.

The first star demand exhausts reverse $t_0$ after $P$ paired rounds.
The center demand then resolves without opening any forward edge at
$s_0$. Each remaining pair sees the center demand as a joint contact.
The individual axes have missing pairs. The joint cut is truncated or
has unrequested private children. There are no mutual arcs among the
remaining live demands. Every one takes $P$ paired rounds. Total live
full rounds are $B+(k+1)P$ and the maximum number of roles per round
is two.

An offline SCC plan can pay $B+P$, expose all $k$ center spokes of
$s_0$, and expose one spoke each at $s_i$ and reverse $t_i$ for every
child. This proves all signs in $B+P+3k$ deliveries. A scheduler
that retires the center immediately can violate even the claimed
factor of two against this comparator.

**Exact prices.** At every nonnegative tariff with positive sum,
start with $(\alpha+\beta)(P+B)$ and add the following cost per child.

| Permitted certificates | Additional cost per child |
|---|---:|
| Chronology or simultaneous exclusion alone | $\beta P$ |
| Component transfer, with or without exclusion | $\min(\beta P,2\alpha+3\beta)$ |
| Unrestricted one-way transfer, with or without exclusion | $\min(\beta P,\alpha+\beta)$ |

The extra disconnected fans must pay a full side. The demand from $x$
needs at least $P$ deliveries and cells. No complete cut covers a child.
If $j$ children avoid exhausting either principal, the others cost at
least $(k-j)P$ deliveries on disjoint roles. A child avoiding exhaustion
needs a contact **from** the center, hence one of $j$ distinct center
spokes. SCC transfer also needs the return contact, hence the first
delivery on each of that child's two principals. These contacts cost
at least $j$ additional cells, or $2j$ with SCC transfer. Indeed the
forward center and child postings are disjoint from the reverse star.
If $x$ exhausted forward instead, its $2P+1$ cells alone already cover
that lower bound. The resulting price is linear in $j$. Both endpoints
are attainable by exhausting every reverse principal, or exposing all
required contacts. No other member can connect two children without
the center.

**Physical guards are a different rule.** Once reverse $t_0$ exhausts,
its closed region contains every $t_i$ and excludes every $s_i$. A
stored guard for that region can settle each new query immediately.
A fixed-opposite-endpoint citation alone cannot do that, as both
coordinates differ from the center. A policy retaining the largest
completed guard in each direction is sensitive to the optional fans.
Both sides exhaust together at length $B$, retaining unrelated larger
guards. At $k=4,m=8$ the old `closure-meeting`, `frontier4`,
`frontier16`, `cited4` and `cited16` replays all cost 186 deliveries
when $B=0$ and 1,120 when $B=95$. A directory retaining every closed
guard would still find the useful region. The construction does not
rule out that stronger memory model.

### Constructing a valid obligation

The [bounded reference policy](../bench/vldb/crj/postings/sign_rows.py)
uses only delivered prefixes. Before each round, saturate all available
proofs of the chosen system, including the permitted transfers and
simultaneous groups. Write $L$ for the unresolved demands. Stop if
$L$ is empty. Select a region $C$ as follows.

1. For chronology or standalone simultaneous exclusion, use a smallest
   outgoing closure starting at a live demand in the graph induced by
   $L$. No proof needs to traverse through an earlier negative.
2. With SCC transfer, include **all** visible outgoing contacts,
   including ones to settled demands. Choose a smallest outgoing closure
   starting at a live demand. All live vertices there are mutually
   reachable. Otherwise some reachable live vertex would have a smaller
   closure. A reached settled vertex is necessarily false, since a
   settled positive would propagate back to the starting demand. It
   cannot reach any of these live vertices, or they would already be
   in a settled SCC.
3. With unrestricted one-way transfer use the whole demand table.
   A future negative could arrive from a previously unrelated demand.
   No settled negative currently points to an unresolved vertex.

Offer both next roles of every live demand in $C$, once per distinct
role root. In cases 2 and 3 also protect against **new** contacts from
retired negatives. A sufficient first version offers every role there
whose seed posting is still open and has fewer than $w$ non-self
neighbors. Other windows cannot generate a new arc. A previously
settled demand needs no new cut to justify its own sign.

Here is a tighter variant. Find a set of settled negatives whose two
windows cannot grow and whose visible arcs stay within that set.
Start with all such immutable pairs and repeatedly remove each vertex
with an outgoing arc to a removed or ineligible vertex. Add this
permanently closed set to the protected negatives. Write $N$ for the
union of these and the settled negatives in $C$. We need to block
possible new contacts from $N$ to a boundary consisting of the live
demands and the other negatives. A new arc from a known negative to a
known positive would contradict the signs. The additional immutable vertices
require no offers.

* When a potential contact requires growth on exactly one side,
  force that role into the offer.
* When both sides have to grow, offering **either** role blocks the
  contact. All such possibilities for a given owner $(s,t)$ give the
  same edge between forward $s$ and reverse $t$. Discard edges
  incident to already offered roles. A minimum bipartite vertex cover
  supplies the least additional cardinality for these local conditions.
  The [ordinary prefix cut](../bench/vldb/crj/oracle/cut.py) with
  unit thresholds computes it.

There is no need to enumerate candidate endpoint products. Combine
each seed and its retained neighbors as the visible coordinate set.
An unfinished coordinate can only gain IDs above its last retained
non-self ID, using $-1$ before any such ID. This conservatively allows
an unseen member even when unobserved list contents would preclude it.
For the non-diagonal boundary demands, store the largest source at each
target and largest target at each source. Comparing those maxima on
the at most $w+1$ visible opposite coordinates detects one-sided
growth. A visible pair in the boundary is impossible by construction.
If neither single-side test succeeds, sort the source keys and store
suffix maxima of targets. One successor search tests for a pair
strictly above both thresholds. A match involving a visible seed
would already have triggered a single-side test. This construction
takes linear space in the demand count, plus the cover graph with at
most one edge per owner. After finding the protected set, the boundary
queries take $O(n\log n+nw)$ total time for $n$ demands, excluding
the cover solver. This cost does not include the reference policy's
repeated full proof closure.

**Why every stronger plan hits the offer.** Suppose a feasible plan
does not extend any offered role. Take the coordinatewise maximum of
its prefixes and the online prefixes. This preserves all earlier
proofs. The live rows under consideration have unchanged prefixes.
Every reachable retired negative stays inside the protected negative
region. A new escape would require extending a forced role or both
ends of a covered edge. Consequently no SCC proof of an unresolved
sign can newly leave the region and return. In the unrestricted case,
every unresolved principal is fixed and no negative can acquire a new
route into the live region. A simultaneous certificate involving
other rows restricts to its live members in the region, since all
their visible obligations are internal or already settled. Physical
and ordinary earlier-fact proofs have the same property. Induction
on the stronger plan's proof steps now implies that the selected
live rows were already provable before the offer, a contradiction.

The grouped funding proof therefore holds against the **chosen**
stronger optimum with $d$ equal to the largest protected offer.
At unit delivery price, taking the full offer each time charges
disjoint private tokens. More generally
$Y\le J^*_{\rm chosen}\le\text{paid}\le dY$. Feasibility in the
middle follows from the current proof saturation itself. This bound
prices neither discovering the obligations nor the repeated closures.

### Independent escape tests

A row can be checked against **all** plans by one maximal test. Keep
each offered role at its current length and give every other role its
full prefix. If this still fails to prove the batch, every shorter
vector avoiding the row also fails. The [checker](../bench/vldb/crj/postings/sign_row_checks.py)
compares 6,720 schedules on 280 small instances with all six exact
systems and four tariffs. The [receipts](../bench/results/crj-posting-oracle/signs/rows.json)
record 25,240 such maximal tests. The explicit larger stars use the
closed-form optima and the same per-row tests. They are separate
from these schedule counts.

| $k=4,m=8$ | Live-only events | All growing windows | Boundary cover | Largest offer before and after cover | Optimal SCC deliveries |
|---|---:|---:|---:|---|---:|
| $B=0$ | 930 | 216 | 206 | 7 to 3 | 105 |
| $B=95$ | 1,120 | 406 | 396 | 7 to 3 | 200 |

The two-child relabeling in the checker exposes a role pair for which
both windows could grow. Blocking just one reduces the largest offer
from five roles to four. These examples concern a tiny, bounded
reference scheduler and establish no production timing advantage.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_sign_rows
python3 -B -m bench.vldb.crj.postings.sign_row_checks | cmp - "$r/signs/rows.json"
```
