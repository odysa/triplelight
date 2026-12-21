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
scheduler-time claim for general products. The schedule advances
lazy BFS streams. Separate offline checks materialize complete tapes.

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

## An exact oracle from first contacts

The [first-contact checker](../bench/vldb/crj/rectangle_proof/first_cut.py)
asks when the exact **unrestricted retained** optimum of a weighted
rectangle can be computed without enumerating the rectangle or exploring
the whole graph. It handles all three positive certificate families above,
including mixed positive and negative demands. The proof uses one
neighbor per event, one end marker per list, and BFS exhaustion.
It requires unweighted logical event costs. Swapping in blocks containing
many neighbors invalidates the charging argument.

**Theorem.** Let $N$ count root-roles incident to a non-free key in
an independent product $S\times T$. Suppose every non-free key is decided
with at most one event at each endpoint. Then the unrestricted optimum
and the multiplicity-weighted scalar are computable in expected
$O(|S|+|T|)$ operations with at most $3N$ distinct private tape positions
inspected. Eligibility itself needs at most $N$ such positions. A
failure of this test gives no infeasibility result. Count arithmetic is
checked. The work of constructing this oracle is separate from its answer
and can greatly exceed the optimum.

### Recognizing the domain

Omit all pre-resolved cells, including star diagonals. Drop roles with
no remaining incidence. With unknown predicate all cells are free.
An empty-role first event is a list end and proves a negative for every
active incident cell. Call other roles live. Every live/live non-free
cell must therefore be positive under the hypothesis. Write $f_s,r_t$
for first neighbors. The complete list of possible first contacts is

$$
 f_s=t,\qquad r_t=s,\qquad f_s=r_t.
$$

Allow the third alternative only for a meeting model, restricting it to
exterior vertices for the first-label model. Tabulate column frequencies
by $r_t$. For each live row look up the frequencies at $s$ and at the
allowed meeting label $f_s$, combining equal labels once. Add the direct
forward target and any free diagonal if live and outside these groups.
The count must equal the number of live columns. This certifies coverage
without allocating even a Boolean per pair.

On success use the product of live endpoint masses with a per-row
correction for free star identities. In particular, off-graph self
identities do not become true. Reduce only proven Boolean matches.

### A first-event lower bound and the all-positive formula

In **any** demand graph, mark a role $u$ if some positive incident request
cannot be proved from its opposite role's first event alone. Let $U$ be
these roles. Every feasible solution must pay at least one distinct
token per mark. Charge the first token of a present marked role. For an
omitted mark choose a witnessing incident edge. Its opposite traversal
must discover the omitted ID directly, strictly after its first event.
The latter arrivals are distinct for distinct omitted roles. They cannot
be charged as first tokens elsewhere. A matching of the remaining induced
non-free graph still requires one additional first token per edge. Thus

$$
       \mathrm{OPT}\ \ge\ |U|+\nu(G[V\setminus U]).
$$

The lower bound also applies to mixed signs. If every non-free request is
positive and first-contact eligible, equality holds. Take the first token
of every marked role. Every edge to an unmarked role then has a direct
proof on its marked endpoint. The edges between two unmarked roles have
mutual direct first contacts. They are disjoint, since one first event
can name only one endpoint. Select either end of each such edge. Marked
pairs succeed by first-contact eligibility. In a product, frequency
counts determine the marks and the implicit matching procedure computes
the residual bound in linear time.

### Only three useful prefix levels

There exists an optimum in which each role holds zero events, its first
event, or its full exhaustion prefix. To see this, consider a nonempty
role held strictly between the latter two levels. Truncate it to one.
Every incident request with both endpoints present is still proved.
Any request to an omitted counterpart must have been positive, since
the truncated role did not exhaust. If the first event alone does not
prove it, the old prefix must have contained a later direct arrival
of that omitted ID. Restore the other endpoint's first event instead.
There is one distinct released token per restoration. All active proofs
remain valid. Repeat for every intermediate prefix.

### Linear-time formula with empty roles

Start with one event per role. A role holding zero events is **omitted**.
Non-free keys cannot have both ends omitted. Consequently all omissions
are on one shore, except for a possible single equal-ID pair on opposite
shores under star. Consider omitting a set $J$ of columns while keeping
all rows. For a nonempty row define

$$
 H_s=(\{f_s\}\cup\{s\text{ if star}\})\cap T,
 \qquad w_s=L_s-1 ,
$$

where $L_s$ is the row's complete exhaustion length and $T$ here contains
only incident columns. Empty rows are complete at their first event.
The three-level property makes the maximum savings for exactly this
omitted set

$$
              |J|-\sum_{s:\,J\not\subseteq H_s} w_s .
$$

Indeed a column in $H_s$ is free or already discovered. Any omitted
column outside it forces the row to its full level. Exhaustion also
suffices, by direct discovery or a negative answer. Use the symmetric
formula for omitted rows.

* For one or two omitted columns, cap each $w_s$ at two. If any capped
  term is paid, there is no positive saving to miss. A nonempty tape has
  $w_s=1$ precisely for one self-loop followed by its end marker. This
  takes at most one additional inspection per such candidate. Sum all
  capped charges and aggregate the discounts for singleton IDs and for
  equal two-ID holes. One scan finds both maxima.
* Under star, omitting the same ID on both sides gives the sum of the
  two singleton savings. The omitted roots exempt their own identity,
  so neither pays for a full extension. Keep the clipped singleton
  values even when negative, since their sum must be compared with zero.
* With at least three omissions on a shore every opposite role must
  exhaust. The best such choice omits that **entire** shore. Evaluate
  extra exhaustion work cumulatively until it reaches the omitted shore's
  size. At that point it cannot improve on the initial solution.
  These two symmetric scans inspect at most $N$ extra positions in total.

Subtract the best nonnegative saving from $N$. All work uses linear
dictionaries, including the possible hole pairs. Reading the first
events, optional self-loop checks and cumulative scans accounts for at
most $3N$ distinct positions. The Python verifier may revisit the beginning
of a tape while obtaining its capped length. A resumable implementation
can retain the first two events and avoid this repeated work.

### Independent linear-size cut

A second construction checks the formula. It has a linear-size network,
with separate costs for finding full lengths and solving the flow.
Denote the first and full purchases by $P_v,F_v$, with $F_v$ implying
$P_v$. Give the first unit cost and the full upgrade cost $L_v-1$.
For an empty role identify the two variables. Omitting a full-level
option is safe if there are no negative incident cells, by the same
direct-arrival exchange. It is also safe when the upgrade costs at
least the role's active degree. Instead buy the first event of each
missing neighbor. A number of positive incident targets also lower-bounds
the number of distinct discovery events and corresponding list ends.

For a non-free cell $(s,t)$ enforce $F_s\lor P_t$ unless $f_s=t$, and
$P_s\lor F_t$ unless $r_t=s$. When both exceptions occur, add
$P_s\lor P_t$. Here a missing first neighbor is never equal to an ID.
These constraints forbid omitting both ends and force the full upgrade
whenever the present role's first event cannot settle a missing partner.
The assignment of all first events is feasible, so $N+1$ suffices for
each implication capacity.

To avoid one arc per key, a row has at most **two holes** among the
columns for its first family of clauses. Two distinct holes have the
form $\{s,f_s\}$. Connect each such pair in an auxiliary graph on column
IDs. Orient the edge from $s$ to $f_s$. Each vertex has at most one
outgoing edge. Every induced subgraph therefore has a vertex of degree
at most two. Peel these vertices and color in reverse order with three
colors. In each color a row now has at most one hole. A prefix and a
suffix chain represent all other columns with at most two links per
color. Apply this construction transposed for the second clause family.
Mutual direct hits take at most one explicit clause per row. Together
the network uses at most $4N+2$ vertices and $14N$ arcs. Its auxiliary
chains enforce exactly the required implications since each reaches
only the indicated interval and no other terminal.

### Online recognition with a constant number of candidate anchors

An offline first-contact test can spend arbitrarily more than OPT.
For one empty column and many incident rows, OPT can buy just that
column's end. Reading all the rows would lose the competitive guarantee.
The [online variant](../bench/vldb/crj/rectangle_proof/reserve.py)
uses the existing reservation schedule with a different anchor rule.
Call the larger side the rows.

```mermaid
flowchart LR
  subgraph Before
    M[Implicit matching] --> P[Probe using first eligible matched anchor]
    P --> R[Run or cell sweep]
  end
  subgraph After
    A[Implicit matching] --> G[Group first reverse hits]
    G --> H[Choose extra probe anchors]
    H --> C{First contacts cover product}
    C -->|yes| S[Sum live weights and identities]
    C -->|no| B[Resume run or cell sweep]
  end
```

Under this orientation the matching opens every incident column. Among
nonempty columns, group by first neighbor $r_t$. Keep up to two
representatives per group for at most three different groups. For
each untouched row $s$, seek a represented non-free $t$ with $r_t\ne s$.
This is a complete existence test. Only one group is disqualified by
its neighbor. In all other groups together the diagonal can remove
at most one column. Consequently no sample candidate implies every
live column gives a direct first reverse hit or a free identity.

For an available unresolved candidate use the usual one-sided probe,
reservation and redemption rule. If that candidate became decided
by a previous probe's later reverse progress, leave the row untouched
and decline the shortcut. Otherwise check the opened rows by first-hit
frequencies and treat untouched rows with no candidate as proved for all
live columns. Empty columns are negative apart from free identities.
On success compute the weighted scalar. On any miss resume ordinary
ordered service with **all** earlier work retained. The previous
disjoint-charge theorem applies to either outcome. In particular the
choice of anchor does not spend a role's first token twice.

If every non-free cell is **positive** and eligible by first contact,
no failed extra probe can advance an anchor. Each chosen candidate
succeeds with its single new event, every remaining row passes the
frequency test, and the shortcut returns the exact answer with at most
$N$ purchases and linear expected work. This claim relies on the
larger-as-rows orientation. The general two-competitive guarantee still
holds in the opposite orientation. Mixed signs can miss this shortcut.

