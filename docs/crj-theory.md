# Competitive reachability joins under explicit search and memory models

**Status.** [The reference code](../bench/vldb/crj/oracle/) checks a traversal bound,
an exact offline comparator, and two extensions for factorized demands and finite
cursor storage. The results below are deterministic work counts. They establish
neither an elapsed-time speedup nor a reason to enable an executor by default.
The matching probes and memory policies are reference experiments.

```mermaid
flowchart LR
  subgraph Before
    A[Binding rows] --> B[Separate path tests] --> C[Matching rows]
  end
  subgraph After
    D[Distinct pairs or two independent factors] --> E[Shared resumable cursors]
    E --> F[Boolean verdicts or certified groups]
    F --> H[Ordered witness replay or count]
    D -. untimed copy .-> I[Complete root traversals]
    I --> J[Exact prefix minimum cut]
    E -. private trace .-> K[Independent replay]
    J --> K
  end
```

## What a certificate buys

Fix a snapshot, active graph, single predicate, orientation, adjacency order and
two variable endpoints already bound by earlier joins. Test membership under
`+` or `*`. A pair contributes at most one match per input witness, regardless
of how many walks prove it. A repeated binding still has all its occurrences
and payload. Constants, sequences, alternatives, arbitrary regular expressions,
unbound slots and correlated products need their own semantics and eligibility
proof. In particular, a variable-variable `*` identity at an ID absent from
the active graph is false. A syntactic constant can behave differently. See
[SPARQL 1.1 path evaluation](https://www.w3.org/TR/sparql11-query/#PropertyPathPatterns).

For each distinct source retain a forward BFS. For each distinct target retain
a separate reverse BFS, even at the same ID. Inverse syntax swaps the edge
orientations. Seed the queue at the root for free. Visit adjacency lists in
ascending term ID order, charging one event for **each** returned neighbor and
one for **each** list end, including empty probes. Distinct edges can rediscover
an ID. Enqueue each newly discovered non-root vertex once. A real return to the
seed proves a positive cycle. The final list end that empties the queue proves
exhaustion. A cursor can suspend inside a list. No suspension changes its future
events. This model excludes overlapping background expansion and free lookahead.

Membership in the active graph for a star diagonal and a dictionary proof that
the predicate is absent are preflight facts. They cost zero traversal events.
Check identity first. For each other demanded key $(s,t)$ let $a$ be the
forward first arrival at $t$ or, if absent, full forward length. Define $b$
dually. Prefix lengths $i,j$ certify the answer when

* **One-sided** $i\ge a$ or $j\ge b$.
* **Meeting** either one-sided condition holds or a vertex has been reached
  by both orientations. Concatenation gives a walk. Endpoint meetings already
  count as direct discoveries. Two zero-length seeds cannot prove `+`.
* **First exterior** allows only the particular joint witness defined below,
  in addition to one-sided decisions.

Write $C_{st}(i,j)$ for **decided**, including proved negatives. Each predicate
is upward closed. Either full traversal suffices. Proofs below require that the
candidate and comparator use the same certificate family. The comparator knows
the traces, pays for every prefix it uses, and shares a purchased prefix among
all demands incident to its root in that role. With $D$ the distinct keys,

$$
\mathrm{OPT}_C=\min_{x,y\ge0}\left\{\sum_s x_s+\sum_t y_t
  \mid C_{st}(x_s,y_t)\ \text{for every }(s,t)\in D\right\}
$$

over integer lengths. A global reachability index, a different BFS order,
cross-root deductions or an alternative join plan lie outside this comparison.

## Paired progress and exact cost

**Theorem 1.** Before each round choose any still uncertified key. Advance
each of its two roots by exactly one event, unconditionally. Keep all bought
progress available until its last use. The resulting event work satisfies
$\mathrm{OPT}_C\le W\le2\mathrm{OPT}_C$. The lower inequality assumes all
demands have been certified. The upper inequality also holds for a partial run.

**Proof.** Fix any feasible vector $u$ indexed by role and root. For current
lengths $x$ let $\Phi=\sum_v (u_v-x_v)_+$. If both selected lengths were
already at least their oracle lengths, monotonicity would decide the key.
Thus the two charged events reduce $\Phi$ by at least one. At most
$\sum_v u_v$ rounds can occur. Minimize over $u$. The final prefixes form a
feasible vector, giving the lower inequality. Releasing a finished cursor
leaves its conceptual prefix intact. A single key decided by either first
event attains the upper bound. This specializes the greedy covering analysis
of [Koufogiannakis and Young, Algorithm 1, Lemma 1 and Corollary 1](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf)
to two coordinates and integral unit costs. The general covering guarantee is
prior work. Lazy publication is sufficient if every round rechecks its pivot.
The charge fails for concurrent stale decisions or overshooting in larger
chunks against an event oracle.

**Counterexamples.** Give $n$ sources and a common target empty lists in the
tested orientations. A conditional second step after forward failure spends
$n$, fresh independent pairs spend $2n$, and shared unconditional steps spend
two. One reverse event suffices offline. With one demand $s\to h\to t$, order
$h$ first in both lists and put $k$ private dead ends after it on each side.
Both searches see the hub in one step. A one-sided test needs $k+3$ events on
one root, so pairing without meetings costs $2(k+3)$ against a meeting optimum
of two. Ratios across different models can be arbitrarily misleading.

### Offline cut with compressed lengths

Represent each certificate by its minimal true points in increasing forward
and decreasing reverse order. A free decision has only $(0,0)$. For every
consecutive pair $(p,b),(a,q)$ require $x_s\ge a$ or $y_t\ge b$.
Indeed $(a-1,b-1)$ is the maximal false cell between those points. Every
false cell lies below one such corner since the staircase reaches both axes.

Keep only positive thresholds named in these clauses on each root. Rounding
down to the last retained threshold changes no clause. Make a vertex at each
threshold $k$ and charge the gap from the preceding threshold, starting at
zero. Buying a forward vertex puts it on the sink side and buying a reverse
vertex puts it on the source side. Add the following directed arcs.

1. Charge the gap from network source to forward vertex and from reverse
   vertex to network sink.
2. Force prefix closure by arcs from lower to higher forward threshold and
   higher to lower reverse threshold on the same root.
3. For each clause force an arc from its forward threshold to its reverse
   threshold. It crosses exactly when neither threshold was purchased.

Forced arcs cost one more than the sum of all finite costs. Reject overflow
of the portable unsigned 64-bit domain. Buying all lengths is cheaper than
cutting any forced arc. Every finite admissible cut therefore decodes to
prefixes satisfying every clause and pays their telescoping costs. Every
feasible vector after rounding gives a cut at that cost. This proves exactness.
The construction uses standard [graph closure](https://publications.polymtl.ca/6051/)
and integral flow. [The solver](../bench/vldb/crj/oracle/cut.py) reconstructs
the prefixes and checks the original staircase points independently.

### Root cover as a separate baseline

[Dong et al., SPAA 2025, §§4.2–4.4](https://www.cs.ucr.edu/~xdong038/files/papers/2025/ppsp.pdf)
already describe sharing bidirectional searches and a vertex-cover strategy
for batches of point-to-point shortest paths. Their directed formulation
splits sources from targets, allowing an exact bipartite cover. The
[Boolean baseline](../bench/vldb/crj/oracle/cover.py) adapts that idea.
It drops only free keys and minimizes root count by giving each remaining
key the same two unit thresholds. It assigns every key to an elected root
and searches until each assigned answer is known. We run both orientations
of the unit cut, using the corresponding role first on doubly covered keys.
Neither cover sees degree or prefix costs. Report both outcomes even on ties.
This comparison measures traversal work and excludes planning time.

Few roots can still require arbitrarily much work. Give one source two
unreachable targets with empty incoming lists and let that source point
to $d$ other vertices with empty outgoing lists. The unique minimum root
cover costs $2d+1$ events on the source. Two reverse list ends certify
the batch. For $d=1001$ the regression fixture checks 2,003 versus two.
The reverse separation is also relevant. A good cover can use one event
where mandatory paired progress costs two.

The one-sided offline optimization is a bipartite instance of
[Directed Power Vertex Cover](https://dmtcs.episciences.org/articles/4256/download).
Each general staircase becomes parallel demands on the same two roles.
The contribution under study is the explicit traversal model and how to
evaluate and check its certificates, including implicit product demands.

## Factorized demand without an explicit cross product

Take exactly one Cartesian product of two independent input factors. Write
$S,T$ for their distinct endpoint IDs, $m=|S|, n=|T|$, and $A_s,B_t$ for
their occurrence counts. Every key has weight $A_s B_t$. Let $L$ be the
combined input length and $Z$ the number of matching occurrence pairs.
Several walks witnessing one key contribute the same Boolean match.
A count adds its weight once. Use exact or checked arithmetic for both
products and sums. A filter involving additional correlated columns or a
projection with `DISTINCT` can invalidate this formula.

### Streaming rows and retiring columns

[The one-sided reference](../bench/vldb/crj/oracle/rectangle.py) retains all
live reverse cursors and one forward cursor for the current distinct source.
Process sources in first-occurrence order. Iterate only live targets, also in
first-occurrence order. Resolve the current key using Theorem 1. Stamp each
visited target with the current row number.

* If the reverse cursor exhausts, retire that column. Scan its distinct
  positive arrivals and emit exactly the sources in the current and future
  rows. Include the current cell in this scan instead of emitting it separately.
* Otherwise emit the current positive, if any.
* On forward exhaustion, after the preceding rule, scan the distinct positive
  arrivals and emit only targets still live and unstamped for this row. Move
  to the next source. Earlier retirements already accounted for their cells.

For star add the root to either scan exactly once if active and missing.
An absent predicate can be settled by identity intersection alone. The rules
partition cells into completed rows, retired columns in the remaining rows,
and the unvisited remainder. In particular simultaneous exhaustion retires
the column first. No future row needs to inspect a retired target.

**Theorem 2.** Under constant-time cursor events, expected constant-time
dictionary operations, iterable live lists with constant-time deletions and
word-sized weights and sums, the one-sided algorithm takes expected
$O(L+W+Z)$ operations for ordered output and $O(L+W)$ for count. In each
case $W\le2\mathrm{OPT}_{\mathrm{one}}$ for the entire product.

**Proof.** Free diagonals account for at most $\min(m,n)$ inspections.
Every other explicit positive has a distinct root-to-endpoint arrival
event. An explicit negative retires a row or column with its last event.
Each exhausted cursor is scanned once. Distinct arrivals charge to real
neighbor events and an added star seed charges to a list end. Thus there
are $O(L+W)$ inspections and scan entries. No step into a completed key is
needed. The remaining rounds satisfy Theorem 1. For ordered output, bucket
positive distinct sources by target. Sweep original target positions, appending
each such position to its matching sources. Then sweep original source
positions and emit their corresponding target positions. Every intermediate
append accounts for at least one output row. This preserves source-major
occurrence order and duplicate witnesses, including payload carried by
position. A requested explicit result of size $Z$ still costs at least $Z$.

### Adaptive disjoint meeting groups for counts

Fix $S\cup T$ **before** any retirement. Each cursor's label is its first
positive arrival outside this fixed set, if one ever occurs. Before that
event its label is unknown. Equal known labels compose a walk and add one
minimal candidate point to the pair's certificate, at the two label discovery
times. The point can be dominated by a direct answer. Different labels imply
nothing about reachability. This choice needs no prior hub or control over
adjacency order. It permits many different hubs while assigning each target
to at most one group.

Keep live labelled columns in groups by label, and keep unlabelled columns
in a pending group. Within a row, visit labelled groups in creation order,
then pending columns. A pending column that gains a label moves to its group
after its explicit inspection. It cannot be encountered again in that row.
For each group retain the total live target weight and a running unvisited
suffix mass. Before visiting the next column, if the row label matches the
group label, add $A_s$ times the suffix mass and stamp the group paid for
this row. Skip that suffix. Otherwise solve a point with exactly the direct,
first-exterior and exhaustion checks before each paired round. Subtract the
explicit target's weight from the suffix even if it remains live.

Apply the retirement rules above. On a forward scan also exclude targets
in a group paid for this row. A column entering such a group later in the
row has already been handled explicitly. On reverse exhaustion the current
cell has never been paid in bulk, since an already paid suffix was skipped.
Groups empty after the row disappear from the iterable list.

**Theorem 3.** The label algorithm counts exactly in expected $O(L+W)$
operations under the assumptions of Theorem 2, with
$W\le2\mathrm{OPT}_{\mathrm{first}}$. It stores $O(L+W)$ words including
traversal state under the same model.

**Proof.** The single-label partition makes every skipped suffix disjoint.
The stamp rules preserve the partition invariant of Theorem 2. Each skipped
cell already has a valid two-prefix certificate, and every paid round starts
on an uncertified key. Apply Theorem 1 to this fixed family. In addition to
the previous inspection charges, an explicit match using only labels must
have acquired at least one label during that inspection. A preexisting match
would skip the group. Charge the newly acquired exterior arrival, which
cannot simultaneously be an endpoint arrival. Each root gets at most one
label. Every nonempty group visited either has an explicit inspection or
is the one matching group for that row. Migration and retirement cost at
most a constant number of list operations per column. Thus counting can
avoid enumerating **positive** cells as well as negatives. Large $W$ can
still make the whole computation quadratic or worse.

**Separation.** Place a different private dead end first on each side of the
two-hop example, then the common hub, then $k$ further private dead ends.
The first labels disagree. Each direct threshold is $k+5$ (including the
root and first dead-end list ends), while unrestricted meeting costs four.
The first-exterior guarantee cannot be transferred to unrestricted meetings.

### Matching probes and an exact special case

Optionally zip the first-occurrence lists and spend one paired round on each
non-free matched key before streaming the rows. Retain **all** cursor states
on mismatch or exhaustion, initialize the reverse groups from those states,
and continue the same label algorithm. The matching is between roles. Even
when an RDF ID occurs in both factors, the roles are independent. Every
probe is legal because both endpoints were untouched and the key was
non-free. The worst-case guarantee and expected operation bound survive.
The probes can retain up to $\min(m,n)$ additional forward cursors, so this
variant is distinct from the bounded strip policy below.

**Theorem 4.** Suppose $m,n>0$, there are no free keys and every root's
first event reaches the same exterior vertex. Then
$\mathrm{OPT}_{\mathrm{meet}}=\mathrm{OPT}_{\mathrm{first}}=m+n$.
If $m=n$, matching probes attain that cost online without knowing the vertex.

**Proof.** One event per root suffices. Any allocation buying at least one
event everywhere costs at least $m+n$. Otherwise suppose $k>0$ sources
buy zero. Each target must directly discover those $k$ distinct sources,
even under unrestricted meetings, since the missing forward prefixes
contain only their seeds. Its first event is exterior, so each target pays
at least $k+1$. The cost is at least $m-k+n(k+1)\ge m+n$. Exchange roles
for missing targets. In the balanced case matching probes label every root
in exactly $2n$ events and one bulk group answers each row. This proof
covers arbitrary graph structure after the first events. It requires the
specified order only for the exact special case.

### Exact offline cut for an implicit product

[The rectangle comparator](../bench/vldb/crj/oracle/rectangle_cut.py) computes
full profiles offline. For each source, intersect its arrivals with $T$,
add its free star diagonal when applicable, and sort these exceptions by
target rank. Add the ordinary clauses for non-free positives. Every remaining
cell is negative and needs exhaustion on either side. One arc per negative
would destroy sparsity.

Build a balanced interval tree whose leaves are reverse exhaustion vertices.
Force each internal vertex to imply both children. For each source connect
its forward exhaustion vertex to a canonical interval decomposition of all
gaps between its exceptions. If the forward prefix is unfinished, every
leaf below a chosen interval must be bought. Conversely, any satisfying
allocation extends to a cut by placing on the source side only the internal
vertices forced by unfinished rows and their descendants. No extra leaf is
forced. With $P$ non-free positive distinct cells the added graph has size
$O(n+(m+P)\log(n+1))$ for nonempty factors. Verification checks that all
unfinished reverse columns are exceptions in every unfinished row, by counting
their intersection with that row's exceptions. The generic solver can still
enumerate quadratically many positives or traverse large reachable regions.
The common-first case above uses its exact formula directly.

## Finite traversal storage, charging every replay

[The bounded reference](../bench/vldb/crj/oracle/bounded.py) considers a hard
limit $K\ge2$ on simultaneously resident **root cursors**. Preflight that a
single worst-case cursor fits its slot. With graph vertex count $N$, each
queue and discovery set holds at most $N+1$ IDs even with an off-graph seed.
A packed implementation can reserve space for both and its resumable adjacency
reader. Storage for the immutable graph, input, answer table, cache, allocator,
slot metadata and instrumentation must be budgeted separately. The Python
code enforces cursor count and records history for verification. It establishes
no process memory limit. A resource refusal or interrupted run is incomplete.

### Arbitrary pair streams

Drop a cursor only between completed key tests. On a miss start at length
zero and charge every repeated event. Protect both selected roots throughout
the test. Use no evidence from evicted cursors for a new distinct key. Let
$r_v$ be the number of admissions of role-root $v$. Replace it by one clone
per residency, assigning each demand to the two clones in use at its test.
Remove free demands. This defines an ordinary exact cut instance with optimum
$\mathrm{OPT}_{\mathrm{res}}$ conditional on that schedule's residencies.

**Theorem 5.** For any unrestricted optimum $u$ and final clone lengths
$\lambda_{v,e}$, including repeated prefixes,

$$
\mathrm{OPT}\le\mathrm{OPT}_{\mathrm{res}}\le W
\le 2\min\left(\mathrm{OPT}_{\mathrm{res}},
  \sum_{v,e}\min(\lambda_{v,e},u_v)\right)
\le 2\sum_v r_v u_v.
$$

**Proof.** Taking the maximum length over each root's clones satisfies the
original demands. Copying $u_v$ to all its clones satisfies the clone demands.
Run Theorem 1 on the realized clone instance, even if choices were adaptive.
For the extra bound, each paired round advances some selected clone below
$u_v$. Charge to a fresh increment of that clone through $u_v$. There are
at most $\min(\lambda_{v,e},u_v)$ such increments per clone. These truncated
lengths need not themselves be feasible. This comparison charges replay
explicitly. It does not optimize over eviction schedules.

If the batch is known, rank roots in both roles by decreasing number of
incident distinct non-free demands, $d_1,d_2,\ldots$, padding with zeros.
Pin the first $K-2$ roots once admitted and evict by recency among unpinned
roots, protecting both current endpoints. There is always room after
eviction. Pins have $r_v\le1$ and every other root has at most one admission
per incident demand. Therefore $W\le2\max(1,d_{K-1})\mathrm{OPT}$. The bound
can be loose. If first-to-last use intervals overlap at most $K$-fold, retaining
each cursor throughout that interval gives $W\le2\mathrm{OPT}$ directly.
Resetting everything after each request in the shared empty-target example
can spend $2n$ even with room to pin the target.

### Products under a cursor cap

For a one-sided count, keep the smaller distinct factor as columns, transposing
roles and orientation if necessary. Split it into
$q=\lceil\min(m,n)/(K-1)\rceil$ disjoint strips. Stream one row cursor at a
time across each strip. For any global optimal allocation let $U_c$ pay for
the kept side and $U_r$ for streamed roots. Each strip can copy its columns
and all rows from that allocation, so Theorem 2 gives

$$
W\le2(U_c+qU_r)\le2q\,\mathrm{OPT}
$$

for nonempty factors. Empty products cost zero. The operation bound includes
repeated scans of the streamed factor. Splitting one product into many
independently relabelled products changes the first-exterior comparator.
The strip implementation uses only one-sided certificates.

## Reproduction and evidence boundaries

Use Python 3.10 or newer from the repository root. All checks run locally
with the standard library.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/oracle -t .
python3 -B -m bench.vldb.crj.oracle.exhaustive
```

The [frozen counts](../bench/results/crj-theory/exhaustive.json) are checked in CI.
For the exhaustive check choose two roots per role, all four demands,
lengths 0 through 3. A certificate is a nonincreasing list of four required
reverse lengths ending in zero. The threshold family contains one free
function and nine threshold choices. The larger family has twenty functions
and includes the threshold family. For every assignment compare the cut
to all 256 integer allocations and recursively maximize work over every
order of unresolved pivots. Count distinct reachable states per assignment.
Both families have one zero-cost instance and worst positive ratio two.

| Family | Assignments | States | Positive instances attaining two | Cut discrepancies | Bound violations |
|---|---:|---:|---:|---:|---:|
| One-sided | 10,000 | 178,058 | 9,905 | 0 | 0 |
| General monotone | 160,000 | 3,530,026 | 83,833 | 0 | 0 |

Graph checks use all 512 directed three-node graphs including self-loops,
both orientations and both closures, with an isolated active node and
an off-graph endpoint. They compare six schedules to independent transitive
closure. Two factor arrangements give 4,096 rectangle cases, supplemented
by 250 seeded overlapping cases. Expanded cuts check the compressed
comparator. Another 128 seeded inputs cross two certificate families, three
eviction policies and four slot limits. Eighty factor inputs check strip costs
at four limits. Selected deterministic checks from the unit suite follow.

| Product or stream | Paid events | Exact comparator |
|---|---:|---:|
| 4,096 by 4,096 balanced common-first hub, first-exterior rows | 16,382 | 8,192 |
| Same product, matching probes | 8,192 | 8,192 |
| 1,024 by 1,024 empty lists, one-sided | 2,048 | 1,024 |
| 64 sources to one empty reverse list, three slots, one pin | 2 | 1 global, 1 residency |
| Same inputs, reset after each key | 128 | 1 global, 64 residency |

The large hub test uses multiplicity $10^9$ at each ID. Its exact count is
$4096^2\cdot10^{18}$ in arbitrary-precision Python. A bounded result type
must detect this overflow. Neither that value nor the event counts measure
serialization, physical seeks, decoding, queueing, scheduling, actual RAM or
end-to-end query latency.

The root-cover tests also compare both orientations to all 64 possible
root subsets on each of the 512 three-by-three role graphs. For a trace
stream of distinct keys, evaluate this baseline with the same graph
and fixture flags used by replay.

```sh
python3 -B -m bench.vldb.crj.oracle cover graph.json traces.jsonl --manifest manifest.json
```

### Untimed private trace checks

Supply a graph JSON with integer `nodes` covering **all** active subjects
and objects, single-predicate `edges` in the stored direction, and optional
`predicate_known`. IDs and their ordering must match the executor. For
simulation supply one JSON object per line with `plus`, `inverse` and `pairs`
in original occurrence order. For replay use v1 trace lines with distinct
pairs in first-use order, zero decisions, cursor events and final decisions.

```sh
python3 -B -m bench.vldb.crj.oracle simulate graph.json batches.jsonl
python3 -B -m bench.vldb.crj.oracle replay graph.json trace.jsonl --manifest manifest.json
```

The optional fixture manifest checks ordered coverage, cardinalities,
orientation, closure and predicate presence. It permits absent-predicate
cases alongside one known graph. Trace equality checks event roles, roots,
per-root indices, neighbors including list ends, exhaustion, pivot order,
rounds, decisions and JSON types. The simulation schedules are forward-only,
reverse-only, smaller root adjacency degree with forward ties, fresh paired
per distinct key, retained paired, and retained paired with meetings.

The reference caps a batch at 4,096 distinct pairs, 65,536 online events per
schedule, 500,000 full-profile events and 1,000,000 candidate meeting probes.
These are sampling limits for tiny checks. Skips have an explicit reason and
must remain in coverage reports. Zero optima have null ratios and must have
zero work. Keep graph exports and traces private. The report emits counts,
ratios and input digests. Optional `--binary` and `--revision` identify a
measured executable and its supplied full revision. A trace can verify only
the demands it contains. Typed result, multiplicity, cancellation, memory,
and complete eligibility checks remain necessary outside the oracle.

### Verifying an implicit product

For a paired or first-exterior (`hub`) trace of explicit pivots, supply a
separate fixture line per trace in the same order. Use the **original**
ordered distinct IDs including every retired and skipped root. Positive
integer weights default to one. An optional integer `count` is an assertion
about the weighted result. Use a fixture independent of candidate decisions.

```json
{"source_ids":[1,2],"target_ids":[3,4],"source_weights":[2,3],"target_weights":[4,5],"count":45}
```

```sh
python3 -B -m bench.vldb.crj.oracle replay graph.json pivots.jsonl --factors factors.jsonl
```

For example, the fixture above has count 45 when both sources have an edge to
a common exterior vertex and it has edges to both targets. The verifier
reconstructs the pivot events using the fixed union of endpoint IDs. It
also checks the **entire** product with a second calculation. From the
replayed prefix events, collect direct endpoint arrivals, free diagonals,
exhaustions and first-exterior labels. Each common known label induces a
disjoint product. Sum the products of left and right weight totals by label
and add matching points outside them once. For coverage, restrict to
unexhausted rows and columns. Sum the corresponding **unweighted** group
products plus distinct decided points outside them, including false free
diagonals. This subset of certified cells must have cardinality equal to the
product of the remaining dimensions. Every other cell has an exhausted
side. An absent predicate is settled by identity alone.

This checks terminal certificate coverage in expected linear input plus
event work. The separate offline comparator can be more expensive and uses
all demands, including omitted pivots. The report distinguishes explicit
pivots, distinct demands and occurrence counts. A pivot trace cannot establish
the exact instant a bulk group was discharged or the producer's arithmetic
on omitted cells. Compare the emitted result independently.

## Relationship to earlier work

* [Near-Optimal Bidirectional Search](https://arxiv.org/abs/1703.03868)
  relates necessary heuristic-search expansions to vertex cover.
  [Instance-optimal bidirectional Dijkstra](https://arxiv.org/abs/2410.14638)
  studies shortest-path edge examinations. Here many Boolean demands share
  deterministic prefix purchases under a narrower comparator.
* [Two-hop labels](https://epubs.siam.org/doi/10.1137/S0097539702403098)
  precompute reachability or distance witnesses. First-exterior groups use
  one online witness per root and remain incomplete by design. Direct
  arrival and exhaustion supply completeness.
* [Multi Reachability Query Processing](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/dasfaa07multijoins.pdf),
  [Waveguide](https://arxiv.org/abs/1504.08262) and
  [PathDB](https://arxiv.org/abs/2507.01755) address broader query or path
  planning problems. [C-Graph](https://lzhou-arch.github.io/publication/zhou_icpp18/zhou_icpp18.pdf)
  studies concurrent reachability queries. Shared physical adjacency reads
  and parallel execution are separate from the logical event model here.
* [Aggregation and Ordering in Factorised Databases](https://arxiv.org/abs/1307.0441)
  establishes the relevance of partial aggregation over succinct products.
  [Output-sensitive acyclic CRPQ evaluation](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ICDT.2026.18)
  measures a different query class and input/output complexity. Our product
  bound begins with the factors already available and depends on traversal
  work as well as output. Producing suitable factors is a separate cost.

The proposed contributions to evaluate are the specific operator,
disjoint adaptive witnesses, comparator machinery and resource tradeoffs.
Priority of these combinations remains open.
