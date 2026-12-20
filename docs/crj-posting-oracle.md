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
