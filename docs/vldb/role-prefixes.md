# What a reachability prefix can keep after grouping RDF terms

A SPARQL join produces repeated endpoint pairs. A second kind of
repetition remains among the distinct terms. Some have exactly the
same outgoing adjacency, others the same incoming adjacency. Can a
single ordered search serve each such group without making an early
proof expensive?

**Result.** Fix the neighbor order and the certificate rule below.
Every feasible allocation of raw search prefixes induces a feasible
allocation on the [two role partitions](role-classes.md) with at
most the same event cost. This holds at every live-event capacity
under arbitrary offline eviction. It also bounds paired online work
by twice the raw retained optimum. The actual paired scheduler can
nevertheless spend almost twice its former work in the same demand
order. The result concerns the logical tapes specified here. A
physical implementation must also pay to construct or find their
entries, detect intersections, enforce the order and return bindings.

```mermaid
flowchart LR
  subgraph before["Before · a forward search per source ID"]
    A[Root s] --> B[Ordered neighbor x]
    B --> C[Record arrival at x]
    B --> D[Enqueue unseen x]
    D --> B
  end
  subgraph after["After · a forward search per source class"]
    E[Class S of s] --> F[Ordered retained ID x]
    F --> G[Record positive arrival at O of x]
    F --> H[Enqueue unseen S of x]
    H --> F
    F --> I[Optional exterior ID x]
  end
  G --> J[Direct target or shared-term witness]
  K[Reverse arrival at S of y] --> J
  L[Overlaps of original IDs] --> J
```

## Problem and precedents

Use the [CRJ event model](../crj-theory.md) on an immutable active
graph and one fixed predicate. Both endpoints are variable slots
already bound. One occurrence of a qualifying pair passes once,
regardless of the number of paths. A demand stream can contain
duplicates and other columns. Keep those columns, multiplicities
and any required order on replay. For an inverse predicate, reverse
arcs and exchange the roles throughout.