[Finite and scaling checks](../bench/results/crj-rectangle-proof/contact.json)
cover all directed graphs on three vertices, five endpoint layouts,
both closures and all three proof models. Of 15,360 instances,
7,166 were eligible and the remaining 8,194 declined the offline
test. Every eligible optimum agreed across the formula, compressed
cut, ordinary explicit cut, and direct prefix-vector enumeration.
Both online orientations gave 30,720 checked runs. Of these, 13,464
finished by the shortcut. All agreed with independent relational
closure and stayed between OPT and twice OPT even outside the shortcut
domain. Explicitly visited cells fell from 121,920 to 84,032 in this
grid, with unchanged event counts. There is no such equality guarantee.
In the [four-vertex regression](../bench/vldb/crj/rectangle_proof/test_first_cut.py),
changing the anchor increases 16 events to 18 under star with direct
proofs. Both executions return seven.

On the synthetic common exterior with 32,768 sources and 32,768 targets,
the online verifier paid 65,536 events and no explicit cells, also the
exact optimum. Weighted COUNT was 6,442,156,035 on 1,073,741,824 implicit
keys. A 32,768 by four instance paid 32,772, again optimal. The large
key count is a product of endpoint cardinalities. Its graph contains
only 65,536 edges in the balanced case. These are Python event checks.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
python3 -B -m "$proof.contact_checks" | cmp - "$out/contact.json"
```

## Independent native evidence

### Explicit one-round probes and reservations

The [probe checker](../bench/vldb/crj/rectangle_proof/probe_traces.py)
replays the prelude, each extra probe, every redemption, then the
residual pairs in original order. The maximum matching check enumerates
subsets of the smaller non-free shore. In addition to checking closure,
events, decisions and counters, the verifier reconstructs the promised
future arrivals from the offline tapes. Each charged token belongs to
one disjoint pair. The cell immediately before **both** of each pair's
tokens must still be unresolved. The number of charged pairs lower
bounds the explicit meeting optimum. The difference between twice
this lower bound and actual purchases is exactly the number of
outstanding reservations.

The [tiny](../bench/results/crj-rectangle-proof/probes-tiny.json) and
[adversarial](../bench/results/crj-rectangle-proof/probes-adversarial.json)
ledgers together validate 568 traces at native source
`a59e652618d5c136cba9a240fd67489b4be81f95`. Both embedded and HTTP
yield the same receipts, including trace hashes. Counts below are
per surface and summed over batches with independent empty starts.

| Suite | Batches | OPT | Probe | Probe reverse | Reserve | Reserve reverse |
|---|---:|---:|---:|---:|---:|---:|
| Tiny | 15 | 138 | 204 | 204 | 210 | 209 |
| First hits | 56 | 2,600 | 5,040 | 5,040 | 4,464 | 4,464 |

The reservation policy regressed in aggregate on tiny. On the
first-hit suite each orientation made 876 reservations, redeemed
300 and saved 576 events relative to its probe control. This equality
of aggregate savings and outstanding reservations depends on the
observed charge counts. Other choices of probes can change those
counts.

With `$suite` set to the generated `tiny` or `first-hits` workload and
`$name` set to `tiny` or `adversarial` respectively, use a separate
fresh directory per capture.

```sh
for surface in ids http
do
  dir="$private/$name-$surface"
  python3 -B bench/vldb/crj/cover_traces.py "$dir" --reservations \
    --release "$release" --suite "$suite" --store "$store" --mode "$surface"
  python3 -B -m "$proof.probe_traces" "$dir" | cmp - "$out/probes-$name.json"
done
```

### Factor producer

The [producer checker](../bench/vldb/crj/rectangle_proof/producer.py)
takes a test export from source `7cf243358e809e16532a2c502545973e8c91fa2a`.
It validates term IDs, rejects disconnected or correlated patterns,
expands every solution of each arm by joining the triples explicitly,
then compares native entries and masses. It also forms the explicit
multiset product for the scalar reference. The [receipt](../bench/results/crj-rectangle-proof/producer.json)
covers 31 triples and 28 terms. Both factors have two distinct keys
of total weight three. Forward plus and star give seven and nine.
Inverse plus and star give zero and two. These are separate controls
on overlapping endpoint IDs.

```sh
cargo +1.100.0 test --locked -p triplelight-exec --lib \
  weighted_contract::endpoint_weights_reservations_and_refusal -- --nocapture \
  | sed -n 's/^weighted_fixture //p' > "$fixture"
python3 -B -m "$proof.producer" "$fixture" | cmp - "$out/producer.json"
```

### Weighted native covers

An independent [capture](../bench/vldb/crj/rectangle_proof/capture_weighted.py)
and [replay](../bench/vldb/crj/rectangle_proof/weighted_traces.py)
check the weighted memory-snapshot tests at
`3b9d00750b34c5c4973b46b4695c9644b590187f`. The capture emits all
triples using the native snapshot dictionary, then runs four fresh
test processes. The replay expands the fixed-predicate graph patterns,
orders the native IDs, checks every weight and the full bag, then
reconstructs the source-major product **after** any axis swap. It
verifies the forced cover, traversal orientation, all events, verdicts,
and weighted count against the explicit multiset and graph closure.

The [48 records](../bench/results/crj-rectangle-proof/weighted.json)
cross two sweep orders, two cover tie choices, decoded and raw IDs, and
six inputs. The six answers per configuration were 11, 11, 14, 11,
7 and 0. Across both ID modes a row sweep spent 132 events with
forward tie preference and 138 with reverse. The column sweep swapped
these totals. The direct minimum summed to 120 in each case. These
controls include positive closure only. Weighted star is tested for
correct fallback by the native test and separately by the producer
oracle. The active-control traces alone provide no evidence of an
optimized star execution.

Build the query test and its library in one clean target. Use the
reported `query` test executable for `$worker`, its matching
`libtriplelight-*.rlib` for `$library` and the enclosing `debug` profile
directory for `$profile`. The capture builds the tiny standalone ID
exporter with the same Rust toolchain. When replaying historical
sources, run this verifier from the analysis checkout and pass the
corresponding native source tree via `--root`.

```sh
cargo +1.100.0 test --locked --features server,async --test query --no-run
python3 -B -m "$proof.capture_weighted" "$private/weighted" \
  --root "$native" --worker "$worker" --library "$library" --profile "$profile"
python3 -B -m "$proof.weighted_traces" "$private/weighted" | cmp - "$out/weighted.json"
```

The private output path must be new. Digests include native IDs, so
changing graph order or ID assignment can change the receipts even
when the answers are correct. An independently captured second set of
raw files reproduced the same public ledger.

## Live reverse anchors and partial rows

Suppose there are $m$ ordered rows and $n\le m$ columns after transpose.
The [live variant](../bench/vldb/crj/rectangle_proof/reserve.py) keeps
the matching prelude. List the columns whose reverse cursors have yet
to exhaust. For each unmatched row $s$ in order, scan the list from
the beginning. Ignore its free identity and any column that has already
reached $s$. The first other column becomes its probe anchor. Apply
the same reservation rule and retire each exhausted column. Retirement
can also wait for the next scan, provided each retired entry is removed
on first encounter.

If no anchor remains, leave the row unopened. Every cell in it already
has a reverse proof or a free identity. To credit these rows, scan
reverse discoveries **once per column**. Add each unopened matched
row weight times this column weight once. A repeated encounter with
a previously reached vertex cannot create a second credit. Correct
any free diagonal separately. Later progress cannot turn an exhausted
negative into a positive.

**Linear preparation.** Charge each direct skip to the already observed
arrival of $s$ from the corresponding column. Such an arrival pays for
at most one skip because every unmatched row has a single scan. There
is at most one free diagonal and one successful anchor search per row.
There are at most $n$ retirements. Preparation spends at most $2m$
event purchases. The matching buys two per matched row, and each extra
probe has at most two assigned purchases including any later redemption.
This uses expected linear work and space with constant-time dictionary
operations and unit cursor steps.

**Mixed-sign guarantee.** For any first-contact eligible product,
the live rule returns the exact weighted count without enumerating
cells and spends at most $2m$ events. Every opened row is either empty
at its first step or passes the first-contact frequency test against
the columns that were nonempty initially. Every unopened row has the
reverse proof above. With all active signs positive the bound improves
to $m+n$. Each attempted extra succeeds on its first step. These are
upper bounds on the actual purchases, also subject to the independent
$2\,\mathrm{OPT}$ reservation bound. Initial matching and extra charges
cannot justify reading all rows in advance.

### Grouped exceptions

A single failed frequency test used to trigger the ordinary sweep.
[First-neighbor buckets](../bench/vldb/crj/rectangle_proof/contacts.py)
allow a partial result to be used internally, with no externally visible
answer before all exceptions finish.

```mermaid
flowchart LR
  subgraph Before
    A[One row misses first-contact test] --> B[Resume complete sweep]
  end
  subgraph After
    F[First reverse arrivals] --> G[First-appearance buckets]
    R[Unopened rows] --> P[Credit reverse proofs once]
    C[Opened nonempty rows] --> G
    G --> H[Credit direct and meeting classes]
    G --> E[Visit remaining exceptions]
    E --> S[Resume paired or reserved steps]
    H --> T[Checked weighted total]
    P --> T
    S --> T
  end
