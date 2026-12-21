# Ordered deletion and paired search

A search can skip many adjacency entries yet become slower on a
later request. The useful guarantee concerns the **sum of paired
rounds through each request boundary**. It holds when an exact
prefix projection changes each tape independently. A maximum over
aliases also allows shared clocks under the conditions below. It can fail if a
scheme only preserves final answers or only makes answers available
earlier at the same raw cuts.

## Model

Each oriented start owns one deterministic tape. Even at a shared
vertex ID, a source and a target are separate starts. An event advances
one tape by one coordinate. For a request on two starts, its decision
depends only on those two coordinates. A decision is unknown, true
or false. Once decisive it remains so under all extensions. If
either tape is exhausted the request is decisive. Genuine free
decisions are possible at zero.

The schedule is an arbitrary fixed sequence of such requests.
It can contain duplicate pairs and previously paid endpoints.
For each request check its decision, then while unknown advance
**both** starts by one event and check again. A round always costs
two events, including a contact or end on the first side. Cursors
and their evidence persist. Both executions follow the same request
sequence. Neither can share a clock between two originally distinct
starts, evict a cursor, or terminate a round after just one event.

For each start i let its two tape lengths be Nᵢ and nᵢ. Suppose there
is a strictly increasing integer lift σᵢ from [0,nᵢ] into [0,Nᵢ].
The lift is fixed for the entire schedule. Let Rᵢⱼ and Qᵢⱼ be the
original and reduced decisions. Require, for every pair and all
reduced prefix lengths a,b,

    Qᵢⱼ(a,b) = Rᵢⱼ(σᵢ(a), σⱼ(b)).                           (1)

Thus a reduced decision has evidence at the lifted coordinates, and
a raw decision there cannot be hidden. This hypothesis is local to
a pair. It can be checked without simulating the demand schedule.

```text
before    each raw start → paid FIFO prefix xᵢ ───────────→ raw decision R

after     same start → reduced prefix aᵢ → latest raw cut σᵢ(aᵢ)
                           ↓                           ↓
                    reduced decision Q   =   lifted raw decision R
```

## Prefix-wise cost theorem

After any number of whole requests, let C and C′ be the cumulative
original and reduced rounds. Write xᵢ and aᵢ for the current coordinates.
From empty cursors,

    C′ + D ≤ C,     D = Σᵢ max(0, xᵢ − σᵢ(aᵢ)).                 (2)

The stronger bound includes the remaining lag of individual cursors.
For arbitrary starting positions, add their initial D to the right.
The corresponding total paid-event bound follows by doubling the
round counts.

**Proof.** Initially D is zero for empty starts, even if σᵢ(0)>0.
Take one request costing d original and k reduced rounds. The two
raw coordinates each advance by d. Each lifted coordinate advances
by at least k. Only these two terms can change D.

* If k=d neither lag grows.
* If k<d, the reduced final decision lifts by (1) to a decisive
  original pair. At least one lifted position is at or beyond the
  corresponding original position after d rounds. Otherwise both
  lifted positions are at most the positions after d−1 rounds,
  which would settle the original request too soon. That coordinate's
  final lag is zero. The other lag grows by at most d−k. This also
  handles a free reduced decision.
* If k>d, the reduced pair after k−1 rounds was undecided. By (1)
  its lift was undecided. At least one coordinate i was strictly
  below the original final position. Its pre-request values satisfy

      σᵢ(aᵢ) + k−1 ≤ σᵢ(aᵢ+k−1) < xᵢ+d.

  Its starting lag is at least k−d, by integrality. That lag drops
  by at least k−d, because the lifted position advances by at least
  k. The other lag cannot grow. This includes d=0.

So k+D_after ≤ d+D_before, and summing proves (2). Different
remaining lengths and a one-sided end cause no difficulty. Both
advances were legal whenever the previous state was unresolved. ∎

For identical coordinate systems this is related to the paired
settlement nonexpansion lemma in `docs/crj-paired-guard.md` at
`2e4f231b2`. Here the two search spaces can have different lengths.
The one-sided potential accounts for free jumps in lifted time.

## From literal deletion to exact lifts

Let πᵢ(x) count the retained events among the first x original events.
The reduced tape must be that subsequence. The last inverse cut

    σᵢ(a) = max { x : πᵢ(x)=a }

exists for every a. Each next retained event advances this cut by at
least one. Leading removals give a possibly nonzero σᵢ(0). Trailing
removals give σᵢ(nᵢ)=Nᵢ even if the last paid event was deleted.
This includes the all-deleted case nᵢ=0.