[Fan et al., §3](https://www.pure.ed.ac.uk/ws/files/17753436/Fan_Li_ET_AL_2012_Query_Preserving_Graph_Compression.pdf#page=5)
and [modular decomposition, §3.2](https://link.springer.com/article/10.1007/s41019-019-00099-9)
already compress reachability-equivalent vertices.
[Sarıyüce et al., §3.2.2](https://sariyuce.com/papers/sdm13.pdf#page=5)
use one representative traversal for several identical sources
when computing betweenness. The [shared-star design](../unified-radical.md#weighted-positive-reachability-over-the-grammar)
already connects incoming and outgoing classes via shared term IDs.
Our question concerns **every interruption point** of an ordered
search. Can proofs transfer across two distinct role partitions,
including a fixed budget of original meeting IDs and evictions?

Write $S(x)$ for the subject class and $O(x)$ for the object class.
Equal subject classes must have identical ordered successor lists
and equal object classes identical ordered predecessor lists.
Equality of full predicate-tagged fibers suffices with a common
neighbor order. Finer partitions work too. A term absent from the
active graph has empty lists. Keep membership in the active graph
separately.

Settle a star diagonal $(x,x)$ for free on the original term,
returning its active-graph membership. Then a dictionary proof of an
absent predicate settles all remaining requests negatively. For
`+`, two equal seeds alone prove nothing. A positive return to
the seed, including a self-loop, suffices. All remaining searches
serve **positive-length** reachability, even for off-diagonal star
requests. Different SPARQL rules for constants and unbound endpoints
are outside this model.

## Ordered subsequences

A raw forward cursor starts at $s$, visits lists in FIFO order and
enqueues each term on its first discovery except the seed. It pays
one event per neighbor and one per list end, including an empty list.
Repeated arrivals still cost an event. Reverse cursors do the same
on predecessor lists. There is no lookahead, speculative block or
cross-cursor ordering constraint.

For each representative list independently, mark the first ID of
each $S$ class in that list and the first ID of each $O$ class.
Keep their union in the original order, plus the list end. Keeping
the first ID of every joint class $(S,O)$ instead is also sufficient.
Extra entries are allowed in a common fixed subsequence for the
whole class provided it retains all marks. A list with $u$ object classes, $v$ subject classes
and $d$ entries introducing both has $u+v-d$ marks. These are
necessary if a literal subsequence must preserve each role's first
arrival at every cut of that list in isolation. Other representations may infer
arrivals without returning a literal ID.

The forward class cursor starts with $S(s)$ already enqueued and
no positive arrivals. At a retained $x$ it marks $O(x)$ reached and
enqueues $S(x)$ if new. These tests are independent. A repeated
outgoing class can supply a new endpoint, and a repeated endpoint
class can expose new successors. Each queued class expands at most
once. Reverse interchanges $S$ and $O$.

Use one of three rules, fixed throughout a comparison.

* **Direct** accepts discovery of $O(t)$ forward or $S(s)$ backward.
  Either exhausted search also decides the pair, negatively in the
  absence of that arrival.
* **All meetings** adds a proof when a forward positive arrival at
  $j$ and a reverse positive arrival at $i$ have
  $H_{ij}=|\{x:S(x)=i,\ O(x)=j\}|>0$ on active terms. A common
  term exists even if the two reported IDs differ. Every member of
  $j$ has been reached logically and every member of $i$ has a
  positive path to the target. No untouched seed is marked.
  Under a common term order, comparing **retained actual IDs**
  directly is another sufficient rule for transferring raw meetings.
* **First $k$ exterior IDs** adds a proof for an identical actual
  ID in each cursor's first $k$ distinct arrivals outside the
  original union of endpoint IDs. Freeze that union **before**
  removing free pairs or folding classes. Additionally mark in
  every representative list its first $k$ eligible IDs. Use the same
  exclusion set in both directions. A seat holds a term ID, never
  the representative of its class. This adds at most $k$ positions
  per list. Zero seats gives the direct case.

To see soundness of a forward step, every member of an expanded
subject class has the same successors. A positive path to any
member permits that expansion. Expanding the initial class directly
uses the seed itself. From a returned ID, every member of its object
class is a successor of the same term. Thus the two kinds of positive
arrival have the claimed meanings. Concatenating at any common term
then proves a positive path. Completeness follows from the next lemma.

## A prefix survives interruption

**Lemma.** For each raw forward cursor rooted at $s$ there is a map
$\phi_s$ from raw prefix lengths to prefix lengths of the class
cursor rooted at $S(s)$. It starts at zero, increases by zero or one
at each step and ends at the full class length. At every raw cut
all arrived object classes have arrived in the image. The first $k$
eligible distinct IDs, truncated to those already reached, agree
in order under the exterior rule. The reverse statement is symmetric.

**Proof.** Project the raw queue onto outgoing classes. Keep the
first enqueued term of each class and suppress later entries,
including duplicates of an already expanded class. The first
expansion of a class visits its common list in full before any
subsequent expansion of the class. A later expansion cannot discover
a fresh term, either role of a fresh term or a new exterior witness.

At a first expansion keep exactly the marked steps and the end.
Omit a later expansion entirely, including its end. Induct through
the raw steps. A deleted neighbor at a first expansion already has
both roles represented earlier in this list. It cannot first enqueue
a class or first mark an object class. Each retained step therefore
makes exactly the required changes to the projected queue and
arrival set. Deleting duplicate expansions preserves FIFO order,
including when a different member of the initial class is encountered.
The surviving steps form the deterministic class tape for any member
of that root class. Their count through position $i$ is $\phi_s(i)$.

If the first occurrence of an eligible ID is among the first $k$
globally, fewer than $k$ eligible IDs precede it in its list. Any
earlier IDs in that list are distinct and have appeared globally
by then. The occurrence must be retained. Deletion cannot promote
a later ID past these retained ones. This proves the label claim.
On exhaustion every first expansion has ended, so the image is
exhausted as well.

Every raw positive witness transfers. A direct hit transfers to the
endpoint class. Two arrivals at $x$ transfer to $O(x)$ and $S(x)$,
whose intersection contains $x$. A restricted meeting keeps its
actual label. A negative transfers on exhaustion, since soundness
excludes any new false positive. This applies at every prefix pair,
including unequal interruption depths.

**Without an overlap lookup.** Suppose both directions use the
same total order on neighbor IDs. A raw meeting at $z$ uses a
forward list out of $v$ and a reverse list into $u$. Choose the
least ID $x$ in the intersection of those lists. Both raw cuts
have passed $x$ since $x\le z$. It is marked forward. If an earlier
$y$ in this forward list had $S(y)=S(x)$, it too would have an edge
to $u$, contradicting minimality. Likewise an earlier reverse
neighbor with $O(y)=O(x)$ would also be a successor of $v$.
So the same actual ID is marked in both lists. An omitted duplicate
expansion had already delivered this mark. If $x$ is an endpoint,
one of these deliveries suffices directly. Thus storing the retained
IDs and testing for literal intersections suffices to transfer all
unrestricted raw meetings. No overlap table is needed for this rule.
The argument need not preserve exterior eligibility.
The [terminal mask extension](role-masks.md) proves equivalence at
the mapped cuts, covers lists with different orders and prices two
ways to extract the marks on four graph arrays.

## Offline and online costs

**Theorem.** Let $X$ be any feasible vector of raw retained prefix
lengths, with the two roles of the same ID treated separately. Use
$A$ for a root class in one role and define

$$
 Y_A=\max_{v\in A}\phi_v(X_v).
$$

Use zero for an empty group. The class vector serves the same
nonfree demands after mapping each pair to $(S(s),O(t))$. Its
cost is at most $\sum_v X_v$. Consequently

$$
 \mathrm{OPT}_{\rm class}\le\mathrm{OPT}_{\rm raw},\qquad
 W_{\rm paired,class}\le 2\,\mathrm{OPT}_{\rm class}.
$$

**Proof.** Every prefix used by a raw certificate survives by the
lemma. Taking a maximum only extends that prefix. A larger class
prefix keeps the certificate. Each maximum is bounded by the sum
of its raw lengths. Minimize over feasible vectors. The second
inequality uses [paired unit progress](../crj-theory.md#paired-progress-and-exact-cost)
on unresolved class demands. The two optima refer to their own
fixed tapes and corresponding proof rules. The transport argument
is what allows comparison across them.

The exact reduction for this allocation is

$$
 \Delta(X)=\sum_v(X_v-\phi_v(X_v))
   +\sum_A\left(\sum_{v\in A}\phi_v(X_v)-Y_A\right).
$$

An optimum that pays for any deleted event or buys nonzero images
on two roots of one class gives a **strict** decrease. Even without
those savings, an earlier hit on another member of the destination
class can help. When $\Delta(X)>\mathrm{OPT}_{\rm raw}/2$, even the
paired class schedule beats every raw schedule in event count.
With a raw unit price at least $c$, a projected unit
price at most $c'$ and additional fixed cost $B$, a sufficient
break-even condition against an optimal raw event schedule is
$B+2c'(\mathrm{OPT}_{\rm raw}-\Delta(X))<c\,\mathrm{OPT}_{\rm raw}$
for such an optimal $X$. These prices must bound all the work being
compared. A warm cache may preclude a positive per-event I/O lower
bound.

**Unique adjacency positions.** Charge a distinct key
(direction, expanded term, neighbor or end) once over all prefixes.
The image allocation also uses no more distinct keys with expanded
term replaced by its role class. For each class prefix choose a
raw maximizer. Every used class key lifts to one raw key in that
prefix. A raw key determines the class key uniquely, so different
class keys cannot lift to the same raw key. This counts the union
of logical postings under complete reuse. Interleaving deliveries
and evicting postings have separate costs. On each duplicate-free
ordered list, charging the previous-neighbor key or head instead
is a bijective renaming of the returned-neighbor or end keys.

**Eviction.** Fix the request order, keeping repetitions. For each
raw service vector $X^t$ under the
[live-event cap](../crj-eviction.md#comparator-and-physical-meaning)
take the same image $Y^t$. Begin with both empty. It fits the same
cap, and

$$
 \sum_A(Y_A^t-Y_A^{t-1})_+
 \le \sum_v(\phi_v(X_v^t)-\phi_v(X_v^{t-1}))_+
 \le \sum_v(X_v^t-X_v^{t-1})_+.
$$

For each positive increase choose a new maximizer and subtract at
least that root's old image. The lemma gives the second inequality.
Truncate shrinking coordinates before extending others. Thus for
every capacity $h$, $D_h^{\rm class}\le D_h^{\rm raw}$. Empty
preflight requests impose no constraint. They can be dropped from
the service stream since going directly between states costs at most
going through an intermediate state. Never drop a repeated nonfree
request solely because some previous prefix already decided it.

## Keeping bags and counting products

A class verdict suffices for each nonfree pair in the original
stream. Iterate the original rows for an ordered result, bypassing
the class lookup on preflight answers. A class cannot encode equality
of actual IDs.

For independent factors aggregate repetitions at each term into
weights $L_s,R_t$. Sum them into $L'_a,R'_b$ by source and target
class. For positive closure count $L'_aR'_b$ once at each positive
class cell. For star compute

$$
 D_{ab}=\sum_{x:S(x)=a,\ O(x)=b} L_xR_x.
$$

Pay the active diagonal $\sum_{x\ \rm active}L_xR_x$ once. At
positive cells pay only $L'_aR'_b-D_{ab}$ and never request a cell
with zero residual mass. This removes inactive diagonal bindings too.
A support size $H_{ab}$ cannot replace the weighted diagonal. The
formula assumes exact or checked arithmetic and no other dependency
between factors. It follows by partitioning pairs into actual
identities and distinct endpoints before applying the common
positive verdict.

## What can improve and what can get worse

**All edges present.** Take $n$ vertices, all $n^2$ edges including
loops, all positive-length demands and ascending ID order. The
direct raw optimum is $n^2$ because each arrival can answer one
distinct direct demand. With all meetings the raw optimum is $2n-1$.
One entire shore must be live, since two untouched roots cannot
decide their pair. With $m<n$ live opposite roots each root of
the full shore must directly reach all $n-m$ untouched endpoints.
Hence cost at least $n(n-m)+m\ge 2n-1$. If both shores are live the
cost is at least $2n$. Buy the first event of every forward root
and every reverse root except the least target. All demands then have
a direct or common first witness. The class optimum is one in both
models. Paired class work is two.

**Few quotient triples can still require many marks.** Use the
[diagonal quotient](role-classes.md#exact-original-id-lookup) with
$k$ class triples and all $k^2$ role intersections nonempty. Each
forward list contains one object class but all $k$ outgoing classes.
The $k$ lists need $k^2$ retained IDs and $k$ end events. The
reverse charge is identical. The quotient edge count alone is an
invalid price for this traversal.

**Wrong order.** In a two-layer graph let $(s,t)$ be first on both
incident lists of length $m$. Fill them with distinct private peers.
Refine roles to singletons by adding private loops under another
predicate. Reversing both adjacency orders raises the minimum from
one to $m$ because no interior path exists.

**Missing meetings.** Put one common hub first on the two searches
for $(s,t)$ with $s\to h\to t$ and $m$ private leaves behind it
on each side. Keep all classes singleton. Two events suffice with
meetings. With zero seats and only direct discovery, one side must
finish its initial list and take a second hop, costing $m+3$.

**An overlap can still help.** Let the successors of $s$ be
$x,U,z$ and the predecessors of $t$ be $y,V,z$ in that order,
where $U,V$ are disjoint sets of $m$ private terms with self-loops.
The other five terms are distinct. Use only these arcs. Then
$O(x)=O(z)$ and $S(y)=S(z)$. The first forward and reverse arrivals
have a common term $z$ through $H$, giving cost two. Literal
intersection needs both appearances of $z$ at depth $m+2$. Direct
discovery comes later because each private term expands first.
All these arrivals survive the mask. The ratio of the two prices
grows without bound.

**Opposite orders.** Instead use two common twins $e,h$ and the
same private terms. The forward list starts with $e,h$ then $U$.
The reverse starts with $h,e$ then $V$. Use these orders in the
raw and projected models alike. Raw meeting costs three. The forward
mask retains only $e$ of the twins and reverse only $h$. An overlap
still costs two, but the first literal or direct proof costs $m+3$
via expansion of a twin. Equal orders within each class alone
do not imply a shared order across directions.

**Losing an exterior ID.** For $m\ge k\ge1$ order IDs
$e<h<u_1<\cdots<u_m<v_1<\cdots<v_m<s<t$. Put in all edges

$$
 \{s,v_1,\ldots,v_m\}\to\{e,h\}\to\{u_1,\ldots,u_m,t\}
$$

and loops at the $u_i,v_i$. Request $(s,t),(s,e)$. Only $h$ of
the two twins $e,h$ is exterior. The raw first-$k$ optimum is four.
Both roots meet at $h$ on step two, including payment for $(s,e)$.
No direct hit costs less than four and no exterior is earlier.
Clipping each list only on first classes drops $h$. The first
$k$ exterior labels now lie among the $u_i$ forward and $v_i$
backward. A direct answer costs $m+3$ on either side, and the
forward answer covers $(s,e)$. The optimum is unbounded relative
to four. Restoring the local exterior marks restores cost four.

**Online regression with the correct order and rule.** Take $k\ge4$
and order the following disjoint groups from left to right. Every
letter outside a group is a single ID.

$$
 W,\ x,\ C,\ b,\ t,\ D,\ Z,\ a,\ s
 \qquad
 (|W|,|C|,|D|,|Z|)=(k-2,k-3,k-2,k-1).
$$

Use these outgoing lists for the tested predicate and no others.

| Source | Ordered successors |
|---|---|
| $s$ | $x,C,b,t$ |
| $a$ | $W,x,t$ |
| Each member of $D$ | $x,t$ |
| Each member of $Z$ | $b$ |

Add a loop under a second predicate to every term except $x,t$
and an edge from $x$ to $s$ under a third predicate. Thus $x,t$
share an object class and every other role is distinct. Both $x$
and $t$ survive the forward mark rule because their subject classes
differ. There are no interior paths under the tested predicate.

Use demands in order $(s,t),(s,b),(a,t)$. The following pairs give
the two direct thresholds for each demand.

| Pair | Raw | Projected |
|---|---|---|
| $(s,t)$ | $(k,k)$ | $(1,k)$ |
| $(s,b)$ | $(k-1,k)$ | $(k-1,k)$ |
| $(a,t)$ | $(k,k-1)$ | $(k-1,k-1)$ |

The raw paired schedule serves the first pair in $k$ rounds, which
also completes both others. The projected schedule pays one round on
the first pair because $x$ proves $t$. Each of the other pairs then
costs $k-2$ additional rounds. Total work rises from $2k$ to $4k-6$.
The raw minimum is $2k-1$. It must buy $k$ on one root of the first
pair and at least $k-1$ on a disjoint pair. Forward $s$ and reverse
$t$ attain this at lengths $k,k-1$. The projected minimum is $2k-2$
by the two disjoint side pairs and lengths $k-1,k-1$ on those same
roots. Thus the online ratio approaches two even relative to the
old paired schedule, attaining the limiting factor allowed by the
theorem. This example applies under direct and unrestricted meetings.

## Reproduction and limits

Run the deterministic [checks](test_role_prefixes.py) against the
[reference](role_prefixes.py) at the repository root.

```sh
python3 -B -m unittest docs.vldb.test_role_prefixes
```

All 512 directed three-ID graphs include the choice of loops. For
each orientation and each of `+` and `*`, test the full weighted
product with direct or unrestricted meetings. Also test three
two-ID repeated streams with one exterior seat and three repeated
self-demands with two seats. A separate fixed point checks answers.
The [raw cursor](../../bench/vldb/crj/oracle/graph.py) supplies an
event-by-event embedding, and the [cut](../../bench/vldb/crj/oracle/cut.py)
solves each original and grouped instance.

| Check | Result |
|---|---:|
| Batches | 16,384 |
| Weighted products | 4,096 |
| Positions in checked prefix maps including depth zero | 366,336 |
| Minimal deciding corners transported | 112,568 |
| Strict reductions in the optimum | 3,494 |
| Strictly smaller union of keys on the transported raw optimum | 2,054 |
| Online regressions in this tiny panel | 0 |

Replacing overlap tests by literal meetings on the 2,048 weighted
unrestricted batches checks 81,408 prefix positions and 34,048
minimal corners. All transfer. The minimum decreased on 928 batches
and the union of postings on 610.

A separate [dynamic program and calendar](../../bench/vldb/crj/eviction/offline.py)
price the ordered stream $(0,0),(0,1),(1,0),(1,1),(0,1)$ on
these 512 graphs, two path forms, three rules (direct, one exterior
seat, all meetings) and capacities one, two and four. The 9,216
comparisons yield 5,141 equal finite optima, 1,079 strict decreases,
193 newly feasible streams and 2,803 infeasible in both models.

The larger online example at $k=256$ costs 512 versus 1,018 events
despite decreasing the optimum from 511 to 510. The clipped example
at $m=256$ costs 259 versus four with the required marks. These
examples probe changes invisible in the tiny panel. The tests also
cover unknown predicates, absent terms, isolated active terms and
mixed diagonal and off-diagonal weights.

No physical savings follow automatically. Charge the complete roles,
overlap support, eligible-label selection, list order, navigation,
all reads and any batch-specific masks. With no materialized marks,
finding just one retained ID may require decoding many discarded
entries. A benchmark should vary the exposure of early witnesses,
measure failed seeks and preserve both the actual demand order and
the original binding multiplicities.