```

Preserve first appearance of each reverse label and column order within
its bucket. For an opened nonempty row $s$ with first hit $f_s$, all
columns in buckets $s$ and, where permitted, $f_s$ are positive.
Credit the first bucket as direct and the second only when distinct.
Include the direct singleton $t=f_s$ if outside those classes and
handle any free identity once. Eligible meetings here depend on the
proof model. Every other live column of the row is an **exception**.
Resume service only for these cells in bucket order. The reference
implementation subtracts negative exceptions from the widened live
mass of each row before testing the final product against the count
limit. A large provisional mass can shrink to a representable result.

Let $U$ count cells unresolved with one event per incident endpoint.
After the linear prelude, each row incurs at most two skipped buckets
and two singleton exclusions. Every other inspected member is an
exception. Thus bookkeeping takes expected $O(m+n+U)$ work, separate
from execution of the exceptions. There can be fewer than $U$
explicit visits when reverse progress has certified unopened rows.
The reservation proof allows this order. It charges only newly required
purchases. Explicitly visiting an exception that became known during
the prelude is harmless. A different order can still raise event work.

### Checks and regressions

The [live ledger](../bench/results/crj-rectangle-proof/live.json)
contains 15,360 grid cases and 2,000 seeded asymmetric cases with both
closures, inverse paths in the seeded sample, and all three proof
models. The larger factor is always the logical row axis. Linear
certification succeeded in all 7,166 eligible grid cases and all 647
eligible seeded cases. In the latter sample it also certified five
cases outside the first-contact class. The sampled method missed
31 eligible seeded cases. Each policy's answers agreed with explicit
closure and stayed within the exact cut bounds.

| Family | Sampled explicit | Live explicit | Grouped explicit | Live purchases vs sampled, wins / losses | Grouped purchases vs live, wins / losses |
|---|---:|---:|---:|---:|---:|
| Grid | 41,132 | 41,132 | 14,736 | 0 / 0 | 6 / 12 |
| Seeded | 25,197 | 24,510 | 11,616 | 11 / 12 | 38 / 36 |

The ledger preserves every purchase or explicit-cell regression.
Each record gives the global zero-based case index, OPT, old and new
purchases and old and new explicit-cell counts. Three seeded runs
visited more explicit cells under grouping. The reference live fallback
can exploit exterior-label runs discovered **after** the first event,
whereas grouping fixes its exceptions at the first event. In grid case
4,230 the explicit work falls from nine to five while purchases rise
from 26 to 28. The unchanged optimum is 16.

An all-negative test has 32,768 empty rows and 1,024 columns with
one incoming edge apiece from distinct outside predecessors. The live
rule spent 6,144 purchases, exactly twice the optimum, left 29,696
rows unopened and needed no explicit visits among 33,554,432 cells.

### Replay of native weighted controls

The [independent checker](../bench/vldb/crj/rectangle_proof/contact_traces.py)
expands the small products, reconstructs every original-role event and
checks direct, meeting and singleton incidence. Every implicitly credited
pair must already have a valid proof **before** the residual sweep.
Each explicit exception is replayed in order. Checks also cover the
exact meeting optimum, the disjoint reservation packing, the independent
weighted count, raw ID and decoded results, both physical orientations
and the presence of the grouping index only where needed.

The [sampled receipt](../bench/results/crj-rectangle-proof/contact-native.json)
uses native source `70c0e045`. The earlier `f8f9103d` capture had
identical checked receipts. At `1d9bef9b39bba6e0b33e040b4c4f2b7d94e40cd7`
the [sampled](../bench/results/crj-rectangle-proof/contact-sample.json),
[live](../bench/results/crj-rectangle-proof/contact-live.json) and
[grouped](../bench/results/crj-rectangle-proof/contact-groups.json)
ledgers each cover 28 runs of seven small weighted examples. A separate
capture of all six native processes reproduced the same receipts.
This is a test of the embedded memory snapshot. Its plus-only traces
do not establish HTTP, star, or storage-level performance.

| Policy | Explicit cells | Bulk cells | Purchases | Exact meeting OPT |
|---|---:|---:|---:|---:|
| Sampled | 112 | 24 | 316 | 204 |
| Live | 112 | 24 | 316 | 204 |
| Grouped | 80 | 56 | 316 | 204 |

All three closed the four common-hub executions without explicit pairs.
Across the remaining 24 runs grouping removed 32 explicit visits with
no event saving. These tests have little pressure on the active-column
list. The accompanying synthetic checks exercise exhausted columns,
unopened rows, reverse-only credits and arithmetic refusal.

```sh
python3 -B -m "$proof.live_checks" | cmp - "$out/live.json"
for policy in sample live groups
do
  factor="contact-$policy"
  if [ "$policy" = sample ]
  then
    factor=contact
  fi
  dir="$private/$factor"
  python3 -B -m "$proof.capture_weighted" "$dir" --factor "$factor" \
    --root "$native" --worker "$worker" --library "$library" --profile "$profile"
  python3 -B -m "$proof.contact_traces" "$dir" --policy "$policy" \
    | cmp - "$out/contact-$policy.json"
done
```

The earlier receipt uses `--factor contact` with the corresponding
earlier test executable and `--policy sample`. Logs, graph dumps and
worker artifacts stay in the fresh private output directory.

## Exact offline cuts for products with exceptions

The [sparse oracle](../bench/vldb/crj/rectangle_proof/sparse_cut.py)
computes both an optimal retained prefix vector and the weighted scalar.
It uses the same three private proof models and fixed exterior set as
the online rule. It can handle a few failures of the linear-time
first-contact formula without building a staircase per product cell.

```mermaid
flowchart LR
  subgraph Before
    D[All product cells] --> A[All complete tapes]
    A --> E[Explicit staircases] --> C[Cut]
  end
  subgraph After
    B[First arrivals] --> U[Bucket exceptions]
    U --> H[Limited prefixes]
    H --> J[Exception staircases]
    H --> M[Implications for omitted roles]
    M --> K[One cut on retained levels]
    J --> K
    U --> S[Signed mass corrections]
    K --> V[Optimal prefixes]
  end
```

**Theorem.** Write $N$ for active role count, $U$ for exception
count, $P$ for distinct private tape positions inspected and $J$ for
the number of staircase clauses for exceptions after clipping.
There is an exact cut with at most $3P+2$ vertices and $10P+J$
arcs. Only exceptions need explicit cells. Here $U$ can equal the
product size. This is a bound on representation and probes. It
excludes adjacency construction, set intersections, sorting and flow
time. The online scheduler cannot consult the answer to this cut.

### Sufficient prefixes

Inspect the first token per active role. Empty roles settle all non-free
incidences negatively. Use the grouped exceptions above to list the
remaining unknowns in expected $O(N+U)$ dictionary work after reading
the factors. Call these the hard pairs. Account for their signs by
subtracting the negative mass of each row before the final checked
multiplication. Ordinary live pairs are positive.

In `axis` mode, extend each role until it reaches every hard goal
or exhausts. Let $H$ be the sum of these lengths. This is feasible.
For `packing` and `delete` first get a feasible vector of cost $B$ by
taking paired steps on unresolved hard pairs only, reusing progress
and checking for the allowed proofs. Stop each tape's subsequent
axis scan at the cap below. Set $B=H$ in `axis` mode.

An optimum exists within the scanned lengths except possibly where
an empty opposite role is omitted. Indeed, if a level exceeds its
uncapped stopping point, truncate it there. It still settles all
incident hard pairs alone. Ordinary live pairs with both endpoints
present have a first-contact proof. A lost positive proof against
an omitted opposite role required a distinct direct discovery among
the released tokens. Restore the first token of that opposite role
instead, one per lost proof. Repeat. A cap that stops a scan early
already bounds every solution costing at most $B$.

Omitting an empty role requires **every** opposite role to exhaust
except a possible free equal-ID partner. For each shore facing any
empty roles, continue scans until exhausted or capped, using $B$
as the cap if none is supplied. Stop the entire shore if its exposed
sum exceeds $2B$. Each exposed length is at most $B$, so even deleting
any single role then leaves more than $B$ tokens. No such omission
can occur in an optimum. This handles the only remaining reason to
need extra levels. For `axis` the total satisfies $P\le4H+2$.

### Caps from the sensitivity of a lower bound

Use the earlier marked-role bound on **all** non-free requests.
Let $L$ be the number of marks plus a maximum matching on the
unmarked remainder. We know signs after paired service, even when a
role could not settle a pair alone at its current level. For each
mark choose one witnessing edge. Count both endpoints of every
chosen edge and every matching edge, giving incidence counts $c_i$
with $\sum_i c_i=2L$. Even if mark and witness choose the same edge
for opposite charges, the charged tokens are distinct. At least
$L-c_i$ purchases must occur outside role $i$. Consequently a
feasible vector of cost at most $B$ satisfies

$$
 x_i\le \min(B,B-L+c_i),\qquad P\le2L+N(B-L).
$$

The probe bound follows by applying the cap to the exposed length
of every tape. The `packing` method uses this cap. For `delete`,
remove just role $i$ from demand, keeping the graph, tapes and domain
unchanged. Recompute the lower bound $L_{-i}$ on the remaining
rectangle. The restriction of any feasible allocation is feasible
there. Surviving witnesses and matching edges that avoided $i$
still give disjoint charges. Hence

$$
 x_i\le B-L_{-i}\le B-L+c_i .
$$

All deletion bounds together take expected $O(N+U)$ operations
given the hard signs. For each live role search the opposite live
list until finding two witnesses or reaching the end. A rejected
candidate is a free diagonal, a first direct proof by the opposite
endpoint, or a negative exception. There is at most one diagonal
per row, at most one such direct rejection per opposite role, and
at most $U$ negative exceptions per orientation. Record which roles
have a sole witness at each opposite endpoint. Deleting $i$ removes
its own mark if present and loses precisely the opposite marks for
which it was the sole witness. Adjust the unmarked sizes accordingly.
Their smaller size gives the residual matching except for equal-ID
singletons under star. When a side shrinks to one there were at
most two old entries, and when it grows to one the new identity is
known. This gives constant work per deletion after the searches.

### Exact implications

Use ordinary prefix closure and the
[staircase cut](crj-theory.md). In each scanned hard pair keep
direct or exhaust thresholds and admissible meetings. Replace any
unreached axis by a threshold one beyond its exposed length, which
is always false in the network. A completed direct prefix dominates
any later meeting on that axis. A clipped axis cannot go farther in
a cost-$B$ solution. Use $B+1$ as the prohibitive capacity.

For ordinary cells, being present means purchasing the first token.
With both live roles present, their proof is automatic. It remains
to constrain solutions that omit a partner.

* A direct discovery of live $t$ at depth $d$ requires
  $F_s\ge d$ or $R_t\ge1$. Include the symmetric rule. Omit all
  free identities. Hard staircases already entail these clauses.
* An unfinished tape cannot settle a pair alone unless it has
  reached its partner. Force the first token at every partner
  missed by any unfinished incident tape. For each partner count
  direct discoveries across unfinished tapes. Compare with the
  number of such tapes minus any free diagonal. Finished tapes
  cannot have missed a reachable target.
* For every empty opposite role require its first token or the
  full prefix at each incident counterpart. A missing full level
  is false. Encode the empty roles' first-token requirements by
  shared prefix and suffix implication chains, linking each
  counterpart to at most two ranges to exclude any star diagonal.

These implications are necessary, and sufficient by considering
omission on either side. A forward threshold is selected on the
sink side and a reverse threshold on the source side. In that
convention an OR is a prohibitive forward-to-reverse arc. Keep
only first, complete and clause thresholds, dropping redundant
direct clauses when a partner is forced. Rounding down to the last
retained level preserves feasibility. Price the difference from
the preceding level. There are at most $P$ level nodes and $2N$
range nodes besides source and sink. Unary and chain arcs need
at most $2P$, forced and direct rules at most
$N+P$, range interiors and links at most $6N$, and hard pairs $J$.
The bound follows since $N\le P$.

### Independent finite checks and large products

The [sparse ledger](../bench/results/crj-rectangle-proof/sparse.json)
uses the same 15,360 grid and 2,000 seeded cases as the live ledger.
[Checks](../bench/vldb/crj/rectangle_proof/sparse_checks.py) compare
each vector against every explicit staircase, the scalar against
independent relational closure and the cost against the full Cartesian
cut. A second solver rules out a cheaper vector **without using flow or
clauses**. It branches on a currently unresolved cell, raising each
endpoint just enough for a candidate witness. Every improvement must
dominate at least one branch. Prune branches already at the claimed
cost. This covered every finite case in 157,085 search nodes total,
with 10,376 in the largest tree. All four oracle variants agreed.

| Cases | Axis reads | Packing reads | Deletion reads | Deletion arcs at unit levels | Deletion arcs at retained levels |
|---|---:|---:|---:|---:|---:|
| Grid | 144,982 | 139,678 | 138,798 | 319,162 | 205,292 |
| Seeded | 111,945 | 108,040 | 107,617 | 269,368 | 121,575 |

Deletion used fewer reads in 3,628 cases than axis probing and in
989 cases than packing. No read increase occurred here. Arc count
can rise as cuts clip more options. The ledger retains all 22
increases from axis to packing and both increases from packing to
deletion. Each record gives the global zero-based case index, then
the three read counts and the three arc counts in that order. Grid
case 1,892 falls from 16 reads to 12 while arcs rise from 19 to 23.

For larger synthetic tests use positive closure, unit masses,
unrestricted meetings and $n=32{,}768$ distinct keys on each side.
Each row below describes **1,073,741,824 potential cells**. An event
is a private BFS step. The last two columns give offline probing with
deletion caps and the directed arcs of its final cut. The grouped
online control is the independent reference implementation.

| Shape | Exceptions | True cells | OPT | Online | Reads | Arcs |
|---|---:|---:|---:|---:|---:|---:|
| Outlier | 32,767 | 1,073,741,824 | 98,303 | 131,070 | 131,070 | 294,907 |
| Detour | 32,768 | 1,073,741,824 | 65,538 | 65,540 | 196,612 | 491,521 |
| Negative | 32,768 | 1,073,709,056 | 65,538 | 65,540 | 229,378 | 557,054 |
| Overlap | 1 | 1,073,741,823 | 131,069 | 196,604 | 196,604 | 196,609 |

Here are independent proofs for $n\ge2$. Start with $n-1$ ordinary
sources entering a hub $h$ and $n$ ordinary targets leaving it.
The hub has the smallest ID. All roles in the ordinary product are
marked, giving $2n-1$ disjoint charges using only ordinary roles.
One first token at each attains them.

* **Outlier.** Add one source with direct edges to all targets.
  Each such edge must be seen in at least one direction. There
  is no interior meeting, and the edge tokens are distinct from
  ordinary charges. Reverse lists reach the hub first and outlier
  second. Take all ordinary first tokens and all second reverse
  tokens, attaining $3n-1$.
* **Detour.** Add $s\to x\to h$ through a new vertex. Three
  forward steps at $s$ suffice in addition to the ordinary tokens.
  A shorter prefix requires each reverse tape to reach $x$ or $s$
  after its first hit and list end. This costs at least $3n$
  reverse steps, giving the lower bound $2n+2$.
* **Negative.** Add $s\to x$ with $x$ a separate sink. Either the
  new source exhausts in three events, or all target tapes must
  exhaust at $2n+1$ each. The optimum is $2n+2$.
* **Overlap.** Remove one ordinary target and include $h$ on both
  shores. The negative $(h,h)$ requires exhaustion in one direction
  at cost $2n-1$. All $2(n-1)$ peripheral marks remain necessary,
  and the corresponding first events suffice. Hence the optimum
  is $4n-3$. With direct proofs alone the optimum is
  $n^2+2n-2$. Each peripheral pair needs its own direct discovery.
  A matching forces at least $n-1$ peripheral tapes to pay a hub
  hit and list end before such a discovery. Exhausting the hub
  forward and scanning every peripheral forward tape through the
  last target attains the bound.

At $n=128$ the detour required 33,411 axis reads, 900 with packing
and 772 with deletion. The corresponding negative case needed
33,026, 1,025 and 898. We did not expand these two quadratic axis
controls at $n=32{,}768$. An early unit-level run on the large
overlap was manually interrupted inside blocking flow. The ledger
labels that pilot separately. Only $n=8,128$ have completed
unit-level comparisons for all four shapes. The billion-cell tests
give exact logical work counts on small graphs. They do not measure
billion-triple execution or establish a latency or memory advantage.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/rectangle_proof -t .
python3 -B -m bench.vldb.crj.rectangle_proof.sparse_checks \
    | cmp - bench/results/crj-rectangle-proof/sparse.json
```

