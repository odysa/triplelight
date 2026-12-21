# Independent checks for ordered reachability joins

A compressed adjacency list can serve many logical traversals. Earlier
negative answers can even **increase** the work of delivering events to
those traversals when they leave a shared cursor behind. The distinction
matters for comparing orders on a factorized demand. We state precisely
which costs and invariants survive this kind of reuse.

```mermaid
flowchart LR
  subgraph Before
    P[Private cursor event] --> I[One ordered index request]
    I --> T[Recheck current pair]
  end
  subgraph After
    K[Ordered demand] --> A{Proof already available}
    A -->|yes| O[Boolean answer]
    A -->|no| C{Cached next postings}
    C -->|yes| R[Deliver all hits]
    C -->|neither| B[Buy both in order]
    R --> A
    B --> A
    G[Closed set guard] --> A
  end
```

These are [independent finite checks](../bench/vldb/crj/rectangle_proof/).
The checker builds complete immutable walk tables from graph edges. It
uses a separate transitive closure by repeated relational composition
for answer signs. Table construction is outside the simulated algorithm.
No production path or default changes here.

## Cached posting bound

Fix one finite snapshot, direction, predicate, sorted adjacency order
and ordered demand stream. A cursor is scoped by role and root. It
consumes a deterministic BFS tape with one event per edge and one
marker per finished adjacency list. There is one shared, initially empty
posting cache. The key of a posting is the orientation, current vertex,
and either start or the previous neighbor. A lookup at a given key
always returns the same next neighbor or end marker. All purchased
postings and cursor positions persist. A **purchase** is the first
request for a shared posting. A **delivery** is any advance of a
particular cursor, including the first use of a purchased posting.

Use the `union` rule of [the posting experiments](crj-posting-oracle.md).
Check a fixed monotone proof family on the current request. If undecided,
deliver **all** next events already in the cache. If neither event is
cached, purchase and deliver both, forward then reverse, even if the
first would suffice. Check the verdict only after this step. Use direct
discovery and exhaustion, optionally with interior meetings, identically
in the two variants. Free identities and absent predicates are resolved
before traversal.

`seal` may also finish when a cursor with a sole pending vertex can
continue only inside a known closed set excluding its goal. Check direct
answers first. Our replay remembers the largest nonempty arrival set of
an exhausted root in each role, including the root itself for membership.
A check occurs on entry and after either side delivers an end marker.
Every remaining expansion on the sealed side must be inside that set.
Each such list was fully consumed by its exhausted witness in the same
orientation. Thus the ordinary negative proof by exhaustion is attainable
using only currently cached postings. This **attainability** is the
essential hypothesis for allowing other shortcuts.

**Theorem.** The two variants buy exactly the same ordered posting keys,
including at each completed demand boundary. At every such boundary let
$B$ be cumulative purchases, $D$ ordinary deliveries and $E$ deliveries
with shortcuts. Then

$$
                 B \le E \le 2D-B .
$$

**Proof of purchase invariance.** For cache $P$ define $c_v(P)$ as the
largest initial segment of root-role $v$'s entire tape whose keys all
belong to $P$. No current position can exceed it. At a fixed cache, if
the current pair has an ordinary proof at these two maximal lengths, a
purchase cannot occur. Some proof must be found by the time both lengths
are reached. If there is no ordinary proof at these lengths, monotonicity
and attainability exclude every earlier proof, including the shortcut.
Both policies must therefore advance to these same lengths and purchase
the same two missing keys. Induct over purchases and demand boundaries.
This does not require the private positions to agree at the start or end
of a demand.

**Proof of the delivery bound.** Label a private event by role, root
and position. Every paid step delivers two private events common to both
runs. Before the last purchase of the current request, every shortcut
replay advance is also an ordinary event by the next shared purchase
boundary. Consider a replay step in the final drain, including a request
that needed no purchases. The ordinary run has a proof at its final
positions for this request. The shortcut run has no ordinary proof yet.
It must therefore lag at least one of those two positions. The next
event of that lagging side is cached, by purchase invariance. The replay
rule must deliver it. This assigns each shortcut replay step a distinct
ordinary private event. An event paid on the ordinary run has already
been paid at exactly that private position on the shortcut run, so this
injection uses only ordinary replay events. Each step delivers at most
two events. Hence $E-B\le2(D-B)$. Retention of the whole history as a
proof device does not require an executor to materialize that history.

