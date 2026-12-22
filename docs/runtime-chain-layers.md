# V37. Scheduling many exact closure sources

## Scope and prior work

This note concerns one zero-or-more directed label in an
[anchored chain](runtime-anchored-chain.md), after prefix multiplicities
have been factored into `q` distinct active sources. No stop or overflow
occurs in the comparison model. Every source must report every reachable
endpoint. An edge, closure arm or whole path may contribute duplicates in
the final bag, but a source sends only one reachability bit per endpoint
inside this arm.

[Then et al.](https://www.vldb.org/pvldb/vol8/p449-then.pdf) share
simultaneous BFS traversals through source bitsets at common distances.
[Li, Ntarmos and Zhao](https://patents.google.com/patent/WO2024175206A1/en)
describe a particularly close asynchronous FIFO in MS-RCH. Neither the
level schedule nor the FIFO is claimed as new. Our questions concern the
worst-case separation of the two schedules, the value of transitive
information observed during the first scans and the cost of committing
to that information before choosing a schedule.

Before

```text
q source bits → FIFO of pending vertices → all reachable (source, endpoint) pairs
```

After

```text
q source bits → first q adjacency scans ─┬─ FIFO F or level barrier B
                                        └─ close observed seed edges
                                             ├─ FIFO A
                                             └─ level barrier C
                                                      ↓
                                 same weighted cut or staged answer
```

**Cost.** Each pop of vertex `v` costs a fixed nonnegative `w(v)`. Thus
one can count adjacency passes, edge visits, or ordered posting requests
by using weights `1`, `outdegree` or `outdegree + terminal miss`. All
bounds below hold vertex by vertex before summing with these weights.
Each scan is complete. All outgoing lists have a fixed order. No
early exit on a match, seek shortcut, partial result or spill occurs.
The cost excludes hash probes, queue operations, weight reduction,
seed-closure computation, allocation, caching and output. These costs are
measured separately. Nothing here bounds time or competitive cost against
arbitrary graph algorithms.

## Four traversals

All schedules maintain reached source bits, enqueue a vertex on its
first pending bit and send each fresh bit along all outgoing edges once.
F sends everything pending on a FIFO pop. B processes a synchronous BFS
layer, assigning new arrivals to the next layer. Initialize in fixed
source order. Each vertex appears at most once per pending layer.

For A and C, compute reflexive transitive closure `K` of the **induced**
graph on the `q` sources during their initial scans. A source `s` may
start its bit at every `u` with `s K u`. Run FIFO for A and barriers
for C. The shortcuts are sound for reachability. They preserve the
original source bits and prefix weights. The paths used by these
shortcuts do not count as separate witnesses. This reasoning relies
on zero-or-more semantics and does not suffice for a positive-path
query asking whether a source returns to itself.

No second read of a seed posting is necessary. Record direct source
arcs and ordinary direct arrivals while scanning each source once.
After closing the source arcs, each seed has exactly its ancestors
under `K`. For each nonseed in the initial queue, expand its direct
arrival bits by those same ancestors. This is precisely the state
after an ideal initialization with the closed masks, followed by all
seed pops. Each seed-to-seed arc contributes no new bit in the ideal
run, since `K` is transitive.

**First visits.** Repeated pops cannot discover a new vertex. Deleting
them from the queue trace leaves the ordinary multi-source BFS discovery
order for the union, independent of the policy. In particular each
policy presents the same first-insertion order to the next hidden cut
when the source grouping is fixed. Within a FIFO traversal, the first
pop at `v` sends exactly the bits that can travel to `v` along edges
strictly increasing in that order from the initial masks. A repeat at
a predecessor is too late to contribute. Its earlier pop has already
placed `v` in the queue or found it pending or done.

**Layer costs.** Let `d(s,v)` be directed distance, with infinity
when unreachable. The B bill at `v` equals the number of distinct
finite `d(s,v)`. The C bill equals the analogous count for

```text
δ_K(s,v) = min { d(u,v) | s K u }.
```

The number of different distances can only decrease. More generally
take any reflexive `H ⊆ K`. If `u` realizes a finite minimum for `s`,
then `u∈H(u)⊆K(s)` by transitivity of `K`, giving
`δ_H(u,v)=δ_K(s,v)`. Every finite C level is therefore present under H.
If all we know is the complete outgoing lists of the sources, with no
other degree or edge obligations, an adversary can leave every other
outgoing list empty. Hence no further seed reachability is universally
certified. C minimizes barrier passes among schedules initializing with
such certified shortcuts.

**FIFO depth.** Label seed events zero. Newly enqueued events caused
by a pop at depth `t` get depth `t+1`. A pending event keeps its old
depth. FIFO gives nondecreasing depths and strictly increasing depths
at each vertex. Each bit is sent by depth at most its shortest distance
from an initial owner, by induction along a shortest path. The first
pop depth equals the minimum such distance, by the discovery order.
For a nonempty distance set D at a vertex, the FIFO bill is at most

```text
min(q, 1 + max(D) − min(D)).
```

If B pays once, F pays once. Likewise C paying once forces A to pay
once. Thus `F ≤ max(1,q/2) B` and `A ≤ max(1,q/2) C`. The opposite
bounds `B ≤ q F` and `C ≤ q A` are immediate.

## When closing the seeds hurts FIFO

A can increase FIFO cost by moving a bit earlier and removing an
event on which other bits would have traveled together. Nevertheless

```text
A ≤ max(1, (q−1)/2) F.
```

**Proof.** If F pays once, A also pays once, since the first-pop
masks can only grow. For at least three F pops and `q≥3`, use
`q/3 ≤ (q−1)/2`. For exactly two F pops it suffices that A's
first pop send at least two bits, giving at most `q−1` A pops.

It remains to handle an A first pop with just one bit `x` at the
vertex in question. Its F first pop is also exactly `x`. No other
source reaches `x` through the seed graph. Otherwise its bit would
follow the same increasing path to this first pop.

Color `x` blue and every other source red. Retain just the first pop
of each vertex and its first pop carrying red, if distinct. An omitted
pop at a predecessor follows an earlier red pop there. That earlier pop
has already reached every outgoing neighbor with red, or found its red
arrival already made. FIFO puts the omitted pop behind any such
pending first-red event. It cannot affect a retained event. In the
retained trace, a vertex is discovered first and may need one more
pop when red first arrives. Before any red it can have only the single
blue bit. The initial red membership indicator is identical in F and A,
so these retained traces coincide. The red masks on their first-red
events can only grow, by induction on that trace. At the tested vertex
the F first-red event already sent every remaining bit. A therefore
also finishes by the second pop. This covers `q=2` directly. ∎

In particular A is deterministically at most `max(1,q/2)` times
the best of F, B, A and C even if a different comparator is chosen
at each vertex. Adverse examples below attain the factor.

## Exact randomized tradeoff

An oblivious graph and its ordered postings are fixed before a random
draw. The comparator chooses the cheapest whole traversal among the
four policies. The upper bounds also hold against the sum of per-vertex
minimum charges. Ratios concern expected paid scans divided by the
comparator cost, with positive denominator.

Write `x,y,z` for probabilities of F, A and C. B is weakly dominated
by C in this model. In the precommitment game the learner decides
before inspecting postings. In a separate game the learner has already
incorporated the paid seed closure, sees those initial postings and
must choose A or C. Its comparator is unchanged. Neither game covers
a decision that keeps both initial states, or changes policy mid-run.

For `q≥3` consider the following achievable bills at a designated
vertex. The three middle columns are pop counts. The final column is
the expected ratio for that vertex.

| World | F | A | C | Expected ratio |
| --- | ---: | ---: | ---: | --- |
| Fan | q | q | 2 | `1 + (1−z)(q−2)/2` |
| Chain | 1 | 1 | q | `1 + (q−1)z` |
| Split | 2 | q−1 | q | `(q−1−(q−3)x+z)/2` |
| Earliest | q−1 | 1 | q | `1 + (q−2)x + (q−1)z` |
| Reverse chain | q | 1 | 1 | `1 + (q−1)x` |

For the probabilities below, the largest listed expression is an
upper bound. If the minimum is at least three, `q/3` suffices. For
minimum two and a cheapest F, the sharper FIFO bound gives Split.
For a cheapest C, use Fan. For a cheapest A the same bound works
since `y≥z`. If any policy pays once then A pays once. When F costs q
in this case its first pop has a single source `s`. Every reaching
source must then alias `s`. Indeed every bit in the single closed
pop arrived via a seed alias and an increasing suffix. The suffix is
available from that seed in F, so the seed must itself be `s`. Since `s` is a shortest source, all effective distances
are equal and C pays once. This gives Reverse chain. Otherwise F costs
at most `q−1`, covered by Earliest.

For `q≤2` take A with probability one, at ratio one. For `q=3,4`
both games use

```text
(x,y,z) = (0, 2(q−1), q−2)/(3q−4)
ratio   = (q²−2)/(3q−4).
```

Fan and Chain balance. The same probabilities on those two worlds
give a lower bound, respectively using weights `y,z`. The other rows
are below their maximum since `q²−6q+6≤0` in this range.

For `q≥5` with closure already committed, `x=0` and the solution is

```text
(y,z) = (q−2,1)/(q−1)
ratio = ((q−1)²+1)/(2(q−1)).
```

Fan and Split balance. Their dual probabilities are `z,y`.
Importantly these worlds have identical paid observations.

For `q≥5` before seeing any postings, let `D=5q²−19q+16`. The solution is

```text
(x,y,z) = (q²−6q+6, (3q−4)(q−2), (q−1)(q−2)) / D
ratio   = (2q³−7q²+4q+2) / D.
```

Fan, Split and Earliest balance. Their positive dual weights before
normalization are `(b+2(q−1))/(q−2), b, 1` with `b=2(q−2)/(q−3)`.
The weighted sum of the three affine functions has zero slope in
both x and z, proving the lower bound for every learner. Chain and
Reverse chain are dominated at these probabilities. The inequalities
`y≥z` and `ratio ≥ q/3` used above follow by substitution. At 32
sources this gives `29249/2264` before reads and `481/31` after
committing to closure. The comparison quantifies an irreversible
policy choice. Merely obtaining extra information cannot make an
unrestricted optimum worse.

## Lower bound graphs

All three observed-prefix worlds have `q≥3` sources in the same order.
Call them `A,U_m,…,U_1,D` with `m=q−2`. Use a common target `v`.
Give D direct edges to A and v. Each world below also contains the
other two worlds' outgoing edges from the sources, with distinct
auxiliary vertices. Inactive auxiliary branches stop immediately.
Use fixed successor order, putting v before all Fan shortcuts. Add
source self-loops identically. These do not produce fresh bits.
All auxiliary names, seed edges and posting orders can thus be
identical. Self-loops on preallocated vertices and ordered arcs in
a disconnected filler component equalize active vertices and total
edges as well.

**Fan.** Index the non-D sources in seed order by `i=2,…,q`.
Give each a disjoint path of length `q+1` to v via
`a_i,1,…,a_i,q`. D also points to every `a_i,r` with
`2≤r≤q+2−i`, ordered by i then r. The first ordinary wave reaches
the first vertex of every private path, v and then the shortcuts.
Each path bit rides its consecutive shortcut segment in that wave.
The remaining tails are enqueued by increasing i. At each subsequent
depth, v is processed before the next path's last predecessor.
Thus each i sends a separate bit at depth i in both FIFO schedules.
There are only two true and two effective distances.

**Chain.** A and the other non-D sources point respectively to
`q−1` different vertices on a directed chain ending at v, ordered
from farthest to nearest. All are queued ahead of v. FIFO merges
the bits in one wave. The distances remain `1,…,q` with or without
the extra seed arc.

**Split.** A points to `x_1,…,x_m` in order. These vertices form a
chain in this order ending at v. Each `U_j` has a separate path
`U_j → p_j → y_j → x_j`. At depth one the initial x vertices
send A's bit to v before its first pop with D. The ordinary FIFO
also reactivates A because of the backward seed edge. This enqueues
all x vertices behind the y vertices at depth two. The y vertices
give them the delayed bits, which traverse the queued chain together,
creating just one more pop at v. After seed closure the reactivation
of A disappears. The y vertices enqueue the x vertices in *reverse*
order instead. Each delayed bit now arrives in a separate wave.
The effective distances are one, two and m different larger values.
Here the skipped early work increases the final FIFO bill.

**Earliest.** This separate precommitment adversary uses the first
source T, then `S_2,…,S_(q−1)`, then D. T starts a path of length
`q+1` to v through `x_1,…,x_q`. D points to T, `x_2,…,x_q` and v
in this order. Each `S_i` points to T and has a private path of
length `i+1` to v. T and D reach v on its first pop. In ordinary
FIFO the private paths finish in order before the later path through
the reactivated T. In closed FIFO all sources already travel with T,
so v needs just one pop. The effective distances remain distinct.
A preliminary length-i variant failed at `q=3`. Its first private
predecessor was already in front of v at depth one. The corrected
lengths prevent that merge. The failing variant stays in the tests.

**Reverse chain.** Let the seeds themselves form a directed chain
ending at v. Queue them nearest first. Ordinary FIFO reaches v in
q waves. Both closed schedules reach it in one.

To transfer the pointwise lower bounds to uniform whole-traversal
weights, attach M private sinks to v. For edge visits the added charge
is M times the bill at v. For seek counts including terminal misses it
is twice that. Indeed in the separated worlds each round's fresh sinks
are queued ahead of the next activation of v. This is also checked
directly by the replay. Letting M grow makes all other bills negligible.
The whole-traversal constants are suprema, even when a finite instance
does not achieve equality.

## Evaluation plan

The [registered generators](../bench/vldb/chain/protocol.py) separate the
mathematical examples from the measured queue implementation. The graphs
were devised interactively, including exploratory checks on the target
vertex and two added sinks. This is a mechanism study. The following
panels are fixed before the native comparison.

* Enumerate every loop-inclusive directed three-vertex graph with each
  nonempty ordered seed list and every loop-free directed four-vertex graph
  with seed lists (0,1,2) and (0,1,2,3). The resulting 15,872 cases test
  reachability, ordering, distance levels and both kinds of domination.
* Check the primal and dual formulas in exact rational arithmetic at
  widths 1 through 128. The proof, independent of this check, covers
  arbitrary positive widths.
* Generate all five worlds for widths 3 through 32 with zero and eight
  appended sinks, plus the first failed Earliest graph at width three.
  The native comparison uses all four scheduling arms on all 301 cases.
  Each audit distinguishes actual logical seeks from initialization,
  arrivals, hash probes, closure overhead and final reductions. It
  requires exact reachable-source masks or an equally discriminating
  power-of-two weight per source. All native orders and graph instances
  are synthetic. The declared WDBench intervention stays unchanged.