## Pricing the paired prefixes before invoking flow

A useful alternative to filling every capped tape is to certify an
explicit feasible allocation at the **paired frontier**. The
[price solver](../bench/vldb/crj/rectangle_proof/sparse_price.py)
first reads one event at every active role and runs ordinary paired
steps over the exceptions. Its work $B$ is a feasible upper bound.
The charges below can certify a smaller optimum directly. On a gap
the solver resumes the deletion-capped oracle, retaining all probes.
A gap never substitutes an approximate answer for an exact one.

```mermaid
flowchart LR
  subgraph Before
    A[Paired prefixes] --> B[Probe to deletion caps] --> C[Minimum cut]
  end
  subgraph After
    D[Paired prefixes] --> E[Trimmed feasible vector]
    D --> F[Disjoint charges and omission costs]
    F --> G{Equal costs}
    E --> G
    G -->|yes| T[Exact work and proof vector]
    G -->|no| H[Check whole-shore alternatives]
    H -->|tight| T
    H -->|gap| R[Resume capped cut]
    R --> T
  end
```

### Feasible trimming

Start again from the known first tokens, without buying another copy.
For each hard pair, choose an exposed staircase point with least extra
cost, resolving ties lexicographically, and extend the logical vector
to include it. The paired snapshot contains at least one such point.
For every active role test whether all its opposite prefixes already
settle their incident requests without it. This is the earlier
unfinished-tape test applied at the new levels. Drop the entire
droppable subset on one side, or one free equal-ID pair under star,
whichever saves most. No loss of proof is possible since no non-free
cell loses both endpoints and every dropped endpoint had an opposite
proof. This is a feasible upper bound. The local choices can be
suboptimal.

### Extra charges for direct discoveries and exhaustion

Start with the mark and residual matching bound $L$. Prefer mark
witnesses outside the exception set, breaking ties in favor of
opposites with no negative hard incidences. Each marked charge has
two possible paying roles. Count an incidence at **both**, even
when two reciprocal marks choose the same pair. Do the same for
residual matching charges.

If a positive hard pair has no useful meeting, its direct discovery
in one direction is mandatory. This is established either by the
direct model or by exposing both direct hits and finding no meeting
strictly earlier in both coordinates. Skip any pair chosen as a
mark witness. Each remaining such pair gives one fresh token, since
the event names both the private root and the opposite goal and
cannot be a first contact. Let $D$ count these extra charges and
include their two incidences as well.

For each role $i$ let $z_i$ lower-bound its full length. If complete,
use its actual length. Otherwise at least one further event is due.
Also count the $r$ distinct vertices in the union of observed arrivals
and non-free positive opposite goals. A complete tape needs at least
$r$ discoveries and one list end per vertex in the union enlarged
with its seed. Thus use the maximum of the current length plus one
and $2r$ plus one if the seed is outside the union. The union size
uses the number of positive incidences plus observed distinct arrivals
outside those incidences. No dense positive matrix is constructed.

At a full role at least $w_i=\max(0,z_i-c_i)$ further tokens are
available, where $c_i$ counts the above incidences. Assign nonnegative
prices to negative cells so that their sum at each role is at most
$w_i$. The implementation greedily spends the smaller residual budget
on each negative hard pair. It also pairs available empty roles,
whose capacity is at most one, with available non-free counterparts
in a linear scan. Leaving a possible sale unused only weakens the
bound. Every negative needs a full endpoint. Assign each price to
one such endpoint. The capacities prove

$$
 \mathrm{OPT}\ge L+D+\sum_{e\ \mathrm{negative}}\mathrm{price}(e).
$$

This last step is ordinary fractional matching weak duality.
The extra information here is the capacity left after accounting
for every possible collision with a marked or direct token.

### An independent omission bound

Write $a_i$ for the count of positive incident requests where the
opposite first event does not already reach $i$. If $i$ is omitted,
each such request requires a later direct arrival. These are
distinct across all omitted roles. At most one arrival per role
can be used for its mark. For each negative hard pair incident
to $i$ whose opposite has **no other negative hard pair**, also
charge that opposite's final list end if $i$ is omitted. Both
endpoints of a hard negative are live. Such an end is strictly
later than the first token, unique to the assigned omission,
and never an arrival. Write $h_i$ for the sum of these end charges
and $\max(0,a_i-1)$. Use zero for an empty role.

If an allocation omits $y$ out of $N$ roles it therefore costs at
least $L$ plus the $y$ smallest $h_i$. Independently, the paired
frontier took $(B-N)/2$ paired steps after its initial purchases.
Immediately before each such step the request was still unresolved.
Any feasible allocation must contain at least one of those two
next tokens. The pairs are disjoint and use no first token.
Every non-omitted role also needs its own first token. Thus, sorting
the $h_i$ in increasing order, a second lower bound is

$$
 \min_{0\le y\le N}
 \max\left\{L+\sum_{i=1}^y h_i,\quad
             N-y+(B-N)/2\right\}.
$$

Compute the penalties from opposite first-label frequencies, free
diagonals and the negative exception lists. Their values are
bounded by $N$, so a histogram suffices. Take the maximum of
the independent lower bounds. Their charged sets can overlap.

