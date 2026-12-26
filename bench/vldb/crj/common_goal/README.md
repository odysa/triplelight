# Posting costs for reachability to a common goal

For a batch of roots reaching one goal, how much of a single opposite
breadth-first traversal should we buy? This offline oracle gives three exact
answers and simulates five online schedules, plus a streaming cap when
meetings are enabled. It extends the
[single-publisher comparison](../publisher/README.md) to a growing union
of fully exhausted negatives. No executor, store or third-party packages
are required. All costs below count logical posting deliveries.

## Run

Use Python 3.10 or later from the repository root.

```sh
python3 -B -W error -m unittest discover -s bench/vldb/crj/common_goal -t .
python3 -B -W error -m bench.vldb.crj.common_goal --vertices 2
python3 -B -W error -m bench.vldb.crj.common_goal --vertices 3
python3 -B -m bench.vldb.crj.common_goal --stdin <<'EOF'
{"edges":[[0,1],[1,2]], "pairs":[[0,2],[0,2]], "meeting":true}
EOF
```

The example has one distinct demand. One step from each side reaches 1.
The best prefix buys one opposite event and costs two deliveries in all.
The selected walk alone pays the first edge, its list end and the goal edge.

```python
from bench.vldb.crj.common_goal import evaluate

answer = evaluate([(0, 1), (1, 2)], [(0, 2), (0, 2)], meeting=True)
assert answer.accepted == (True, True)
assert answer.prices.fixed.opposite == 1
assert answer.prices.fixed.events == answer.paired.events == 2
assert answer.prices.fixed.solo == 3
```

The JSON object supplies the arguments of `evaluate`. Use nonnegative
integer labels in the physical ID order for the comparison. Duplicate stored
edges collapse. `pairs` is a nonempty materialized bag of fully bound
endpoints. Preserve its order and duplicates. Process distinct roots in
first-occurrence order and replay their verdicts at every input position.

* `reverse=True` swaps the two demand columns. All oriented second endpoints
  must agree. Exactly one of `reverse` and `inverse` transposes the relation.
* `plus=True` requires a nonempty path, including a return to the origin.
  With `plus=False` a self-pair succeeds exactly for an active vertex.
  `domain` adds vertices incident to other predicates.
* `predicate_known=False` requires no edges and settles all remaining pairs
  for free. A known empty relation can instead incur empty-list ends.
* `meeting=False` permits direct hits only. Enabling meetings admits a
  witness at any common reached vertex of the two current traversals.

Each entry in `prices` gives the minimum `events`, the earliest minimizing
`opposite` prefix and the cost `solo` with zero opposite deliveries.

| Price | Selected root scheduling | Event charge |
|---|---|---|
| `fixed` | Original serial order | Every delivery |
| `reordered` | Best order with advance knowledge of answers | Every delivery |
| `distinct` | Order independent | Each cell once per direction |

`prices.closure_events` is the full weight of the eligible negative union.
Each simulated schedule reports `paid_roots`, `selected` and `opposite`
deliveries, `unique_selected` cells, `edges`, total `events` and `distinct` cells,
free `skips`, strictly growing `publications` and final `covered` vertices.
List ends equal events minus edges. Publication counts may differ when
the opposite traversal finishes early.

## Evidence and charging rules

The selected direction F starts a fresh FIFO walk per root. The opposite R
keeps one unpruned FIFO from the goal. Expand each vertex at most once per
walk. Charge every delivered neighbor, including revisits, and one end per
completed list, including empty lists. A cell is a vertex and list offset.
Equivalently use the vertex and returned neighbor or end marker, since each
ordered list is strictly increasing. The two directions have separate cells.

R can settle future positives. An actual endpoint arrival proves a direct
hit even on a return edge. The common initial seed of a self-query proves
no nonempty path. A meeting also detects R reaching an earlier F discovery,
or two arrivals on the same step. A funded pair always consumes physical
forward then physical reverse before testing the result.

Only selected exhaustion on a negative between distinct endpoints can add a
certificate. Skip a covered vertex for free before opening its posting.
An edge into the covered set is still paid. A final skip can complete a walk.
If both sides exhaust on a pair, F can publish. If R alone exhausts, the
unfinished F walk publishes nothing, even with only free skips pending.
A failed nonempty self-return cannot publish the goal.

The model admits no sharing of successful F paths across pivots, partial
negative certificates, pruning of R or reordering inside a posting or FIFO.
The prices exclude membership lookups, memory management, skips, scheduling
and output processing. Logical deliveries alone give no elapsed-time bound.

## Exact prices