Suppose positive evidence holds on every raw prefix pair iff it holds
on the two projected prefixes. At the largest inverse cuts these
positive predicates agree since πᵢ(σᵢ(a))=a. A reduced tape is
exhausted iff its largest inverse cut is the original end. Therefore

* a reduced positive lifts to a raw positive, and a reduced negative
  lifts to an exhausted raw pair without a positive,
* a raw positive at the lifted cuts projects to a reduced positive,
  and a raw negative there projects to a reduced exhausted pair
  without a positive.

The two unknown states agree by exclusion. This proves (1).
The earliest inverse need not preserve a negative. For a tape of one
deleted event, the reduced cut zero is complete while the earliest
raw cut zero still has an event left.

## A minimal set for all ordered positive path prefixes

Take a fixed directed predicate. Each tape performs FIFO BFS in
ascending neighbor-ID order, either forward from a source or backward
from a target. Charge one edge at a time and one end per expanded row,
even for an empty row. A seed is scheduled once but has no positive
arrival until traversing a real edge back to it. Positive evidence
means a direct arrival on the opposite endpoint or a common positive
arrival on a literal ID. Any such evidence stays visible, including a
direct endpoint seen during a previous request.

For vertices s,t define C(s,t) as all v with s→v→t. For each nonempty
C let v be its smallest ID. Put v in P if **some** such context has

    s→t absent, or v < min(s,t).                            (3)

The subset U defined with the absent-edge rule alone preserves the
lexicographically first shortest positive walks. P is the unique
inclusion-minimum common internal set preserving **every literal
positive prefix verdict** for arbitrary endpoint sets in this model.

Given a common set X, keep the seed on each tape, schedule only
internal vertices in X, and allow meetings only at X. In every
retained row keep the neighbors in X and the demanded opposite
endpoints in original order. One may expose any superset of those
neighbors in that same order. Always keep the retained row's end.
Visibility may depend on the entire workload, but must be fixed
before a tape starts. A projected prefix removes omitted rows and
omitted neighbors from the remaining rows.

**Sufficiency for X containing P.** In each orientation first positive
arrivals occur along the lexicographically earliest shortest nonempty
walk to each vertex. Induct on BFS levels. Earlier parents precede
later parents, their sorted children extend the order, and later
discoveries of the same vertex are discarded. A first return to a
seed is counted before suppressing its second expansion. Every
strict interior vertex on such a walk belongs to U. A direct
shortcut contradicts shortestness, including on a shortest positive
cycle. A smaller tied middle gives an earlier witness by changing
one position. The same argument works in reverse. Thus the first
arrivals at all retained IDs or demanded opposite endpoints have
retained strict interior vertices. Deletion cannot introduce an
earlier witness. Retained expansion order is exactly the original
subsequence, and removing edges within each row gives the stated
projection, including all remaining ends.

Direct endpoint hits survive. Suppose a positive contact uses a
deleted v. If v is an endpoint, the opposite search has already hit
it directly. Otherwise take the two **first** arrival edges at v,
written u→v and v→w in forward graph order. Each of u,w is its
search's seed or a retained member of U, by the first-arrival
argument. Let y=min C(u,w). If (3) holds here, y is retained and
y<v because v was deleted. Both lists already exposed y. Otherwise
u→w exists and min(u,w)≤y≤v. For w≤v the forward list already saw
w. If w is the target seed, this is a direct hit. Otherwise reverse
BFS already reached the retained w before expanding its row. The
case u≤v is symmetric. Each positive projected event also belongs
to the original prefix, so both implications hold. A full
single-sided search settles by direct hit or exhaustion. Equation
(2) now applies to these independent paired tapes.

**Necessity.** Consider each qualifying context separately with the
singleton request (s,t). Its smallest middle v differs from both s
and t. Otherwise a direct edge would exist with min(s,t)≤v. Stop
both first lists through v. Neither direct endpoint is exposed, and
their only common ID so far is v, including for s=t. Omitting v
destroys this positive prefix verdict. A later event cannot repair
the literal projection of these prefixes.

This minimality concerns a single shared internal set, arbitrary
singleton workloads and exact coordinatewise projection. It does
not establish that P is smallest for a fixed workload, all schedules
with a particular final scalar price, or a representation that adds
other types of evidence.

## Sharp distinctions

