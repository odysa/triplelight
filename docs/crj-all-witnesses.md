# Paying for the next undecided reachability pair

The [two-owner index](crj-owner-union.md) can miss a
positive certificate at a third arrival. The
[new index](../bench/vldb/crj/rectangle_proof/witness_join.py)
uses every positive arrival. On either a row sweep or the
[paired two-ended schedule](crj-two-ends.md) it keeps
the same ordered paid events and exact weighted count,
and makes at most $E/2$ explicit calls for $E$ paid events.
An independent dynamic program prices one choice of index
owner per live role. We measure what these guarantees leave
out, including costly secondary lists and complementary
families where even the optimal owner incurs quadratic work.

```mermaid
flowchart LR
  subgraph Before
    A[One or two immutable labels] --> B[Covered groups]
    B --> C[Remaining ranks need a proof check]
  end
  subgraph After
    D[All old positive arrivals] --> H[One group head plus tail postings]
    F[Fresh positive arrivals] --> I[Hide matching heads and scan touched tails]
    H --> I
    I --> J[Reassign covered ranks]
    J --> K[Minimum remaining rank]
    L[Direct hits and free diagonals] --> K
    K --> M[Buy paired events]
    M --> F
  end
```

## Scope and evidence classes

Use independent ordered factors, one entry per distinct term
per side, with positive checked unsigned 64-bit weights.
A cell contributes the product of its endpoints' weights iff
reachable. Paths are existential, so two routes or two proofs
never multiply a cell. The model uses exact integers and fails
on a final count outside the same unsigned range. An
implementation must also protect provisional sums before
subtraction or replacement. It must decline safely if its
arithmetic or memory runs out. The experiment is an in-memory
Python model with an event cap and no fixed byte limit.

Use one fixed predicate, in either direction. A role owns a
persistent sequential BFS with a fresh event at every neighbor
and list end. A seed can first arrive through a positive cycle
but never counts as reached at depth zero. A positive
certificate is an endpoint reached directly, or a common
positive arrival. Exhaustion decides any remaining cell.
The two-ended schedule uses known `+`. The separate row sweep
also handles `*`, an absent predicate and endpoints outside
the active graph. It pays active zero-length identities once
and removes the corresponding equality slots from all
subsequent work, including equality at inactive terms with
zero credit. This is the active-node identity rule of the
two-variable factor product.

Let $N$ be the total distinct role count and $I$ the sum of
positive distinct arrivals across roles. A repeated event
still costs one, so $I\le E$. The same graph term can own a
forward role and a distinct reverse role. There are no
shared clocks, evictions or skipped payments between these
roles. Later sections distinguish three independent quantities.

* The ordinary [prefix cut](crj-rectangle-proof.md) buys
  forward and reverse events to settle all demanded cells.
* The ordered index answers which still-active opposite rank
  should be served next against the paid prefixes.
* An owner comparator pays to maintain the index on those
  very prefixes. It cannot change the first two trajectories.

## A changing hyperedge per old role

A strip pairs one fresh role with an ordered set of older
opposite ranks. Let $U_j$ be the set of all positive
arrivals retained by old role $j$ at strip opening. Treat it
as a hyperedge, including private labels. Start its owner
at the first positive arrival. An empty set has a common
sentinel owner which no fresh tape may expose. At activation
feed the entire existing prefix, then each newly registered
label once. These initial and subsequent registrations are
charged separately.

The [roster](../bench/vldb/crj/rectangle_proof/witness_index.py)
groups ranks by their current owner. Every other incidence
appears in a tail posting list under its own label. Each
unparked rank lives in its owner's indexed binary heap. A
second heap holds one minimum per visible nonempty group.
When a minimum changes, erase its old entry by position and
insert the new one. Arbitrary removals, including interior
ones, are real operations in [both heaps](../bench/vldb/crj/rectangle_proof/witness_heap.py).
Positions are maintained at every displaced slot.

