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