* **Shortest witnesses alone.** For h≥0 put s=2h+1 and t=s+1.
  Use s→0→t and s→t. Add s→xᵢ→Aᵢ and Bᵢ→yᵢ→t for 1≤i≤h,
  where xᵢ=i, yᵢ=h+i and the exterior Aᵢ,Bᵢ are fresh, distinct
  IDs above t. Every distraction has a private context without a
  shortcut. Only 0 has just a direct context. U keeps exactly the
  2h distractions. P also keeps 0. Raw and P meet in round one.
  For U, filtering contacts after reading each edge takes h+2
  rounds. Physically skipping omitted edges takes h+1. The
  shortest positive answer remains the direct edge. The loss in
  rounds is unbounded.
* **An earlier verdict is insufficient.** Use four tapes of length
  h+1 and requests (1,1),(1,2),(2,1), h>1. All cells decide at
  either end. Before the ends, the first cell needs both depths h,
  the second needs left depth h, the third right depth h. Reduce
  only the first requirement to both depths one. All answers are
  positive and every old positive still transfers at identity
  coordinates. Work rises from h to 2h−1 rounds. The extra earlier
  positive violates the reverse implication in (1).
* **An individual request can regress.** Use edges 0→0, 0→2,
  1→1. The ordered requests (1,0),(1,1),(1,2) cost (2,0,0)
  rounds. P is empty. A compact projection with the opposite
  endpoints visible costs (1,0,1). Both schedules remember the
  earlier direct arrival on 1 and return false, true, false.
  The last round spends the earlier saving.

If quotienting merges clocks, translates direct hits to earlier
class members or certifies contacts without literal IDs, verify
(1) independently. The theorem gives no bound on bytes, decoding,
search overhead, cache behavior or elapsed time.

## Sharing a clock across original starts

There is a useful relaxation of the independent-clock hypothesis.
Assign every original start i to a clock c(i) in the reduced system.
The two starts of each request must use distinct clocks. Require one
fixed strictly increasing lift σᵢ for each original start from the
coordinates of c(i). Different starts on that clock may have different
lifts. Require (1) for each original pair, including aliases. At a
given shared position the reduced decision for a pair can still
use its own literal endpoint IDs. The shared tape cannot depend on
which alias advanced it.

```text
before    two independent source prefixes x₁, x₂    → two decisions
after     one shared source prefix a
                ├─ σ₁(a), literal endpoint 1       → decision 1
                └─ σ₂(a), literal endpoint 2       → decision 2
```

**Theorem.** Under these hypotheses (2) holds with

    D = Σ_c max_{i : c(i)=c} max(0, xᵢ − σᵢ(a_c)).           (4)

**Proof.** One original start advances on each of the two affected
clocks. All other aliases on those clocks keep their original
positions, so their individual lags drop by at least k with a floor
at zero. When k=d neither clock maximum can grow. For k<d the same
decisive lifted pair as before makes one active lag vanish, so its
clock maximum cannot increase. The other clock maximum grows by
at most d−k. For k>d the same undecided prefinal state identifies
an active starting lag at least k−d. That lag drops by at least
k−d. Every other lag on that clock also drops by at least k−d
or reaches zero. Since the old maximum was at least k−d, this
clock's maximum drops by at least k−d even if a different alias
attains it afterward. The other clock maximum cannot grow. The
one-request inequality and its telescoping sum follow. ∎

The projected sequence still corresponds to the given raw sequence.
A later alias request may be omitted if it is already settled at its
position. Collapsing or reordering previously unpaid requests needs
another argument. A free diagonal or prepaid answer must be a fixed
decision on both systems or be removed from both schedules.

### Two constructive cases

**Demand-visible rows.** First use the P projection above. Compare
all forward rows after intersecting their neighbor IDs with P and
the demanded target IDs taken together. Equal visible rows can
share a clock. Compare reverse rows the same way using the demanded
sources. Any refinement of these equality classes is safe.

In one orientation expand each visible row class only once, including
the seed class. Keep the actual positive arrivals, direct endpoint
tests and meetings on **literal** IDs. Even when a vertex belongs to a
previously scheduled class, an edge to it can still be its first
positive arrival. Every removed row is a repetition of an earlier
fully exposed list. All its visible IDs were already seen, with
every allowed continuation already scheduled. FIFO induction gives
exactly the retained row sequence. From two seeds with the same
visible row, the first scheduled class is the same. They expose the
same neighbor IDs and schedule the same continuation classes in the
same order, so their reduced events agree after dropping row-owner
names. Positive seed returns are recorded before suppressing their
duplicate rows. These row deletions preserve positive evidence on
all raw prefixes. The largest inverse therefore satisfies (1).