First park free identities and the ranks that already reach
the fresh endpoint. Feed every distinct fresh arrival in
discovery order, including the retained prefix. On arrival
$v$ park any still-placed rank with root $v$. Hide the group
owned by $v$ and scan its **initial** tail list.

* A rank whose owner is already hidden keeps that owner.
* Otherwise change its owner to $v$. Move its old owner to a
  tail position. Move the rank to the new group if placed,
  preserving the parked state otherwise. Defer this new
  tail posting until the next strip. It cannot be needed
  again now, since its new owner stays hidden.

Thus after every exposure all old hyperedges that intersect
the exposed set have a hidden owner. A hidden owner always
proves an intersection. Each rank changes owners at most
once in this phase. Appending a deferred posting to the
appropriate list and tracking the deferred suffix length
is sufficient. A label is exposed only once. A scan removes
the first entry, then either rotates its owner or appends the
retained entry. The initial length is fixed before scanning.

Extract the smallest visible rank, park it and serve its
pair. Its new reverse or forward discoveries are staged until
the strip closes. This is safe because only the served old
rank can acquire new labels, and it never reappears within
the strip. Its arrivals still participate in deciding the
served pair immediately. On closure register the new labels
of survivors, remove exhausted ranks and restore groups and
parked survivors. A retired role need only erase the old
prefix from the index. Its advanced tape remains available
for the exhaustion calculation.

### Direct contacts

The explicit implementation `both` filters every positive
label of an old role against the opposite endpoint keys upon
registration. Accepted postings under a fresh root are popped
once, possibly containing stale ranks. Each old label incurs
at most one filter, one append and one scan. Each strip pays
one lookup, and each genuine fresh arrival pays one lookup in
the opposite root directory. Old direct postings never need
replay because every fresh role starts only one strip.

The `seed` variant instead exposes the fresh root first,
**only on the fresh side**. Thus $U_j$ intersects the new
singleton exactly when that old tape has a positive arrival
at the root. Keep the genuine fresh endpoint lookups. If the
fresh tape later reaches its own root, perform that lookup
and suppress duplicate exposure. A seed on *both* sides
would incorrectly certify a disconnected `+` diagonal.
Every initial tail entry scanned at a synthetic exposure
maps to a distinct old incidence because each fresh root is
unique on its side. This bounds the seed scans by $I$. It
does not guarantee that later scans or owner choices are
unchanged. Both strategies implement precisely the same
direct set.

### Proof of the call bound

Each strip begins with a subtotal equal to the weights of
its active partners, with any excluded identity removed.
An uncovered pair must be tested. Subtract its opposite
weight exactly when false. If the old role exhausts, credit
its future true partners once by positive arrivals and
remove the role. If the fresh role exhausts, replace the
current subtotal by its exact distinct positive partners.
The replacement includes ranks retired during this strip
and excludes earlier retirements. Thus neither replacement
nor advance credit can double count. A nonexhausted strip
with no visible ranks has only certified positives left.
These invariants give the correct bag count by induction.

Each omitted active pair is already positive at that point
of the original rank order. A negative cell removed by prior
retirement is already exhausted. Neither would have changed
the paid tape. By the heap invariant the next explicit pair
has no proof and both roles are live. Hence it buys at least
one paired round. The additional diagonal treatment matters
in the two-ended order. Each of the $r$ matched corners
receives an initial pair of paid events. Charge its one
non-paused call to that pair, even when later strips settle it
before the regular corner. Every speculative call ending in
a pause has bought at least one additional pair because the
guard checks for two available events before entering the
call. These charges are disjoint. Consequently

$$
       2V\le E\le 2\,\mathrm{OPT}_{\rm prefix},
$$

where $V$ counts all explicit calls including paused ones.
For the second inequality use the paired injection. Immediately
before a round the role-prefix pair is undecided. Any feasible
offline prefix vector must extend at least one of those roles,
so the round pays for an as-yet unpurchased event of that
vector. The same reasoning applies to the first matched
events on unopened roles in the known `+` sweep. It does
not justify speculative first events on free identities.