### A tight construction with a shared tail

For odd $m>0$ and $r>0$, make $m$ branches from $a$ to $s_i$. Every $s_i$
enters the same directed chain $v_1,\ldots,v_r$, ending at $v_r$. Another
chain $a,w_r,\ldots,w_1$ branches to all $t_i$, each with the sole edge
$t_i\to q$. All named vertices are distinct. Use two disjoint auxiliary
chains. The first starts at $b$ and has $(3m+2r-1)/2$ edges. The second
has $3m+2r+1$ edges and ends at $z$. The extra case $m=1,r=0$ uses
just $a\to s$, $a\to t\to q$ and the two auxiliary chains.

Process $(a,z),(b,q)$, then $(s_i,z),(s_i,t_i)$ for each $i$. The first
request fully scans the component from $a$, using $f=6m+4r+1$ events
per direction. The reverse cursor from $z$ has two events left. The
second uses $g=3m+2r$ events per direction, reaching $a$ in the reverse
scan from $q$ but leaving its last two markers unread. The guard rooted
at $a$ stays largest. These requests cost $B=2(f+g)$ purchases.

The ordinary policy now consumes the $2r+1$ cached events from each
$s_i$ on its first request. Its second request is already settled by
exhaustion. The shortcut skips the first request because $z$ is outside
the set closed by $a$. On the second request the same set contains $t_i$.
Now **both** private next events are cached throughout the $2r+1$ steps
to forward exhaustion. There is no meeting. This yields
$D=B+m(2r+1)$ and $E=B+2m(2r+1)$. Taking $m=r$ to infinity through odd
values approaches a ratio of two. Conversely, keeping only $(a,z)$ and
the $(s_i,z)$ requests gives the shortcut just $2f$ deliveries and leaves
the ordinary policy $m(2r+1)$ extra. The possible savings ratio has
no constant upper bound.

### Checks and scope

[The ledger](../bench/results/crj-rectangle-proof/postings.json) includes
all 512 three-vertex directed relations, four frozen request orders,
plus and star, paired and meeting. In these 8,192 comparisons the shortcut
made 397 exclusions, reduced deliveries in 326 cases and tied in 7,866.
No tiny case exposed a regression. In contrast, the smallest construction
above has 20 purchases, 21 ordinary deliveries and 22 with the shortcut.
At $m=r=101$ both policies buy 3,032 postings while deliveries increase
from 23,535 to 44,038. On the reduced demand sequence they fall from
22,525 to 2,022. Both certificate families produce these figures.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/rectangle_proof -t .
python3 -B -m bench.vldb.crj.rectangle_proof.postings \
  | cmp - bench/results/crj-rectangle-proof/postings.json
```

The proof is independent of the bit representation of each posting.
It gives no bound on bytes decoded, cache evictions, seeks per physical
block, time or RSS. Changing the demand order or silently discarding
cursor positions can invalidate the coupling. The shortcut must have an
ordinary proof inside the same purchased closure. A separately indexed
reachability fact need not have one.

## Weighted rows, matching and reserved discoveries

Consider two independent input factors with fixed, positive integer
multiplicities $A_s,B_t$ on their distinct IDs. Fix the active graph
domain, relation, order, path direction and positive or reflexive
transitive closure. Both endpoint slots are variables. The scalar is

$$
             \sum_{s\in S,t\in T} A_s B_t\, [s\leadsto t].
$$

A witness variable local to one arm can multiply its factor. Multiple
walks or simultaneous discoveries for one pair cannot multiply the
Boolean indicator. Correlated factors, solutions with unbound endpoints,
projection with `DISTINCT` and explicit ordered output need their own
semantics. The [reference verifier](../bench/vldb/crj/rectangle_proof/reserve.py)
accepts strictly increasing factor keys and positive 64-bit weights.
It guards products and partial sums by the remaining unsigned 64-bit
capacity, and returns no scalar on overflow or an event-budget abort.
When traversing columns first it swaps the factors **and** reverses the
path direction. These changes preserve each contribution.

```mermaid
flowchart LR
  subgraph Before
    S[Source rows] --> J[Materialize pairs]
    T[Target rows] --> J
    J --> R[Resolve one pair]
    R --> C[Count matched rows]
  end
  subgraph After
    F[Two sorted factors] --> M[Implicit matching probes]
    M --> A[Probe remaining row roots]
    A --> H[Reserve future direct discoveries]
    H --> G[Freeze contiguous column runs]
    G --> D{Shared exterior label}
    D -->|yes| B[Credit one weighted run]
    D -->|no| P[Resolve one cell]
    P --> V[Consume reserved or paired events]
    V --> Z[Checked scalar]
    B --> Z
  end