This permits a clock assignment based on a fixed query's endpoint
sets even when entire raw neighborhoods differ. A shared direct
answer for every sibling would require separate justification.

**Contiguous joint twins.** As a second construction start directly
from the unrestricted predicate. Partition the ordered ID domain into
runs of consecutive terms with identical incoming and outgoing lists
within each run. Every incident list contains a whole run or none
of it. Keep just its least member as a neighbor. Expand each run once
and test direct hits and contacts on run IDs. A first positive
edge into a seed run counts even when its expansion is suppressed.

Consider first the deletion of duplicate expanded rows with literal
arrivals. The preceding proof applies. In each remaining row the
run appears as a consecutive group. Its representative always occurs
first, so deleting the remaining siblings does not change which new
class is queued or the queue order. At the largest inverse cut each
visited group has been fully exposed. A class hit therefore implies
a raw hit on the actual opposite endpoint. A common class gives an
actual common ID. Raw hits and contacts map to their classes too.
These implications prove (1) at all largest inverse cuts, including
exhaustion. Full intermediate prefix equivalence can fail inside a
run, before the raw endpoint was reached.

Contiguity is substantive. On IDs 0,1,2 with just the three edges
out of 1, terms 0 and 2 have equal incoming and outgoing rows.
Merging them across retained 1 would expose target 2 on the first
forward event. At reduced coordinates (1,0) the largest raw lift is
also (1,0), exposing only 0. Request (1,2) is still undecided there.
This rules out that lift. Other constructions must establish their
own condition (1).

## Executable checks

From the radical directory run

```sh
rustc +1.100.0 --edition=2021 -D warnings -O study/fixtures/prefix_debt/main.rs -o "$OUT/prefix-debt"
"$OUT/prefix-debt"
rustc +1.100.0 --edition=2021 -D warnings -O --test study/fixtures/prefix_debt/main.rs -o "$OUT/prefix-debt-test"
"$OUT/prefix-debt-test" --test-threads=1
```

[Staircases](staircases.rs) exhausts both lengths from zero through
four, all monotone decisive sets with decisive outer boundaries,
all deletion masks and independent initial positions on both
systems. This gives 251 frontiers, 31,381 lifts and 5,738,533
initial-state comparisons. In 765,103 comparisons only the
original decision is free. In 1,329,852 only the projected one is.

[Graph checks](graphs.rs) use [literal tapes](tapes.rs) on every
three-ID digraph and all nonempty endpoint subsets. They compare
complete raw tapes, tapes expanding only sources, P with post-read
filtering and P with demand-visible edges. They test the three
successive projections and the full-to-compact projection. Positive
and terminal checks cover 13,489,152 raw and 10,719,472 lifted
prefix pairs. These include 73,728 cases where both last events
are necessary for a positive contact. Ascending, descending and
interleaved repeated demands yield 301,056 schedules and 1,343,488
settlements. Individual requests get slower 5,204 times. The
potential inequality holds at every boundary. These are overlapping
exhaustive checks of logical event counts. The code also verifies
the three distinctions above for the specified graph, all h from
0 to 31 in the distraction family and h from 2 to 256 for early
verdicts.

[Shared clock checks](tapes/shared.rs) run two additional schedules
on each of the 25,088 graph and endpoint products, once per
construction. They check direct, meeting and exhaustion decisions
at every pair of lifted positions. The ordinary and reduced schedules
execute the same requests, first in ascending order, then in a fresh
trial with descending followed by ascending order.

| Quantity | Demand-visible rows | Contiguous joint twins |
|---|---:|---:|
| Lifted position pairs | 1,982,296 | 3,523,136 |
| Start-to-leader comparisons with unequal lift vectors | 22,596 | 0 |
| Schedules | 50,176 | 50,176 |
| Requests | 221,184 | 221,184 |
| Requests with at least one nonleader | 72,135 | 7,488 |
| Individual regressions | 896 | 36 |
| Boundaries with positive total lag | 50,642 | 4,433 |
| Boundaries with strictly fewer cumulative rounds | 66,123 | 5,788 |
| Original rounds across tests | 117,448 | 117,448 |
| Reduced rounds across tests | 95,101 | 115,789 |

Each nonempty endpoint subset is used in each orientation, even if
a chosen ID has no incident edge. The totals count overlapping tests.
Neither these totals nor the theorem pay for discovering equality,
building classes, transferring claims or accessing a storage image.