When an endpoint index is omitted, each extra call can be
charged to a distinct genuine direct incidence because that role's
arrival at that opposite root determines one cell. Hence at
most $I$ extra calls suffice under distinct roles. We record
these calls without silently renaming them as index work.

## Exact owner price for growing hyperedges

Fix one old role, its growing sequence of old sets and
the complete strip exposures $S$, including strip prefixes.
Include old ranks present at strip opening even if parked,
claimed or retired during that strip. This freezes the price
independently of the policy. With `seed` include the fresh
root in $S$. Write $s=|U\cap S|$. The number of initial tail
postings scanned for a head $h$ is

$$
 c_h=s-[h\in S].
$$

Summing gives the mandatory excess $\sum (s-1)^+$ plus
one for each nonempty hit missing its initial head. Neither
the first term nor the second controls the number of
physical heap operations on its own.

An offline owner may choose any label $x$ in the updated set
for the next strip. A paid scan can fund one change, otherwise
a change costs one. The initial owner is the first arrival,
including for a dormant role first acquiring a label. The
initial work function is zero there and one elsewhere.
For each nonempty old set the update is

$$
W'(x)=\min_{h\in U}\bigl(W(h)+\max(c_h,[h\ne x])\bigr).
$$

Use zero cost while empty, and discard the final state after
retirement. Let $D$ be the sum of the final minima over
roles, including retired roles. The charge is a comparator
for logical tail visits with free reassignment on a paid
visit. It confers no free physical heap operations. The
[exhaustive audit](../bench/vldb/crj/rectangle_proof/witness_audit.py)
evaluates every ordered pair of old and new choices.

### A cheaper exact evaluator

All nonminimal values are exactly one above the minimum
whenever they exist. To see this, from a winning origin
one can change the destination at extra cost at most one.
Let $K$ be the set of cheapest labels before the strip.
The minimum increment is

$$
 \delta=s-[K\cap S\ne\varnothing].
$$

Indeed a nonwinner can save at most one on scan price,
consuming its disadvantage. If $s=0$, the old winners alone
persist. If $\delta=0$ and $s>0$, the sole hit wins alone.
In all other cases a winning origin pays at least one and
can choose **every** updated destination at the minimum.
Thus $K$ is a singleton or an arrival prefix ending at the
last positive increment. Newly appended labels after a
zero increment need not be inserted in that prefix.

The deterministic owner belongs to $K$ by induction.
Consequently a strip with no outgoing scan on this role has
zero increment. A solitary head hit can still collapse an
old tie. The [sparse evaluator](../bench/vldb/crj/rectangle_proof/witness_cost.py)
records each label's last exposure epoch and each role's
last settled epoch and tie cutoff. At first charge read its
current head, compare the last exposure against the saved
epoch, and ignore an expired tie. If the head already
appeared in the current strip, no discount will be necessary.
For each charged incidence test its ordinal against the
cutoff. At close the billed scans less one are optimal iff
the initial head was absent and an eligible tail hit.
Otherwise the scans equal the optimal increment. Set the
new cutoff at the updated size for positive increments,
or retain just the current owner for a zero increment.
A never-charged role starts with no tie.

Each exposure writes one timestamp. Each tail visit reads
one sparse per-strip charge record and tests an ordinal.
Each first charge creates one record, reads two persistent
role slots and makes one timestamp lookup. Each settlement
checks the initial owner's last exposure, reads the new size
if necessary and writes two persistent slots. The initial
arrays, openings, settlements, lookups, probes, stamp
accesses, size reads and slot writes are included in the
receipt. The minimum value does not require dense membership
queries or a rescan of any role.

### Competitive prices and limitations

Let $C$ count logical scans. A scan exceeding $\delta$ can
cost at most one extra unit and requires a tie. When
$\delta=0$ a nonempty hit ends that tie. Charge the extra
unit to the preceding positive increment that created the
tie. More generally, put one token on a nonsingleton $K$.
A positive increment can pay its own $\delta$ and at most
one new token, using an existing token for any excess.
Starting with zero tokens gives $C\le2D$.