```

### Constructing a matching without expanding demand

Use the larger factor as rows to exploit asymmetry. Distinguish the
two roles even when they carry the same term ID. An absent predicate
makes every pair free, with active identities only under star. Otherwise
positive closure has a complete bipartite demand graph. Star removes
equal-ID cells since these can be settled from active-domain membership.
Zip the first $p=\min(|S|,|T|)$ keys in each ordered factor. For star
rotate the targets of the conflicting equal-ID positions when at least
two conflict. A single conflict can swap targets with any other matched
position, since each factor has distinct keys. At size one, use a spare
key if possible. With only one equal key on both sides the active graph
is empty. This constructs a maximum non-free matching in linear work
and space. Its size reaches the smaller shore unless every cell is free.
Eliminate any roles with no non-free incidence from statements about
mandatory active roots.

### An online reservation rule

Use the [retained cursor model](crj-theory.md). Proofs are either direct
discovery or exhaustion, optionally with unrestricted interior meetings
or the fixed first-exterior label. Freeze the exterior exclusion set
$S\cup T$ across the entire execution. No cursor loses progress. Every
neighbor and end marker costs one unit, counted **per private cursor**.
An offline comparator knows the entire tapes and picks prefix lengths
of minimum sum that certify every pair under the identical predicate.
The comparator can allocate one side zero. Without advancing a role,
a non-free positive must then be explained by direct discovery on the
other side. A negative must be explained by exhaustion.

1. Buy one paired round on each non-free matching edge. Each root has
   been untouched at the start of its probe.
2. For each untouched **row** root $s$ select an incident matched column
   $t$. The first two matched columns suffice to avoid a free identity.
   Skip already certified cells. Buy the first forward event of $s$.
   If the pair now has a positive proof, **reserve the future first
   discovery of $s$ in the reverse tape of $t$**. Store only the key
   $(t,s)$. Its position is unknown. Otherwise advance $t$ through any
   previously reserved discoveries and buy the first unreserved reverse
   event as the counterpart of this row probe.
3. Sweep the product in factor order. At an undecided cell always advance
   reverse first. If the new arrival consumes a reservation, erase it
   and retest with no forward event. Otherwise buy the forward event
   before retesting, even if the reverse move alone decided the cell.

The reservation table lives on one side only. Reserving discoveries on
both sides with this same rule would require a new argument when the
second event consumes a reservation. The verifier applies the rule only
to private cursor events. Sharing physical postings is a different cost
model from this theorem.

**Theorem.** This schedule uses at most twice the optimal retained
prefix cost for the chosen proof family. On a common first exterior
contact, with the larger factor as rows and either meeting family,
the cost is **exactly optimal even for unequal factor sizes**.

**Proof.** Partition paid tokens and any outstanding reservations into
disjoint groups of size at most two. Each group has at least one member
in every feasible offline allocation.

* On a normal paid pair, just before the round the current cell failed.
  Therefore a feasible prefix vector buys at least one next token.
  This applies to the initial matching and to step 3 whenever the reverse
  event was unreserved.
* A positive row probe at a previously unresolved cell gives a valid walk.
  An allocation omitting the row's first event must discover that row ID
  directly in the anchor's reverse tape. This discovery must exist in
  the future, since the pair was unresolved before the probe. Pair the
  first row event with that discovery, even if never delivered online.
  Distinct row probes have distinct reserved discoveries. No discovery
  is reserved twice, and the algorithm recognizes it on its first arrival.
* After an unsuccessful extra probe, consider an allocation omitting the
  row. For a positive it must reach this row ID in the reverse tape, and
  for a negative it must exhaust that tape. Neither event can be an older
  reserved discovery, which names a different row and is a neighbor event.
  Neither occurred before the probe. Thus the allocation contains the
  first unreserved reverse event after the probe. Such an event always
  exists because a final list marker cannot be reserved. Pair this event
  with the row probe. All intervening reserved events already belong to
  earlier groups.

The sum of group sizes bounds the actual work, proving the factor two.
This argument is independent of the multiplicities. The difference
from the standard sparse covering step is the pairing with one specific
**unlocated future event** that can be recognized when it arrives.

For exactness, suppose every incident root's first event goes to the
same vertex outside $S\cup T$. One event per active root suffices.
For every root omitted by a feasible allocation, choose an incident
pair. Its opposite tape must discover the omitted root directly, after
its first event, which was exterior. Different omitted roots require
different arrival events, even when some IDs occur in both roles.
Together with the first events of all non-omitted roots this gives
the lower bound of one event per active root. Matching and successful
one-sided probes buy exactly those first events in the rectangle.
In particular the argument does not rely on knowing the exterior vertex
or testing degrees in advance.

### Why unreserved probes fail

Take $m$ distinct sources with the sole edge to a common $h$, followed
by $h\to t$. Append one last source $x$ whose only continuation is a
disjoint chain of $m+2$ edges. The column factor contains only $t$.
The negative $(x,t)$ needs either $2m+5$ events on $x$ or $2m+3$ events
from $t$. The latter alone certifies everything. A paired matching probe
plus $m-1$ successful one-sided probes prepays every positive. Continuing
with ordinary pairs on the negative uses $2(2m+3)+m-1$ events. Its ratio
tends to 2.5. Consuming the $m-1$ reserved discoveries removes exactly
that excess and attains the bound of two. At $m=101$ the exact optimum
is 205, the unreserved run spends 510 and the corrected one spends 410.

### Ordered aggregation and checks

Freeze the post-probe contiguous runs of columns with an equal known
first exterior label. For a matching row label each cell in that run
is positive. Add the row weight times the run mass once. Otherwise
inspect the cells of that run in order. Later labels cannot invalidate
the frozen partition. Distinct runs never overlap, so explicit cells
and bulk credits partition the product. A run mass above the arithmetic
limit can be represented by a single overflow sentinel, since any row
mass is positive. Inputs and label runs occupy linear space in the
number of roots in addition to retained traversals and reservations.
There is no materialized pair table in the scheduler. In the worst
case it can inspect every pair. This simple verifier makes no subquadratic
scheduler-time claim. Its complete offline tape provider and independent
oracle use more space than the schedule.

The [rectangle ledger](../bench/results/crj-rectangle-proof/rectangles.json)
covers 512 three-vertex digraphs, two asymmetric input arrangements, both
closure forms, three proof families, both orientations and three schedules.
All 6,144 minimum cuts agree with direct integer-vector enumeration.
All 36,864 scheduled scalars agree with independent transitive closure
and multiplicities. Compare schedules within identical orientation,
demand and model.

| Comparison | Fewer events | Equal | More events |
|---|---:|---:|---:|
| Matching probes vs ordinary sweep | 1,116 | 11,056 | 116 |
| Reservations vs matching probes | 1,358 | 10,682 | 248 |

The grid creates 1,440 reservations, 340 consumed later. Every regression
is retained as graph mask, factor plan, plus flag, proof model,
orientation, changed strategy, optimum, baseline and changed event counts.
Mask bit $3s+t$ represents the edge $(s,t)$. The common-contact 31 by 4
case takes 68 events for the ordinary sweep, 62 for matching and 35 for
reservations with the larger factor as rows. The opposite orientation
spends 62 with reservations. These are synthetic simulations and provide
no basis to change the default.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.rectangle_checks \
  | cmp - bench/results/crj-rectangle-proof/rectangles.json
```