### Whole-shore alternatives

If the bounds still leave a gap, write $Z_F,Z_R$ for the two
shore sums of $z_i$, and $d_i$ for the sum of $z_j$ over negative
neighbors of $i$. Either all forward roles exhaust, all reverse
roles exhaust, or each side has a non-full role. In the last
case the two negative neighborhoods must exhaust on opposite
shores. Hence another independent bound is

$$
 \min\left\{Z_F,Z_R,
   \min_{s\in F}d_s+\min_{t\in R}d_t\right\}.
$$

When a shore sum attains this bound and is at least as good as
the previous lower bounds, check whether every tape on that shore
really ends at $z_i$. Respect every deletion cap. Exact exhaustion
exhibits a vector attaining the bound. Failure leaves the probes
available to the final cut. Negative degrees and incident masses
are obtained from hard negatives and totals over empty roles with
free identities excluded.

After reading the factors and building the paired staircases, these
checks require expected $O(N+P+U+J)$ dictionary and integer operations.
This cost can be wasted when the bounds leave a gap. A tight lower
bound alone neither answers the count nor supplies an optimal vector.

### Coverage and ablations

The [finite checks](../bench/vldb/crj/rectangle_proof/price_checks.py)
compare the returned vector with all explicit staircases, the scalar
with relational closure, and the interval and final optimum with
both the full Cartesian cut and the deletion control. The extended
sample adds 10,000 seeded cases with missing predicates, absent IDs,
empty factors and self-loops. All 27,360 results agree.

| Cases | Mark and matching tight | Add direct | Add exhaustion | Max with omissions | Add whole shore | Upper tight | No cut |
|---|---:|---:|---:|---:|---:|---:|---:|
| Grid | 6,254 | 6,428 | 9,755 | 9,788 | 9,830 | 14,737 | 9,754 |
| Seeded | 468 | 472 | 783 | 797 | 831 | 1,418 | 820 |
| Extended | 5,593 | 5,594 | 6,831 | 6,836 | 6,956 | 8,539 | 6,893 |

Greedy vectors alone were optimal in 3,624 cases. Dropping roles
raised this to 24,004. Whole-shore checks added another 690.
Across the finite corpus the price solver reduced probes from
715,873 to 682,076 and cut arcs from 802,617 to 514,266, with
no increase observed on either metric. It avoided flow in
17,467 cases overall but only 4,178 of the 12,896 cases containing
exceptions. The [ledger](../bench/results/crj-rectangle-proof/prices.json)
retains all 9,893 gaps as family, zero-based local case number,
lower bound, exact cost and upper bound. The solver still completed
every one. This workload gives no basis for claiming that most
general products with exceptions skip the cut.

### Synthetic cost controls

The [fixture definitions](../bench/vldb/crj/rectangle_proof/price_shapes.py)
use sorted integer IDs and independent cost and weighted-count
formulas. In addition to hubs and the preceding four shapes, two
examples check the negative arguments.

* **Interleaved.** All $n=32{,}768$ sources point to a common hub.
  Every target except seven is reached from it. At zero-based target
  positions $4096j$ for $j=1,\ldots,7$, replace that edge by one from
  a new private predecessor. The ordinary marks cost $2n-7$ and the
  exceptional reverse exhaustions cost 21. Failing to exhaust any
  of the seven requires every forward tape to exhaust. The optimum
  is 65,550. There are 229,376 exceptions and 1,073,512,448 positives.
* **Blocks.** There are 16 sources at each of three disjoint hubs.
  Eight six-target blocks have labels $2,1,2,0,2,3,1,3$ where zero
  means no incoming edge. Forward exhaustions cost 27, 39 or 27
  according to hub. Nonempty reverse exhaustions cost 35. The whole
  shores cost 1,488 and 1,476. The two least negative-neighborhood
  sums are 846 and 864. Together they exceed 1,476, so all reverse
  tapes give the optimum. With the fixture weights the scalar is
  7,753 over 672 true cells. There are 1,344 exceptions.

The [solver benchmark](../bench/vldb/crj/rectangle_proof/price_profile.py)
launches a fresh Python process per trial. It rotates the starting
method across four rounds and two orientations, reversing the path
when swapping factors. It times the solver after graph construction
and garbage collection. Peak RSS includes construction and interpreter
state. The [344 raw trials](../bench/results/crj-rectangle-proof/price-profile.jsonl)
record CPU and wall time, high-water memory, status, counts, probes,
cut size and module hashes. All answers and costs matched the
independent formulas. Each of the 18 shapes in both orientations
closed without flow. The table gives canonical orientation medians.
The baseline is the exact deletion-capped solver.

| Shape | Baseline probes | Price probes | Baseline CPU ms | Price CPU ms | Baseline peak MiB | Price peak MiB |
|---|---:|---:|---:|---:|---:|---:|
| Negative 32,768 | 229,378 | 65,540 | 1,275.8 | 549.5 | 399.1 | 248.6 |
| Overlap 32,768 | 196,604 | 196,604 | 748.0 | 444.6 | 305.9 | 242.2 |
| Outlier 32,768 | 131,070 | 131,070 | 986.6 | 571.3 | 333.1 | 259.5 |
| Detour 32,768 | 196,612 | 65,540 | 1,269.6 | 555.8 | 362.6 | 252.2 |
| Interleaved | 1,212,430 | 65,564 | 8,379.0 | 1,510.2 | 1,183.1 | 399.7 |
| Blocks | 2,964 | 2,848 | 58.6 | 6.1 | 27.9 | 26.7 |

The price solver used less CPU in 142 of 144 paired trials, less
wall time in 141 and lower peak RSS in 118 with two RSS ties.
Median peak RSS rose on five panels. CPU losses occurred on reversed
`tall` and canonical `wide` in round 2, with zero-based numbering.
On inputs eligible for the earlier first-contact formula, that
specialized scalar-and-cost method won 54 of 56 CPU pairs against
pricing. It does not reconstruct optimal prefix vectors. The
[sequential development pilot](../bench/results/crj-rectangle-proof/price-pilot.txt)
also contains a small outlier regression. Its rounded CPU seconds
and cumulative process peak use a different protocol and are
excluded from the panel estimates.

These short offline Python trials ran at low priority on a shared
arm64 Darwin host, without CPU pinning or machine isolation.
They characterize these synthetic solver inputs. They say nothing
about HTTP, embedded Rust, cold I/O or actual store latency. The
shapes were used during development, so the timings should be read
as mechanism checks with no held-out generalization claim.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
python3 -B -m "$proof.price_checks" | cmp - "$out/prices.json"
python3 -B -m "$proof.price_checks" --profile "$out/price-profile.jsonl"
nice -n 12 python3 -B -m "$proof.price_profile" --rounds 4 > price.local.jsonl
python3 -B -m "$proof.price_checks" --profile price.local.jsonl
```

## Retiring exhausted exceptions

The [retirement reference](../bench/vldb/crj/rectangle_proof/retirement.py)
keeps the initial live-anchor prelude and the grouped exception
order. Consider a successful execution with the roster available.
An explicit visit can end with either or both roles exhausted.

```mermaid
flowchart LR
  subgraph Before
    L[First-label buckets] --> X[Visit immutable exceptions]
    X --> P[Check for a cached sign]
  end
  subgraph After
    G[Surviving buckets] --> V[Visit remaining exception]
    V --> C[Exhausted column]
    C --> U[Unlink for later rows]
    U --> A[Credit future opened hits]
    V --> R[Exhausted row]
    R --> S[Replace whole row from arrivals]
    V --> B[Neither exhausted]
    B --> G
  end