For each eligible negative x, let N_x contain x and its forward reach.
It is closed under successors and excludes the goal. Deleting the postings
of an earlier closed union C from an ordinary FIFO sequence preserves
every remaining delivery in order. A deleted posting can only discover
vertices in C, so the FIFO discovery order outside C is unchanged.
No deleted vertex can meet R. Some deleted descendants may never enter
the queue, which is why skipped heads and saved deliveries differ.

Write `W(A) = Σ[v∈A] (1 + outdegree(v))`. Completing x pays exactly
`W(N_x \ C)`. Over all eligible negative searches this telescopes to W(N)
for the combined union N, in any order. A failed self-return may benefit
from N but contributes no publication.

Fix an opposite prefix r between zero and full exhaustion L. Let F_x be
the projected solo length of x in the original order. Let R_x be its first
actual opposite arrival for a positive, or L for a negative. Omit free
decisions. Direct evidence requires `M_x(r) = F_x` if `R_x > r` and zero
otherwise. With meetings, shorten the required length to the first F edge
entering a vertex reached by R in that prefix, if earlier.

```text
fixed(r) = r + Σ_x M_x(r)
```

For r<L every eligible negative still has to complete and positives never
publish. Buying the opposite prefix first attains this price. Conversely,
moving the final r opposite events of any serial schedule to the front
can only improve its witnesses. This proves the minimum over r even if
each event could have been bought separately. At r=L all prices are L.

For r<L put all eligible negatives first. Let P_x(r) be the required
prefix outside N of each remaining root. Let S(r) contain every posting
cell in N and the union of the P_x(r) cells. Set S(L) empty.

```text
reordered(r) = r + W(N) + Σ_x |P_x(r)|
distinct(r)  = r + |S(r)|
```

Every N posting must be paid somewhere before its first certificate.
Even interleaving active roots cannot remove a required delivery outside
N. Processing all publishers first attains these lower bounds. The
distinct union is identical in every order because any extra postings
read by earlier positives already occur in N.

### Computing the minima

[sweep.py](sweep.py) takes first opposite arrival ranks, computes N once
and walks the projected F sequences in input order. A delivery is needed
for exactly those r below its expiry. For direct evidence the expiry is
R_x. For meetings also take the minimum opposite rank of F endpoints
delivered **strictly earlier**. The witness itself still costs one.

Count each expiry in a histogram. For the reordered price retain eligible
negative deliveries and postings outside N. For distinct pricing take the
maximum expiry per cell, since any one occurrence can require it. Subtract
histogram counts as r increases, adding r to each remaining cost. After
sorting the adjacency lists the expected work with hash tables is
`O(n + L + Σ F_x)` for n distinct nontrivial roots. The negative flood
is covered by the W(N) term already in this sum. The sweep stores arrival
ranks, expiry histograms, distinct cells and visited vertices.

## Online costs and limits

Use f for cumulative selected deliveries, U for distinct selected cells
and R for cumulative opposite events. Each policy makes its decision using
the **upcoming** selected cell, before physical delivery. Per-vertex paid
prefix lengths identify repeats, including repeated end markers.

* `paired` funds an opposite step on every selected step. At any reached
  opposite prefix r, at most `Σ M_x(r)` further selected events are needed.
  A later witness can only shorten a walk. Thus f is at most the fixed
  optimum and total work 2f is at most twice that optimum.
* `funded` pays an opposite step only on a new selected cell. Here R=U.
  After r opposite deliveries every selected cell belongs to S(r), so
  U≤r+|S(r)|. Total distinct work is at most twice the distinct optimum.
  Total charged work adds f−U repeated deliveries.
* `balanced` uses s=ceil(√n) for n>0. After each selected step it maintains
  `R=max(U,ceil(f/s))`. Both targets grow by at most one. At a cut R=r,
  f≤sr and U≤r. The remaining selected work is at most `a=Σ M_x(r)`,
  hence total charged work is at most `(s+1)r+2a`. Alternatively the
  suffix uses at most c=|S(r)| new cells and nc deliveries, one copy per
  root. Thus U≤r+c, R≤r+sc and distinct work is at most `2r+(s+1)c`.
  If R never reaches r, the corresponding bounds already hold. Minimizing
  gives a factor s+1 separately against the fixed and distinct optima.

These guarantees use the same witness rule on each side of a comparison.
For example, let p first reach a then m private leaves. Give the goal a
as its first predecessor followed by m other sources. Each direct walk
costs m+3 events, while a meeting at a costs just two. This also shows
why testing only direct arrival ranks misses some meeting optima.