## Native explicit-demand controls

This [second checker](../bench/vldb/crj/rectangle_proof/traces.py)
consumes the private graph and ordered demand batches together with
event traces and dispatch logs. It checks **every** entry of the
version-one traversal event format. Free demands come first. For the
two cover strategies enumerate subsets of the smaller shore of the
non-free graph. Each subset forces all opposite endpoints of uncovered
edges. Take the least cardinality and maximize the preferred shore,
then direct double-covered edges toward that shore. A chosen cursor
uses only its own discovery or exhaustion proof.

The native `matched` strategy completely resolves the pairs of a maximum
matching first. It then resolves the residual in original order, using
ordinary meetings throughout. This differs from the weighted reference
algorithm's one-round probes. Check that the prefix consists of disjoint
edges, that its size equals the independently enumerated cover, and
that the matching and residual subsequences each preserve input order.
Reconstruct all discovery and end events, every verdict with its reason
and round, and compare signs to the independent closure. Multiplicities
of original demand rows are preserved in the positive-row total. Compare
each work total to the corresponding exact prefix cut. The common-prefix
factor-two bound applies to `matched`. A minimum number of roots alone
does not imply this bound. The verifier has an explicit smaller-shore
limit of 16 because it enumerates subsets.

The [shared aggregate record](../bench/results/crj-rectangle-proof/controls.json)
reproduced identically on both the embedded ID and HTTP captures. Each
surface contributes 15 eligible tiny batches times three forced controls.
On each control the 138 input rows yield 81 distinct keys across batches,
four free identities and 63 positive input rows. Counts below are per
surface and include all 15 batches.