```

* When the column exhausts, remove it from all future groups,
  including any singleton lookup. For every distinct demanded
  source reached by that reverse cursor, credit the column's weight
  to the corresponding **later opened** row. Exclude any free
  diagonal. Untouched rows have already been settled in reverse.
  Deferring removal until the current row ends is equivalent,
  because each column occurs once per row.
* When the row exhausts, discard all its provisional mass, including
  previous column credits. Replace it with the sum of demanded
  target weights reached by that forward cursor. Stop this row.
  This replacement also applies when the same visit retired a column.
* Add free active star identities separately. Check the final
  weighted arithmetic before exposing an answer. The reference
  uses an exact wide mass during provisional additions. Budget or
  overflow failure returns no scalar.

**Proof of equivalence.** A complete tape gives the exact sign of
every incident non-free pair by direct discovery or exhaustion.
Every removed visit would thus have purchased nothing, including
no reservation redemption. Induction in the original group order
preserves the entire ordered sequence of private deliveries. A
removed column has one sign per future row, with each new positive
credited once from its distinct arrival. All negative contributions
are zero. Full-row replacement supersedes every earlier credit
to that row. Consequently the same weighted answer and competitive
purchase bound hold. Fewer explicit visits do not imply fewer edges.

### A sharp bound on negative visits

Let $m,n$ be the logical factor sizes, $E$ the number of delivered
events and $U^+$ the number of **positive** first-contact exceptions.
Each explicit negative requires at least one full endpoint, so its
row or column cannot occur in any later explicit visit. In the
bipartite graph of explicit negative visits, the earliest edge in
a cycle would have both endpoints still needed later. This is
impossible. Hence the graph is a forest. The number of explicit
visits is at most

$$
 U^++\max(0,m+n-1).
$$

A live bucket iterator encounters at most two excluded classes per
row, plus at most two excluded singletons. Removing entries and
empty classes is constant work per deletion with linked rosters.
Every closed tape is scanned for distinct arrivals at most once for
retirement. Thus expected bookkeeping is $O(m+n+E+U^+)$ besides
the cost of the traversals and proof tests themselves. The early
roster refusal path has no such bound.

**Sharp family.** Use $n$ sources and $n$ targets with $2n$ private
disjoint chains, directed out of each source and into each target.
The first source and last target chains each have $n$ edges. All
others have one. Every pair is negative. All first events are
distinct arrivals, so the unretired sweep visits $n^2$ exceptions.
The first row uses two more rounds at each of the first $n-1$
columns, exhausting them. Its final two rounds exhaust the row.
The last column then consumes two rounds per remaining row.
Both endpoints finish on the final visit. Thus $2n-1$ visits
suffice. All $10n-4$ events are still purchased. A negative
rectangle requires all of at least one shore to exhaust, so the
optimum is $5n-2$. The forest and competitive bounds are tight
on the same instance.

**Positive obstruction.** Instead use paths
$s_i\to A\to H\to B\to t_j$ with the three interior vertices shared
by every pair. All first contacts miss. At $n\ge2$ no role exhausts.
The first pair reaches $H$ on both sides after three events each.
Later pairs advance through the opposite first label at depth five.
In row $i$, up to $i-2$ earlier columns already see $A$. For $i>1$
column $i-1$ advances to $A$ as the row reaches $H$. Column $i$
then agrees at $H$. If present, column $i+1$ advances to $H$ as
the row reaches $B$. Every later column has $B$ already. The
last role in each orientation ends at depth three and every other
role at depth five. Work is $10n-4$ with **all $n^2$ visits**.
Each diagonal pair needs at least six total events, since a direct
hit needs at least seven and any meeting spans four edges with at
least two list ends. Buying every role through $H$ attains $6n$.
This separates positive and negative visits at equal event counts.

### Retirement checks

The [reference ledger](../bench/results/crj-rectangle-proof/retire.json)
compares both orders with independent relational closure. Each new
explicit stream is an ordered subsequence of the original, with
the same signs. The checks compare every private delivery by role,
root, value and exhaustion, including repeated end markers. They
also test the stronger per-edge assertion about later visits,
both closures, orientation changes, missing IDs, checked overflow
and budget refusal.

| Family | Cases | Grouped visits | Retired visits | Explicit negatives | Cases saving visits |
|---|---:|---:|---:|---:|---:|
| Grid | 15,360 | 14,736 | 13,170 | 5,010 | 1,320 |
| Seeded | 2,000 | 11,616 | 10,556 | 915 | 342 |
| Extended | 10,000 | 31,705 | 28,475 | 2,341 | 793 |

All 313,311 events agreed. The 36 larger synthetic controls used the
same count formulas as pricing. Interleaved dropped from 229,376
visits to seven in each direction. At $n=32{,}768$ the private
chains used 65,535 visits and 327,676 events for 1,073,741,824
cells. The latter unretired visit count is analytic. Only sizes two
and 128 were run with both methods for the chains and bridge.

At native source `bfaf463ef6dc7391bfb2133a8b10a65e05154656` the
[weighted trace check](../bench/results/crj-rectangle-proof/contact-retire.json)
covered 28 embedded executions. Visits fell from 80 to 72 with the
same 316 events. It verifies that an omitted residual cell has a
proof **at the point of omission**. The
[unit dispatch check](../bench/results/crj-rectangle-proof/retire-units.json)
compares 19 additional injected runs with a separate reconstruction
of their integer graphs, axes, weights, traversal summaries and
roster charges. The unit dispatch carries no answer scalar. The
native asserts check their expected counts, and the reference
computes them separately. Both capture sets reproduced on a second
run. These plus-only checks do not establish HTTP performance or
memory use outside the charged structures.

The two directions of Blocks originally visited 1,344 cells each.
They now visit 80 and 74 at the same 2,744 and 2,544 purchases.
They issue 317 and 282 future credits, of which 293 and 240 are
later superseded by whole-row replacement. A small additional
case checks a prepaid first-direct singleton replaced in exactly
this way. A separate test ensures a positive unopened row does
not receive another credit. On the tested 64-bit build the charged
roster is $516+16m+4n+28g$ bytes for $g$ distinct live labels,
including a per-row ledger. This can cost more than the unretired
group index.

Use the earlier capture setup with the corresponding native checkout
and weighted test worker. The unit command selects the 64-bit
`triplelight-exec` library test executable.

```sh
python3 -B -m "$proof.retire_checks" | cmp - "$out/retire.json"
python3 -B -m "$proof.capture_weighted" "$private/retire" \
    --factor contact-retire --root "$native" --worker "$worker" \
    --profile "$profile" --library "$library"
python3 -B -m "$proof.contact_traces" "$private/retire" --policy retire \
    | cmp - "$out/contact-retire.json"
"$unit" path::crj::rectangle::tests::contact:: --test-threads 1 \
    --nocapture > "$private/unit.log"
python3 -B -m "$proof.retire_units" "$private/unit.log" \
    | cmp - "$out/retire-units.json"
```

## Suppressing positive exceptions without a pair table

The [activation experiment](../bench/vldb/crj/rectangle_proof/activation.py)
targets the positive obstruction above. Use ordinary unrestricted
meeting, the larger endpoint factor as the logical rows and the same
live prelude, group order, reservations and weighted ledger. Write $m$
and $n$ for the two distinct role counts and $E$ for the number of
private events including end markers. Each reached set contains only
vertices reached by **positive-length** walks. The first arrivals
$f_s$ and $r_t$ are fixed through the remainder of the sweep.

```mermaid
flowchart LR
  subgraph Before
    A[Static first-contact groups] --> B[Visit remaining cells]
    B --> C[Retire exhausted roles]
  end
  subgraph After
    D[Preclose exhausted columns] --> G[Global successor]
    G --> L[Local successor for first row label]
    L --> F[Current group and singleton tests]
    F --> P[Visit unknown cell]
    P --> R[Retire or activate new proofs]
    R --> G
  end
```

**Forward tests.** First remove all nonempty columns already exhausted
in the prelude. Their complete projections supply the usual credits to
all opened rows. Unopened rows are still handled separately. When the
next live column is $t$, skip its entire remaining group if $r_t=s$ or
$F_s$ now reaches $r_t$. Otherwise skip $t$ alone if $F_s$ reaches $t$
or $R_t$ reaches $s$. The free star identity is handled separately
even if the same vertex is present in both factors.

**Symmetric test.** Also skip $t$ when $R_t$ now reaches $f_s$.
That arrival makes the whole class of rows with first label $f_s$
positive at this column. Store one fact per distinct arrival, never
one per implied pair. The membership ablation performs the same
logical test one column at a time.

Each skip either credits a reached endpoint, concatenates two
positive-length walks or uses the preexisting identity rule. The
aggregate already tentatively credited every live column, so taking
a positive skip requires no mass updates. A negative explicit
decision still subtracts its column mass. Column closure and full
row replacement are unchanged. The old sweep would have obtained the
same answer at each skip with zero advances. If it would have closed
a column, that closure is already accounted for. A row that is
exhausted during an explicit call is replaced immediately. Induction
on the original order therefore gives the **same ordered events**,
including reservation redemptions. Every surviving visit is in the
original order. This preserves the private event guarantee and also
applies up to an event budget failure.

### Sparse successor bound

Flatten first-label groups into immutable contiguous intervals.
A global deletion occurs when a column retires. A local deletion
at $(a,j)$ occurs when the reverse cursor of column ordinal $j$
reaches a tracked row label $a$. Track labels used by at least
$\theta\ge1$ opened rows. Other labels still use the symmetric test
by membership. There are at most
$P=\min(E,n\lfloor m/\theta\rfloor)$ distinct local facts. A
successful membership skip on an untracked label can be charged at
most $\theta-1$ times per reverse arrival.

For the global deletions maintain maximal contiguous deleted spans.
Each member points to its span, so one dereference gives the next
live ordinal. Merging adjacent spans rewrites the smaller side.
Each rewritten member at least doubles its span and has
$O(\log(n+1))$ rewrites. Initially a local deletion points to the
next ordinal. Starting at the global successor, follow the current
label's local pointers and apply the global successor after each
hop. Compress traversed local pointers to the answer, which can be
the end sentinel. Every bypassed ordinal remains hidden because
deletions only accumulate.

For $Q$ lookups the number of local hops is
$O((P+Q)\log(n+1))$. Fix a lookup returning ordinal $z$. At visited
$j$, let $d$ be the old local pointer distance. If $z-j\ge 2d$,
compression at least doubles that pointer's distance. This can
happen logarithmically often per stored deletion. Otherwise the
next visited ordinal is at least $j+d$, more than halving the
distance remaining to $z$. The other hops never increase this
distance. Hence there are only logarithmically many hops of the
second kind per lookup. This elementary bound needs no assumptions
on the interleaving of local and global deletions.

Every explicit call either consumes a new event or sees a cached
meeting involving neither first label and neither direct endpoint.
Call the latter count $D$. Both roles are live at entry, so a negative
cannot be cached. The call count is at most $E+D$. A skipped group
charges one distinct row arrival or one group named $s$ per row.
A skipped direct singleton charges a distinct arrival or the free
identity. Add at most one terminal lookup per row and the untracked
label charges. Thus $Q=O(m+\theta E+D)$. At fixed threshold the
extra index space is $O(m+n+P)$ and expected bookkeeping work is
$O((m+n+E+D)\log(n+1))$, excluding traversal and ordinary meeting
tests. Hash operations use expected constant time. The reference
does not time these operations.

### Promoting a meeting

Allow at most $k$ promoted vertices. After a positive explicit call
with no direct or first-label explanation and no already shared
promoted vertex, promote the first forward arrival present on the
reverse side, if space remains. This works for a paid call as well
as a cached one. Keep the base global successor and one additional
layer for each nonempty subset of the promoted vertices. A layer
also hides every column whose reverse cursor has reached a vertex
of that subset. For each lookup, use exactly the subset reached by
the current forward cursor. This can change within a row.

Promotion forks existing layers, initializes their local pointers
from the underlying deletion facts and applies the new permanent
hiding rule. Copying arbitrary compressed jumps between incomparable
subsets would be unsafe. Future reverse arrivals update the relevant
layers. A hidden pair has a common witness, so the same induction
applies. If all possible deep meeting vertices belong to a set of
size at most $k$, then $D\le k$. Every cached deep visit must
promote a previously unused vertex, or it would have been skipped.
A paid promotion uses one of these vertices too. This conditional
bound makes no assumption that the first promoted vertex will be
the most useful one.

This version pays for up to $2^k$ layers. Extra space is
$O(m+n+E+2^k(n+P))$ including ordered forward arrival lists. The
work bound with variable parameters is
$O((m+n+\theta E+D+2^k(n+E))\log(n+1)+kQ)$.
The scan to select a promoted vertex runs at most $k$ times.
For an alternative supporting unbounded promotions through a single
assignment per column, see the [witness overlap proof](crj-witness-overlap.md).

### How many witnesses are needed?

The [fixtures](../bench/vldb/crj/rectangle_proof/activation_shapes.py)
all have $n$ sources and $n$ targets with unit weights, directed plus
and all answers true. Counts below price **private BFS events**,
including list ends. All lower bounds use the most permissive
retained meeting model.

* **Delayed.** Use $s_i\to x_i\to H\to t_j$ with private $x_i$.
  Each of $n$ disjoint pairs requires four events. Buying three
  per forward role and one per reverse role attains $4n$. Once
  a row reaches $H$ it can skip the remaining group.
* **Shared.** In the shared bridge above, the forward test alone
  still makes $(n^2+3n-2)/2$ calls. The symmetric test saves the
  $\sum_{i=2}^n(i-2)$ calls to columns already reaching $A$,
  leaving $3n-2$. The membership version still inspects those
  column ordinals. Promoting $H$ saves the $n-1$ cached deep
  meetings and leaves $2n-1$ calls.
* **Barrier.** All sources point to $A$. Use $A\to g\to t_0$ and
  give $g$ another $2n$ private predecessors ordered before $A$.
  Every other $t_j$ has exactly two predecessors $d,A$ in that
  order, where $d$ has no incoming edges. Put $g$ first among
  the successors of $A$. In every row the first column requires
  two paired advances. Its reverse role has still not reached $A$.
  In row one each other column reaches $A$ on its second event,
  while the row hits that target. Those columns now settle every
  subsequent row even though the first column is unresolved at
  the start of each. An immutable skipped prefix per row label can
  never advance past that first column. Membership takes $n^2$
  inspections while sparse jumps take $2n-1$. Work is $8n-2$.
* **Private.** Use $s_i\to x_i\to H\to y_j\to t_j$, all $x_i,y_j$
  private. The same disjoint-pair proof as for Shared gives $6n$.
  No role exhausts. With unique first labels, every direct or
  first-label skip needs a distinct arrival, up to a constant
  factor. Even with both directions indexed this leaves
  $n^2-O(E)$ calls. One promoted $H$ suffices for all deep meetings.
* **Split.** In Private let each $x_i$ point to both $H_0,H_1$ in
  that order. Give the first half of the $y_j$ predecessor $H_0$
  only and the others $H_1$ only. The first pivot on the first
  half cannot skip the second half. There are still
  $n^2/2-O(E)$ calls with one pivot. Two pivots suffice.

**Barrier optimum.** For $n\ge2$ use three events per forward
role, one on the first reverse role and two on every other reverse
role, costing $5n-1$. If all forward prefixes have length at least
three, each omitted two-event reverse proof on $j>0$ requires
*every* forward cursor to reach $t_j$ directly. These are distinct
events beyond depth three and pay for the missing two events. An
omitted first reverse role also requires another direct arrival
at $t_0$. If some forward prefix is shorter than three, then
$R_{t_0}$ must reach $A$ at depth at least $2n+3$, and every other
reverse role needs at least two events. In addition, each source
needs a forward first event or a distinct direct discovery in
$R_{t_1}$ beyond depth two. These disjoint charges total at least
$5n+1$.

**Split optimum.** For even $n\ge8$ use four events per forward
role and three per reverse role, costing $7n$. Suppose $q>0$
forward roles stop before depth four. No such row has reached any
$y_j$, so all reverse roles need at least three events. Every
second-half reverse role must also reach all $q$ corresponding
$x_i$ or their sources. It reaches $H_1$ at depth three, then
uses an end marker and at least $q$ more events. The excess
$(n/2)(1+q)$ pays for all $4q$ possibly missing forward events.
Otherwise all forward roles already have depth four. Each reverse
role shorter than three requires all forward roles to reach its
own $y_j$ or $t_j$ beyond depth four, paying for at least three
missing events each.

### Activation checks

[Run the audit](../bench/vldb/crj/rectangle_proof/activation_checks.py)
from the repository root. It includes all 9,018 meeting cases from
the earlier grid, seeded and extended families. The ledger also
records every increase in ordinal inspections from tracking only
repeated labels instead of all labels, by family and zero-based
case index within that family's meeting stream.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/rectangle_proof -t .
python3 -B -m "$proof.activation_checks" | cmp - "$out/activation.json"
```