With h searchable nonpublishers, a fixed order can repeat at most hW(N)
extra deliveries. Its price is at most h+1 times the reordered optimum.
There is no constant independent of h. Give each of h winners edges to
d then b. Give d m sink neighbors and use b→q→goal for success. Request
d last. Pad the opposite posting with enough earlier decoys to hide q.
Each winner pays W+6 where W=2m+1. The final negative pays W. Paired
work is twice that sum, while moving d first costs W+6h. The ratio
approaches 2(h+1) as m grows.

Even all-positive batches can defeat charged bounds for distinct funding.
In [the repeated-winner test](test_oracle.py), four roots point to a hub
whose goal edge follows eleven distractors. Twenty opposite decoys precede
the hub. Distinct funding stops one step short of discovering it and pays
76 deliveries. Pairing pays 46. The best charged meeting price is 25.

## Product controls

Use m for the number of distinct roots after the same free checks as
`balanced`. Fix m for the whole batch. A later opposite hit or free
certificate skip does not reduce it. If m is zero no walk runs.
For every actual selected delivery use the prospective f and U including
that delivery, and R from before the step.

* `product` buys one opposite delivery if `R(R+1) < fU`.
* `capped_product` additionally requires `(R+1)² ≤ mU²`.

At most one opposite delivery is bought. A jump in the target does not
permit a burst. Every selected event can prove a direct hit or meeting,
even without funding. The independent replay uses explicit output cells
and ordinary unpruned tapes. It advances R by at most one towards the
least integer k satisfying k(k+1)≥fU, computed as
`(1 + isqrt(4*f*U - 1)) // 2`. The capped target is additionally
limited by `isqrt(m*U*U)`.

With **meetings enabled**, the exhaustive check tests the exact factor
1+√m for capped Product against the fixed charged price and the distinct
price separately. For work w and optimum p it checks `w ≥ p` and
`(w−p)² ≤ mp²` using integers, including when p is zero. Finite tests
alone cannot establish a general charged guarantee. The distinct bound
also holds for direct hits alone. The rules maintain U≤R≤√m U for the
capped policy. When U would exceed R, U=R+1 and f≥U force funding.
After any r opposite deliveries at most |S(r)| new cells can be needed,
so U≤r+|S(r)| and the distinct bound follows.

Two examples in [test_product.py](test_product.py) separate the premises.

* Request roots 1 and 2 toward 100. Give 1 the neighbors 1, 2, 60,
  give 2 the neighbor 1, and let 60 and 10 through 19 point to 100.
  The roots repeat the same seven cells. With meetings the uncapped
  rule ends at (f,U,R)=(14,7,10). Its distinct cost 17 exceeds
  (1+√2)·7. The cap keeps R at 9 and costs 16 distinct cells.
* Retain the first two postings but use 60→70→100 and only one decoy
  10→100. With direct hits alone R reaches 1 at step 7 and 2 at step
  10. The second root can repeat seven cells before paying a new end.
  Capped Product pays (15,8,10), or 25 charged events against a fixed
  optimum of 10. This exceeds (1+√2)·10. A meeting would already have
  settled the first root. The report counts direct-only charged
  violations separately from meeting-enabled checks.

### Streaming cap with meetings

`streaming_product` replaces m in the cap with the number of distinct
roots that have actually bought a selected delivery so far. Include the
current root on its first paid attempt, even on an empty posting. This
count excludes free identities, missing-predicate decisions, duplicates,
wholly skipped walks and roots already settled by the opposite traversal.
Partial skips never reset it. The other schedules keep their original
rules. Without meetings the streaming result is `None` (JSON `null`).

The exhaustive check uses each run's **final** `paid_roots` in the exact
integer comparisons with both optima. Prices still cover every original
demand. The independent ordinary-tape replay maintains a set of roots
that supplied a delivery. It checks every step's root, current paid-root
count, U, R and both physical delivery cells. A missing opposite step
is distinguished from a paid end of an empty list. The checks cover
finite instances. A guarantee on arbitrary graphs needs a separate proof.

In the first example above, also demand 10→100 after the two original
roots. The first opposite step has already reached 10. The declared
batch cap uses three roots and permits ten opposite events. The streaming
cap charges only two roots and stops at nine opposite events.

## Independent checks

[reference.py](reference.py) uses unpruned ordinary tapes and a tiny
dynamic program over cursor positions. It buys one event per transition
and tests actual reached sets. It does not use expiry ranks. The program
is exponential and intended for small checks only.

The three-vertex command enumerates 512 directed graphs with loops, three
goals, both path operators and 15 ordered nonempty root subsets. All
46,080 batches include a duplicate. Both witness rules are checked against
positive-length transitive closure, the dynamic program and every root
permutation. For each unordered root set a second dynamic program also
allows arbitrary interleavings of active roots. These finite checks
exercise the model independently of any engine.