| Strategy | Open forward | Open reverse | Matching size | Events | Model optimum |
|---|---:|---:|---:|---:|---:|
| `cover` | 32 | 5 | 37 | 217 | 168 |
| `cover-reverse` | 16 | 21 | 37 | 217 | 168 |
| `matched` | 48 | 56 | 37 | 224 | 138 |

The two endpoint-cover costs tie despite the different role mix. Here
`matched` spends seven more events despite access to a stronger proof
family. The hashes bind the graph, ordered input and three complete
private trace files. This replay checks the traversal and selected
counters, with no independent timing or memory assertion. Both captures
used native sources at `c666b093f939c874e356fdfaa3f3d461a6c33818`.
The SHA-256 digests below identify the three binaries.

| Program | SHA-256 |
|---|---|
| `wdbench-ids` | `fdff7409e144a38dd74576920d6119670f469179c99013a4a5561ad7b188080d` |
| `triplelight` | `1d9e15a51f5c08927fdacc92510dd708030677d7941ecfd6315c036ee44efda9` |
| `crj-graph` | `1fcb4e1266978bed3b902472dfa01fee6f361ddf0b8916f139e48b199bbf05f5` |

Use the cover trace driver from the native control experiments with a
fresh private output path. Point `$suite` to the tiny suite and `$store`
to the matching tiny snapshot.

```sh
for surface in ids http
do
  python3 -B bench/vldb/crj/cover_traces.py "$private/$surface" \
    --release "$release" --suite "$suite" --store "$store" --mode "$surface"
  python3 -B -m bench.vldb.crj.rectangle_proof.traces "$private/$surface" \
    | cmp - bench/results/crj-rectangle-proof/controls.json
done
```

Each private directory needs `graph.json` with `nodes`, `edges` and
`predicate_known` in native ID order, `batches.jsonl` with the original
duplicate-bearing `pairs`, `plus` and `inverse`, and one `.trace` and
`.dispatch` per strategy. Use the native snapshot's actual IDs. A
consistent relabeling can still change sorted traversal order.

## Prior work and claim boundary

* [SPARQL 1.1 §§9.3–9.4](https://www.w3.org/TR/sparql11-query/#propertypaths)
  describes path multiplicity and arbitrary-length reachability. A factor
  weight comes from the input solution multiset. It cannot be replaced
  with a count of walks.
* [Dong et al., SPAA 2025, §4](https://www.cs.ucr.edu/~xdong038/files/papers/2025/ppsp.pdf)
  already use cover-based search planning and shared bidirectional
  expansion. The cover controls are references for root choice.
* [Koufogiannakis and Young, Algorithmica 2013](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf)
  give a general sparse online covering method. The two-token charge for
  an undecided monotone pair is an instance of established reasoning.
  The reservation rule exploits the identity of a future direct arrival
  forced by a positive reachability proof. We claim the guarantees above
  for this rule and information model, without claiming that matching,
  delayed charging or competitive covering originated here.