All 71,870 ordered events agree with retirement in each ablation.
The [ledger](../bench/results/crj-rectangle-proof/activation.json)
distinguishes explicit calls, ordinal inspections after the
successor, local pointer hops and stored distinct local facts.
These have different costs. A fact can have multiple physical
copies when pivots are enabled.

| Policy | Explicit | Inspections | Hops | Facts | Cached deep |
|---|---:|---:|---:|---:|---:|
| Retire | 11,597 | — | — | — | — |
| Forward tests | 8,989 | 27,545 | 0 | 0 | 282 |
| Membership | 7,860 | 27,545 | 0 | 0 | 282 |
| Repeated labels | 7,860 | 19,604 | 9,601 | 5,298 | 282 |
| All labels | 7,860 | 15,556 | 14,373 | 11,866 | 282 |
| One pivot | 7,742 | 15,269 | 14,066 | 11,866 | 164 |
| Two pivots | 7,668 | 15,083 | 13,876 | 11,866 | 90 |

Restricting the index to repeated labels costs extra inspections
on **2,933** cases. Conversely, the all-label index pays more
pointer hops than the inspections it saves over membership on
these small cases. Many promotions save no visits. The ablation
measures logical operations, with no implication for elapsed time.

The same audit compares every ablation and an independent explicit
minimum cut at $n=2,8,128$. The table below reports **only** the
executed controls at $n=32{,}768$ except duplicate counts. Delayed
also ran with one pivot, and Barrier with one pivot, with identical
events and visits and no promotions. The large optima follow the
formulas above. The audit does not materialize a billion-pair
oracle or run quadratic control sweeps at that scale.

| Family | Policy | OPT | Events | Explicit | Inspections | Hops |
|---|---|---:|---:|---:|---:|---:|
| Shared | All labels | 196,608 | 327,676 | 98,302 | 131,068 | 65,531 |
| Shared | One pivot | 196,608 | 327,676 | 65,535 | 98,301 | 65,531 |
| Delayed | Forward tests | 131,072 | 196,608 | 65,535 | 98,303 | 0 |
| Barrier | All labels | 163,839 | 262,142 | 65,535 | 65,535 | 65,533 |
| Private | One pivot | 196,608 | 327,676 | 131,065 | 131,065 | 0 |
| Split | Two pivots | 229,376 | 393,208 | 163,830 | 163,830 | 0 |

### Native positive-skip replay

At native source `3ebbd05ed0fd5d7949d6c09d6bd1e1ab163ddc91`,
`contact-frontier` implements all-label activation and
`contact-pivot` allows one promoted vertex. Both are plus-only.
The [second checker](../bench/vldb/crj/rectangle_proof/activation_dispatch.py)
expands every ordinal on tiny products, including positions bypassed
by a compressed pointer. It requires a retained proof for each
omission at its original position. It reconstructs distinct reverse
arrival IDs from delivery order and prices the largest accessed ID
per layer. This also checks the implicit reference on 4,164 known,
nonempty plus fixtures in both modes.

The [frontier](../bench/results/crj-rectangle-proof/contact-frontier.json)
and [pivot](../bench/results/crj-rectangle-proof/contact-pivot.json)
captures each contain 28 weighted embedded controls. Four per
policy certified in the prelude. Both modes made 40 explicit
visits, down from 72 with retirement, and both still used 316
events. No promotion occurred. Both made 64 ordinal inspections
and 20 local hops. Each complete private capture reproduced on a
second run with identical checked records.

The [unit receipts](../bench/results/crj-rectangle-proof/activation-units.json)
cover five positive families at sizes 17 and 127 in both sweeps
and modes. The two sizes of Split use the integer grouping rule
$\lfloor2j/n\rfloor$ for zero-based $j$. The earlier even-size
Split optimum formula is not used here. The checker compares
the complete implicit and exhaustive reference streams on these
inputs, then the published aggregate counters from the native unit
tests. Those tests assert the full weighted scalar separately.
They do not emit cell-level native traces. All 40 unit receipts
reproduced on a second run.

| Mode | Cases | Events | Explicit | Ordinal checks | Hops | Promotions |
|---|---:|---:|---:|---:|---:|---:|
| Frontier | 20 | 13,176 | 67,672 | 68,238 | 1,122 | 0 |
| Pivot | 20 | 13,176 | 19,950 | 20,516 | 1,122 | 12 |

At size 127 in row order, visits on Private went from 16,129 to
501, but Split still took 8,375 after promotion. Delayed and Barrier
had equal visits with either policy. The static charge increased
even on the no-promotion cases. On this 64-bit build it is
$512+16m+8g+36l$ bytes with $g$ first-label groups and $l$ live
columns before preclosing. Pivot adds $12l$. Each layer uses a
separate vector of four-byte links indexed by dense arrival ID,
growing to powers of two with a minimum of four entries on first
access. The resulting jump charges ranged from zero to 2,048 bytes
in these unit runs. No growth was denied in the captures. A denied
shortcut still permits individual membership tests, but the local
hop bound above relies on storing the compressed pointers. These
accounting checks do not measure peak process memory or latency.

Use the same capture variables as above, with the newer native
checkout and its corresponding workers.

```sh
for policy in frontier pivot
do
    python3 -B -m "$proof.capture_weighted" "$private/$policy" \
        --factor "contact-$policy" --root "$native" --worker "$worker" \
        --profile "$profile" --library "$library"
    python3 -B -m "$proof.contact_traces" "$private/$policy" \
        --policy "$policy" | cmp - "$out/contact-$policy.json"
done
"$unit" path::crj::rectangle::tests::contact::activation:: --nocapture \
    > "$private/activation.log"
python3 -B -m "$proof.activation_units" "$private/activation.log" \
    | cmp - "$out/activation-units.json"
```

## Suspending opening arrivals and releasing completed rows

A weighted product with $m\ge n$ oriented keys consumes whole
rows in order. After opening, every row search is either unopened,
exhausted after one empty posting, or positioned immediately after
its first arrival. No extra row probe advances that row twice.
The opening can therefore be suspended in one term per row, using
a distinguished zero outside the ID domain for the first two cases.