For a fixed history independent of the random draws,
resample uniformly over the whole updated set after each
positive increment. The deterministic rotation on a
zero-increment singleton hit keeps the owner uniform on $K$,
as does retaining it on an empty hit. For $k=|K|$ use potential
$\phi=1-1/k$. Expected excess on a nonempty hit is at most
$\phi$ since a missed winning hit has probability at most
$1-1/k$. If $\delta=0$ on that hit, the next potential is
zero. If $\delta>0$, bound the next potential by
$1-1/d$ for $d\ge1$ the maximum pre-strip role size.
Drop the last potential when a role has no subsequent strip.
Summing yields

$$
 \mathbb E C\le(2-1/d)D.
$$

The adversary must not select the next exposures using the
sampled owner. The schedule has no such dependency, since the
uncovered rank is invariant. A seeded trial measures one
path. Exact rational expectations are independently checked
on the dense audit, and resampling, sampled keys and extra
rank moves are charged in the implementation.

### Sharp prefix example

For $d\ge2$, one target has sorted predecessors
$L_0,\ldots,L_{d-1}$. Row zero points to $d-1$ smaller
terminal dummies then $L_{d-1}$. Row one points to $L_1$.
Row two points to a concealed $L_b$. A spare root outside the
product points to all labels except $L_b$, and a lower dummy
points to $L_0$. All choices have identical vertex degrees.
The [generator](../bench/vldb/crj/rectangle_proof/witness_shapes.py)
fixes the global term order.

The first pivot costs $d$ paired rounds, giving the reverse
role all $d$ labels and initial head $L_0$. The second costs
one round and exposes $L_1$ while the reverse tape pays a
list end. One unit of owner cost is compulsory, and all
labels are now free optima. The last round reveals $L_b$
and the low dummy. The optimal price is one. Without
off-tape information, even with all degrees known, any
deterministic current head can be missed. A uniform choice
of $b$ independently of random bits forces expected cost
at least $2-1/d$. This is a strict finite lower bound.
An arbitrary additive constant would require repeating
independent instances with fresh role states.

The event optimum is $2d+2$. Buy $d$ reverse events, $d$
forward events for row zero and one for each other row.
If the reverse is shorter, row zero needs its direct target
at depth $2d+1$ and both remaining rows still need work.
If the first forward prefix is shorter, the reverse alone
must reach row zero through the last label after all earlier
list ends and the low dummy. This requires at least $2d+2$
events. Otherwise the first two prefixes cost at least
$2d$ and omitting either final row's first event requires at
least two further reverse events.

## Whole-index work and one extra certificate

For `defer`, `lean` (same owner without comparator) and
`sample`, expected auxiliary work on completed jobs is

$$
 O\big((N+I+C)\log(2+N)+E\big).
$$

This uses constant expected time dictionary operations,
word-size keys and weighted arithmetic with explicit range
checks. The reference implementation uses Python integer
operations and measured logical accesses, without claiming
a worst-case hash bound. The indexed heaps provide the
logarithm. In detail,

* The $N$ ranks are activated at most once and retire at most
  once. Registrations plus pending writes cost $O(I)$, as do
  all retirement scans. Each exposure probes one head group
  and one tail list. Resetting the hidden groups costs one
  visit per exposure. Synthetic exposures add at most $N$.
* The $C$ charged postings each require a tail erase, a
  visibility test, then a reappend or an owner rotation.
  Each rotation makes at most one heap removal and insertion
  for a placed rank. The sampled policy can make one extra
  rotation per positive settlement, bounded by $C$. Parking,
  direct suppression and restoration together require
  $O(N+I+V)$ rank operations. Each such operation touches a
  constant number of heaps, including changes at the top.
* Every strip makes at most one unsuccessful minimum query
  and one query per explicit pair. Each corner has at most
  two initial membership scans, once before speculation
  and once when reached by the ordinary front. Resumptions
  between them reuse the prior failed test. The matched
  endpoints are disjoint, so all those scans together cost
  $O(N+I)$. Each paired round makes at most two new
  membership tests. Exhaustion projections visit each
  retained incidence at most twice for weight replacement
  and later-partner credit.
* The resulting index occupies $O(N+I)$ words. It stores
  three rank arrays and two rank flag vectors, at most one
  heap entry per rank plus the group minima, one tail entry
  per nonhead registered incidence, exposure and parking
  scratch, and optional direct postings. The comparator
  adds two persistent slots per role, one timestamp per
  exposed label and one record per touched role in the
  current strip. Sampling stores one key per registered
  incidence. The benchmark additionally retains BFS events
  and some test paths, outside the index storage count.

### Intersections shared across every rank of a list

A large $C$ can be mandatory even with few calls. The `memo`
variant uses a different operation. After a full tail scan
of label $v$ with no deferred suffix and at least two
entries, try the first rank's already-exposed owner $h$.
Accept only if every rank in the list has a positive arrival
at $h$. This uses current head equality or one actual tape
membership probe per rank. Save a single $v\mapsto h$.
Every subsequent insertion in that list must verify that
its role also has $h$ or invalidate the certificate.
Deletions preserve it.

In a later strip, if $h$ was exposed before $v$, every such
initial tail already has a hidden owner. The complete scan
can be skipped without changing **any** owner transition.
The same induction covers chains of saved certificates,
since only strictly earlier exposures can be used. Any label
learned from a newly advanced old tape becomes usable only
on subsequent strips. A previously saved certificate was
valid at opening for all initial tails. A new insertion
can only invalidate it before use. Deferred tails are always
covered by their new owner.

Actual visits $C'$ can then replace $C$ in the whole-index
bound, since a tested blocker costs constant work per
exposure or append and a newly learned one costs at most
one test per actual visit. This uses `memo` without the
online comparator. Skipped lengths are tracked in constant
time. This is a stronger certificate model than the
single-owner comparator. It can outperform that comparator
without violating its lower bound.

### Overlap where even the optimal scan price is quadratic

Take $n\ge3$ rows and columns. In term order place
$H_1,\ldots,H_d$, a special $Z$, two padding sets of length
$L=8+(n-1)(2d+5)$, then $X,Y,S,T$ blocks of size $n$.
Use zero-based indices within the four blocks. Add

* $S_i\to X_i$, $X_i\to Z$, and $Y_i\to T_i$ for every $i$,
* $X_0\to H_d$ and $X_i\to H_j$ for every $i>0$ and all hubs,
* $Z\to Y_0$, and every hub to every $Y_i$ for $i>0$,
* the first padding set to $Z$, and $H_d$ to the second set.

In row order the first pivot takes four rounds to $Z$.
The remaining first-row pivots require $d+2$ rounds each
until the reverse tape reaches $H_d$. Other rows each pay
$d+3$ rounds on column zero to reach $Z$, crossing all hubs.
All other cells are already positive. Padding keeps both
long tapes away from other direct influence.

The event optimum is $P=7+(n-1)(2d+5)$, attained by buying
four events for row zero, three for column zero and the
stated shorter tapes. Any solution costing at most $P$ cannot
cross either padding set. Each row must therefore reach $Z$
for column zero, which must itself reach $Z$ because row zero
cannot reach $Y_0$ before completing its long hub list.
Each later column must reach $H_d$ to meet row zero. Thus
all these prefixes are necessary. Direct substitution gives

$$
 E=2(P-3),\quad V=2n-1,\quad C=D=n+(d-1)(n-1)^2.
$$

On the second row all nonzero columns move from their private
first predecessor to $H_1$. This pays the compulsory first
miss for each, with the remaining one at column zero.
Thereafter $H_2,\ldots,H_d$ receive exactly the same
intersections again, which are all compulsory excess.
The memo learns $H_1$ on each of those lists and pays just
$C'=n+(d-1)(n-1)$.