```mermaid
flowchart LR
  subgraph prior["Before"]
    F[All opening searches] --> L[All earlier row tapes retained]
  end
  subgraph now["Row window"]
    P[Opening searches] --> S[Save one arrival per row]
    S --> M[Resume next row]
    M --> C[Complete and release row]
    C --> M
    R[Column tapes and reservations] --> M
    T[Pending credits] --> M
  end
```

**Suspension invariant.** An unopened row is fully counted by
its reverse proofs. An exhausted empty row has no positive-length
path. Neither needs a new credit when a column retires. For each
other row, restore the cursor at its root with that arrival as
its last key, work one, and a singleton discovery queue. A
self-loop enters the arrival set but still does not trigger a
second expansion. This is exactly the retained state after paying
for the first arrival. No delivery, reservation or frame record
is repeated. Earlier rows cannot be revisited under the order
assumption. Inducting over rows preserves the scalar, explicit
visits, proof tags and tape order whenever both controls complete.
The fixed commitments on column tapes and their prepaid events
stay live.

The extra suspended array costs $8m$ bytes, including its overlap
with the opening. A decline at that allocation keeps the original
searches. A successful freeze bounds simultaneous row discoveries
by the larger of the opening size and the largest individual row,
plus the suspended terms. Column searches, histories and small
retained table capacities remain chargeable. This argument does
not authorize row release for a schedule that later returns to
an earlier row or uses its tape as a shared resource.

### A sharp width threshold on private chains

Each of $n\ge2$ distinct sources reaches a common hub through $d$
private internal vertices, and the hub reaches each of $n$ distinct
targets through $d$ other private vertices. Here $d\ge1$. Use
the same increasing subscript order on both shores and on the
hub's forward and reverse lists. These DAGs have a unique directed
path for every pair. Let $h=2d+1$ be the number of BFS events
from either endpoint to the hub. The matched opening pays one
advance on each role. Linked retirement visits every cell, since
all first labels are private and there are no negative rows. Our
comparison counts events, including every list end.

**Theorem.** The unrestricted meeting optimum for retained ordered
tapes is $(4d+2)n$. The paired schedule has

$$
  W\le 2n+8dn-4d-2\min(d-1,2),
$$

with equality exactly when $n\ge2d-7$. Both controls in each
axis layout have this same event count. As $d$ and $n$ grow in
the equality regime, $W/\mathrm{OPT}$ tends to two. Weighting
a decided cell changes neither price.

**Proof.** Buying all hub prefixes costs $2nh$. To reach a
vertex at distance $a>0$ costs at least $2a-1$ events, since
at least $a$ edge discoveries and $a-1$ intervening list ends
are required. For a meeting on a path of length $2d+2$ these
bounds sum to at least $4d+2$. A direct hit costs at least
$4d+3$. A matching of $n$ pairs has disjoint roles and proves
the lower bound.

Index rows and columns starting at zero. Each cell's final
depths depend only on the incoming depths from the previous
cell of its row and column. The graph and orders are symmetric
under reversal and exchange of shores. In particular the
matched opening leaves each depth one and the residual recurrence
commutes with transposition. The simultaneous pair of advances
is completed before checking proof. Every diagonal cell therefore
starts at two equal depths. Induct on those cells. Once a diagonal
finishes at $(h,h)$, a later off-diagonal cell in its row or
column has one depth at least $h$ and cannot advance its other
depth beyond $h$. Thus both incoming diagonal depths are at most
$h$. Below $h$ the two private chains are disjoint, so the
diagonal finishes at exactly $(h,h)$. The induction starts at
$(1,1)$.

Every off-diagonal paid round consumes exactly one of the
$2n(h-1)$ still-needed advances up to $h$. Each diagonal paid
round consumes two. All of them are eventually consumed. Writing
$\Delta$ for the number of residual diagonal rounds gives

$$
  W=2n+8dn-2\Delta .
$$

The first diagonal contributes $2d$. The next row starts at
depth one against column zero at $h$. Beyond the hub, the first
private predecessor of row one is reached by the column after
three more events. The next along that row is reached after
$n+5$, counting the end of the initial private list and the end
of the hub list. A meeting with the first predecessor requires
row depth $h-2$. Thus the second diagonal contributes zero for
$d=1$, one for $d=2$, and at least two for $d\ge3$. In the last
case exactly two are needed if $n+5\ge2d-2$. If $n+5\le2d-3$,
the second predecessor and row depth $h-4$ are both available
by round $2d-3$ of this off-diagonal cell, so the second diagonal
needs at least three. This already proves strict inequality in
that range.

Suppose now $n\ge2d-7$. Consider row $i\ge2$. Column $i-2$
has seen at most $2d$ further advances after its own diagonal,
from just one intervening cell. Its third private predecessor
on row $i$ would require at least $3n+3+2i\ge3n+7$ advances
after reaching the hub. This includes the full first level of
$n$ arrivals and the second level with an intervening list end
per vertex. An earlier settlement at row depth below $h-4$
would require at least that third predecessor, even if the proof
were direct. Yet the column could then have advanced at most
$2d+(2d-5)=4d-5$ past the hub. For $d\ge5$ this is less than
$3n+7$ by the width assumption. For $d\le4$ the same inequality
follows from $n\ge2$. Hence row $i$ reaches at least $h-4$
before column $i-1$. That column starts exactly at $h$ and
needs at least $i+2\ge4$ more advances for the first private
predecessor of row $i$. The row reaches $h$ by then. All later
diagonals cost zero, establishing the threshold. ∎

### Independent four-way memory and order audit

The [native panel](../bench/results/crj-rectangle-proof/window-units.json)
uses revision `80e7c6b9489fecc583bb8f69dae1396905e3cc5f`. Retire
keeps the axis hash tables and previous rows. Sorted changes
the axes alone. Window suspends and recycles rows alone. Compact
applies both. Source $i$ has weight $1+(i\bmod3)$ and target
$j$ has weight $1+(j\bmod5)$. Both orientations agreed in
all 24 unrestricted tests. The two larger cases have 43,264
distinct pairs and count 257,715.

| $n$ | $d$ | OPT | Events | Retire bytes | Sorted | Window | Compact |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 12 | 2 | 120 | 206 | 17,316 | 13,476 | 15,492 | 11,652 |
| 208 | 9 | 7,904 | 15,352 | 536,452 | 469,892 | 362,724 | 296,164 |
| 208 | 21 | 17,888 | 35,272 | 929,668 | 863,108 | 594,660 | 528,100 |

The [space model](../bench/vldb/crj/rectangle_proof/window_space.py)
predicts every peak from the event sequence on this 64-bit layout.
The axis reservation is $2560+256(m+n)$ with hashes, or
$2560+32(m+n)+128\min(m,n)$ for checked sorted keys. On these
square products every first-label group is distinct. Reserving
$516+48n$ for the linked roster precedes releasing $24n$ bytes
of histogram payload. Each cursor record costs 48 bytes and
each arrival record 16. Each table doubles its record capacity
from four and its four-byte slot count from eight, doubling slots
before the load exceeds three quarters. Count simultaneous old
and new buffers at each growth. Recycling frees directories above
256 slots and keeps smaller capacities. In particular freezing
at 208 rows returns 20,480 bytes after reserving 1,664 for the
suspended keys. These are internal charges, excluding process
memory, allocator overhead and storage.

Use the predicted Compact peak as a second cap for each larger
case. The [replay](../bench/vldb/crj/rectangle_proof/window_units.py)
uses lazy BFS streams and one running digest over opening events
and the interleaved demands, advances and verdicts. Each predicted
growth denial occurs after the last event was metered but before
its new arrival could be stored. No observed cutoff is supplied
to the simulator. The SHA-256 traces and counters agree at all
four completions and twelve refusals under pressure. The failed
attempts preserve just their prefixes, without an answer.

| Depth | Plan | Cap | Last successful peak | Predicted denied total | Event | Finished cells |
|---:|---|---:|---:|---:|---:|---:|
| 9 | Retire | 296,164 | 249,732 | 307,076 | 6,908 | 439 |
| 9 | Sorted | 296,164 | 289,668 | 404,356 | 14,208 | 36,608 |
| 9 | Window | 296,164 | 248,548 | 362,724 | 14,321 | 37,232 |
| 21 | Retire | 528,100 | 470,916 | 536,452 | 15,863 | 416 |
| 21 | Sorted | 528,100 | 502,660 | 732,036 | 30,408 | 31,200 |
| 21 | Window | 528,100 | 365,284 | 594,660 | 30,661 | 31,824 |

A separate sweep checks the theorem at all $1\le d\le20$ and
$2\le n\le2d+3$, including 204 equal and 256 strict cases.
Small native weighted inputs exercise more than positive chains.
[Sorted](../bench/results/crj-rectangle-proof/contact-sorted.json),
[Window](../bench/results/crj-rectangle-proof/contact-window.json)
and [Compact](../bench/results/crj-rectangle-proof/contact-compact.json)
each match the reconstructed RDF bag counts, event and verdict
orders, and individual two-competitive bounds from the exact cut.
Each panel comprises 28 tests, 72 explicit calls and 316 events
against a sum of optima of 204. The windowed plans each restored
50 openings. The four full opening certificates required no
suspension. These checks imply no latency comparison.

Use the weighted setup above with the matching revision. The unit
and query worker SHA-256 values were
`af9caaa8d19962d10832a80d62f4cc6e92ed7d0403dbef64bc30de02aef57bf9`
and `2a5f4c5d816df9a474140b6d6b14097efa76732b7513e199834484f496f5bde3`.
The order flag requires an active frame policy. An initial run
with that flag alone produced no digest.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
TL_CRJ_FRAME=control TL_CRJ_FRAME_ORDER=1 \
    "$unit" path::crj::rectangle::tests::contact::window:: \
    --test-threads 1 --nocapture > "$private/window.log"
python3 -B -m "$proof.window_units" "$private/window.log" \
    | cmp - "$out/window-units.json"
for policy in sorted window compact
do
    python3 -B -m "$proof.capture_weighted" "$private/$policy" \
        --factor "contact-$policy" --root "$native" --worker "$worker" \
        --profile "$profile" --library "$library"
    python3 -B -m "$proof.contact_traces" "$private/$policy" \
        --policy "$policy" | cmp - "$out/contact-$policy.json"
done
```

[Speculative paired scheduling](crj-paired-guard.md) gives a tight
event window for advancing later demands and then resuming the
same order. Its lower-end construction uses the depth-one case of
the private chains above.