| $n$ | $d$ | Exact event optimum | Paid events | Logical $D$ | Measured memo scans |
|---:|---:|---:|---:|---:|---:|
| 127 | 4 | 1,645 | 3,284 | 47,755 | 505 |
| 384 | 8 | 8,050 | 16,094 | 1,027,207 | 3,065 |
| 32,768 | 2 | 294,910 | 589,814 | 1,073,709,057 | 65,535 |
| 32,768 | 4 | 425,978 | 851,950 | 3,221,061,635 | 131,069 |

The last two rows measure `memo` only. Independent arithmetic
generates each paid event. The other scan counts come from
the formula, also checked against counted skipped lengths.
The last row has 1,073,741,824 candidate cells and 6,090,683
heap and position accesses. It has far fewer RDF edges.
On the [crossed owner family](crj-owner-union.md) with no
speculative budget, a contrary case at $n=384$ has no
simultaneous hits. The same memo skips nothing, spending
74,048 tail visits and moves for 1,341 calls and 6,394 paid
events, with $D=37,374$. The previous two-owner index can
bundle identical choices. A uniform improvement over it
would be incorrect.

## Frozen comparisons

The panel reuses 51 weighted synthetic cases from the
[owner-union ledger](../bench/results/crj-rectangle-proof/disagreement-panel.jsonl)
and keeps 23 additional controls separate. The main cases
cover 668,556 candidate cells under a quarter guard. Every
arm matches the original weighted result and SHA-256 of the
ordered 85,436 paid events. Fewer explicit calls therefore
mean fewer attempts on already-decided cells. They do not
mean fewer paid events or better latency.

| Plan | Calls | Tail scans | Heap and position accesses |
|---|---:|---:|---:|
| Explicit retained proof checks | 587,896 | 0 | 23,884,413 |
| [Incidence with two promoted labels](../bench/vldb/crj/rectangle_proof/strip_meet.py) | 22,685 | — | — |
| Two-owner union, point price | 16,013 | — | — |
| All labels, fixed first owner | 15,876 | 579,385 | 20,411,606 |
| Rotate immediately and allow rescans | 15,876 | 56,384 | 844,983 |
| Defer transferred tails | 15,876 | 56,070 | 844,983 |
| Uniform resampling, seed 0 | 15,876 | 73,240 | 2,273,680 |
| Memo | 15,876 | 49,776 | 844,983 |
| Expose fresh root | 15,876 | 56,073 | 845,055 |

The explicit arm uses the same two heaps with no label
filtering. The prior incidence arm instead emits light
meetings until repeated labels overflow the bounded
representation. It used 19,554 emissions, 103,314 mask
tests and 14,167 sparse probes, with three overflows.
Its costs and the earlier union's bucket operations are
not measured in heap units. Across supplemental cases
`clustered` at 127 improves from 8,271 union calls to 333,
while `hubs2` ties at 582.

Deferral has $D=53,068$ with 46,004 mandatory excess visits
and 10,066 initial misses. It makes 10,380 rotations, 2,087
interior upper-heap erases and two interior group erases.
The comparator makes 56,070 ordinal tests, 96,790 stamp
reads and 96,790 role-slot writes. The `lean` version omits
this comparator. Sampling increases both moves and scans.
Memo saves 6,294 tail visits while adding 68,053 blocker
lookups and 8,101 membership tests. Count these regressions
before considering any physical use.

### Sparse endpoints can cost more than they remove

With no direct index the moving-owner policy makes 15,879
calls and 79,402 proof membership tests. Both indexes save
three calls and 20,307 such tests. Their 93,170 direct-list
operations include 52,584 endpoint filters, 173 appends,
8,469 old-direction lookups, three posting scans and
31,941 fresh-direction lookups, before detachments. All
three direct skips are from old roles. Exposing the fresh
root instead removes 61,229 old-index operations, adds
8,469 synthetic exposures and three actual tail scans, and
still requires the genuine fresh lookups. No net physical
saving can be inferred.

[Two direct controls](../bench/results/crj-rectangle-proof/witness-direct.jsonl)
show why the guarantee still needs both directions.

* A complete directed bipartite product has event optimum
  $n^2$. Every pair requires a separate direct arrival.
  The two-ended order at $n=8$ pays 100 events. Omitting
  the fresh filter leaves 69 calls, violating the half-event
  bound. With the filter only 41 remain.
* For row order, make row zero point to a hub after all
  source IDs. Every other row and that hub point to all
  targets. Give the hub another $n^2$ outgoing dummies
  preceding the targets. Every first-row cell now costs
  $n$ paired rounds. The optimum $n^2+1$ buys all reverse
  direct and hub arrivals and the first forward event.
  Missing any reverse hub would need the first row to
  cross the padding and hit that target directly. The
  optimum also needs all $(n-1)n$ direct pairs. At $n=192$
  the 73,728 paid events support 36,864 explicit calls
  without old-direct handling and 192 with it. Root
  exposure makes 36,480 synthetic tail visits.

### Prior work and scope of the claim

A static decision version of seeking a disjoint vector is
[Orthogonal Vectors Indexing](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ISAAC.2017.40).
Our ranks have changing incidence vectors and queries
require the earliest active answer. This gives no fast
worst-case query guarantee for arbitrary static vectors.
[Minesweeper](https://cs.stanford.edu/~chrismre/papers/pods36-ngo.pdf#page=5)
already queries the next uncovered value under interval
constraints. A shared arrival may cover scattered ranks.
[Gent's watched supports](https://www.jair.org/index.php/jair/article/download/10839/25868#page=9)
are precedent for retaining support through monotone
changes. The binary inward orientation occurs in
[Athanasiadis and Diaconis](https://arxiv.org/pdf/0912.1686#page=2),
and the two-item partial list-update price is discussed by
[Ambühl and colleagues](https://arxiv.org/pdf/1002.2440#page=7).
For larger sets our transition can choose any new owner
after a paid scan, including one that was never requested.
The strict ratios here concern that stated operation and
the growing-prefix application. We make no priority claim
for general orientation, paging or metrical task systems.

## Verification

From the repository root use Python 3.14 and compare stdout
with the corresponding files under
[the receipt directory](../bench/results/crj-rectangle-proof/).
The large physical input, HTTP and embedded benchmark
programs are outside this logical experiment.

```sh
p=bench.vldb.crj.rectangle_proof
r=bench/results/crj-rectangle-proof
set -euo pipefail
python3 -B -m "$p.witness_checks" | cmp - "$r/witness-checks.json"
python3 -B -m "$p.witness_cases" | cmp - "$r/witness-cases.json"
python3 -B -m "$p.witness_direct" | cmp - "$r/witness-direct.jsonl"
for suite in panel overlap wide; do
  python3 -B -m "$p.witness_panel" --suite "$suite" | cmp - "$r/witness-$suite.jsonl"
done
```

Each of the following cases includes all 512 directed graphs
on three active terms, including loops, and all 49 pairs
of nonempty endpoint subsets. The main deferral and the
one-sided root exposure both run on every case. The
reported totals count one main run per case. Full subsets
also run the ablations. The audit reconstructs each minimum
by scanning frozen supports, checks heap positions, compares
every event with an independently generated prefix trace
and checks the scalar by relational closure.

| 25,088 instances each | Calls | Events | Sum of exact cuts |
|---|---:|---:|---:|
| Row `+` | 51,676 | 122,264 | 73,552 |
| Two-ended `+` | 48,960 | 114,984 | 73,552 |
| Row `*` | 38,816 | 93,664 | 54,604 |

The [additional tests](../bench/vldb/crj/rectangle_proof/witness_cases.py)
include isolated active identities, inactive terms, loops,
cycles through terms outside either axis, disconnected
components, an empty axis, missing predicate, count overflow
and invalid factors. They check 590 cap settings with 522
refusals and no partial answer. There are another 384 seeded
inverse cases in the exhaustive receipt. Two harness
failures during development were an uninitialized empty-set
price and attempting the old linked layout at width four.
The corrected reference handles an absent owner explicitly
and uses the prior packed layout at every width. Both sets
of checks were rerun in full.
