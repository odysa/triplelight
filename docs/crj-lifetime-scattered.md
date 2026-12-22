# Exact lifetime pricing from arbitrary omissions and named events

An ordered product with very few paid events may still have many
**unpaid** cells between them. Removing those cells can create
false concurrency. Here the input is a list of missing positions
and fixed charge records. A compressed precedence graph keeps
exact reachability among the named real events, allowing an exact
offline peak calculation without traversing the product.

The shape has positive dimensions `m,n` and an arbitrary set of
`H` omitted cells. Real cells execute once in increasing partner
order at each endpoint. Empty rows and columns are permitted. Use
the [shared allocation model](crj-lifetime-chains.md) with `q`
objects and `p` trigger and owner incidences. A named owner must
have at least one real event. Each trigger must reach at least one
of its owners' last events, with equality allowed. The fee is paid
once on first trigger. Refund the excess over the fixed residue
only after all owners finish. Bill all fees at a step before its
refunds. Order-dependent growth, cache behavior and changes to
the request set are outside this model.

Set `s=1+H+p`. The algorithm gives the following guarantees.

* The precedence graph has `O(s log(2+s))` nodes and arcs. The graph
  plus an optimal choice of two chains covering as many distinct
  owner terminals as possible take `O(s log²(2+s))` expected work.
* Let `h` be the minimum number of remaining terminals, `I` the
  number of downward-closed subsets of **these remaining terminals**
  and `J` the number of one-element steps between such subsets. A
  single budget test takes
  `O(hI+(I+J)(1+q) log(2+q))` work with word-sized masks.
* In particular, bounded `h` gives a near-linear algorithm in the
  input description size. Unbounded `h` can cause an exponential
  state space. Optimality of the pair refers to `h`.
  We make no minimality claim for `I`. The stronger [matching special case](crj-lifetime-holes.md)
  uses no graph or flow computation.

The expectation covers dictionary access. Assume one word for each
coordinate, accumulated price or index. For longer masks, multiplying
the mask-dependent bounds by `1+ceil(h/word bits)` suffices with
ordinary dense bit vectors. All claims concern work on a supplied
ledger. No hardware or elapsed-time comparison follows.

```mermaid
flowchart LR
    subgraph Before
        A[All real cells] --> B[Physical predecessor graph]
        B --> C[Search schedule ideals]
    end
    subgraph After
        D[Omissions and named events] --> E[Immutable unions of reachable marks]
        E --> F[Two units of flow]
        F --> G[Two chains plus residual ideals]
        G --> H[Sweep budget and recover releases]
        H --> I[Optional physical expansion]
    end
```

## 1. Keep only the events needed to price the order

Mark every trigger and every distinct terminal of a named owner.
Compute these terminals by scanning each named row or column back
from its end once, through its omitted suffix only. Each missing
cell is passed at most once per direction. Store any simultaneous
terminal once.

Use the actual precedences between marked events. A physical
schedule restricts to a legal marked order with the same peak.
All unmarked steps leave the price unchanged. Conversely, extend
a legal marked order by emitting yet-unserved predecessors of each
mark in topological order before emitting it. No later mark can
occur among those predecessors. After the last mark, finish any
remaining real events. This preserves every purchase and refund.
Empty ledgers have price zero.

The next step builds a graph containing all marks, together with
virtual vertices whose sole purpose is to encode reachability.
They buy and release nothing.

## 2. A sparse graph for exact reachability

In each dimension retain all coordinates of marks and omissions.
In every nonempty gap between successive retained coordinates use
one representative. Exterior gaps can be discarded because paths
never move backwards in either coordinate.

This compression preserves marked reachability. Map a path in the
original product onto the compressed axes, collapsing repeats.
A coordinate that moves lands on a line containing no omissions.
All retained cells on this path are real. Conversely a compressed
step along a row or column can be filled in with the intervening
real events. In particular **one representative inside a gap may
be essential**. With only `(0,0)` and `(2,1)` marked and `(0,1)`
and `(2,0)` missing, row one makes a path possible. Deleting it
leaves a pair of incomparable events.

Even the compressed product could be quadratic. The
[route builder](../bench/vldb/crj/rectangle_proof/lifetime_routes.py)
sweeps its rows from bottom to top. Each column `j` carries a set
`F[j]` of marks reachable from the first real cell strictly below
the current row, empty if none exists. Sweep a row right to left.
The variable `R` is the corresponding set from the nearest real cell
already visited to the right. Start each row with `R` empty.

* A missing position changes nothing.
* At a real position `j` the new reachable set is
  `R ∪ F[j]` plus the cell itself if marked. This becomes both
  `R` and `F[j]`, by the two possible immediate successors.
* Treat individually every position with a mark, a hole or a hole
  in the immediately preceding sweep row. In any other contiguous
  interval `[l,r]`, old `F[l] ⊇ … ⊇ F[r]`. The real row immediately
  below had a rightward edge across every adjacent pair there, or
  the old sets were all empty initially.

Consequently each updated set in that interval is just its old
value union the **same** incoming `R` from beyond `r`. Union it into
the entire interval, then take the value at `l` as the new `R`.
No subset test is performed. The row geometry supplied the nesting
property. There are `O(s)` intervals and exceptional positions in
total since each hole enters only two rows' exception lists.

A dyadic segment tree holds one union tag per node. A range update
adds to the tags of the canonical disjoint cover. A point lookup
takes the union along the root path. Each union creates a fresh
virtual vertex with edges to the old constituent vertices, skipping
empty sets and reusing a sole constituent. A marked cell always
receives its own new vertex with edges to its constituents. The
reachable marked set now includes that vertex itself. Since every
union points to immutable older results, a later range update never
creates a spurious path from an older mark. At a single position
we can union the updated set into the column instead of replacing
it, since it contains the old set.

Each operation uses `O(log(2+s))` tree nodes, new vertices and
arcs, including all outgoing edges created by a point lookup.
Discard vertices unreachable from marks. Reverse creation order
gives a topological numbering. The recurrence proves that the
remaining paths between marked vertices agree with physical
precedence in both directions.

## 3. Select the two chains

The [flow routine](../bench/vldb/crj/rectangle_proof/lifetime_pair.py)
maximizes the number of distinct owner terminals on two directed
paths. In a DAG a chain of terminals can be embedded along a path
by joining successive members. Two such paths may use the same
intermediate event.

Split each vertex into an input and an output with a free capacity-two
arc. At a designated terminal add a parallel capacity-one arc of
cost `−1`. Route original arcs from outputs to inputs for free with
capacity two. Add a source with arcs to every input, arcs from all
outputs to a sink, and a direct source-to-sink arc for an empty path,
all free with capacity two. Two integral units of flow decompose
into two paths. The negative arcs designate disjoint chains of
rewarded terminals. Conversely any two chains with disjoint marked
members can earn all those rewards, paying each reward once across
both paths.

Compute shortest distances from the source in one topological
pass and send a unit along a shortest path. Reweight each residual
arc `u→v` by adding `dist[u]−dist[v]` to its cost. Unused forward
capacity has nonnegative reduced cost. Each new reverse edge has
zero reduced cost by shortest-path equality. Run Dijkstra once and
augment a second unit, allowing the first path to change. The
difference from the initial flow to any integral two-unit flow
decomposes in the residual network into one augmenting path and
cycles. No cycle has negative cost, so the second augmentation is
optimal. This uses `O((V+E) log(2+V+E))` work on the graph of `V`
vertices and `E` arcs.

Keeping a longest chain irrevocably would fail already on the two
paths `0→1→4` and `2→3→5` with the extra arc `1→3`. The unique
longest chain strands incomparable vertices `2,4`. Rerouting covers
all six. The [minimum chain count](crj-lifetime-cover.md) is a
different objective.

## 4. Keep only legal subsets on the remaining terminals

The [solver](../bench/vldb/crj/rectangle_proof/lifetime_scattered.py)
marks each residual terminal by its own bit. In reverse topological
order propagate the earliest reachable rank on each chosen chain
and the union of all reachable bits. This takes `O(V+E)` work for
word-sized masks. Project every object as in the
[partial matching calculation](crj-lifetime-holes.md#price-projection-and-compression).
The projection takes `O(p+q log(2+q))` work including sorting
affected ranks.

Only use subsets closed under residual predecessor constraints.
Every physical order induces such a path, and the expansion of a
candidate release order remains valid. In particular a candidate
may still overestimate the cost when an earlier move physically
forces an owner on a different chain to finish ahead of its planned
position. The two implications needed for an exact optimum survive
this restriction.

Start at the full set and remove any bit whose reachable bits
inside the set are exactly itself. These are precisely the maximal
elements. Every ideal can be reached by such removals. While a
larger ideal remains, remove a maximal element outside the target.
No successor of that element can belong to the target. Reverse the
breadth-first order of the deduplicated sets so all predecessors of
a layer precede it.

The [threshold sweep](crj-lifetime-holes.md#sweeping-a-boolean-subset-and-a-chain)
keeps one frontier per ideal and one crossing tree per eligible
incoming residual edge. Clipping the hidden main chain changes
no residual step, so it respects these constraints. With main axes
compressed to the affected ranks, decision work is bounded by the
`I+J` trees and at most `hI` eligibility checks. A single witness
uses `O(V+E+p+(I+h+1)(1+q))` words including the projected graph,
frontiers, ingress pointers and temporary trees. The solver exposes
the two chain lengths and `h` before enumerating any ideal.

A support consisting only of isolated diagonal cells, every one
named as an owner, has `h=n−2` and `I=2^h` for `n≥2`. This limits
the method even though some ledgers on that example are easy to
price directly.

For a physical witness, follow the release word back in the original
grid and perform iterative depth-first expansion of unfinished
predecessors. The most recently emitted column of each row suffices
to recognize previously completed cells. Each new real cell needs
at most two incoming predecessor searches. Across those searches
a run of omissions is crossed at most once per direction, since
only the immediate real successor looks back over that run. At the
end emit remaining cells in row-major order. This optional replay
takes `O(mn)` expected work and `O(m+n)` extra words. A recursion
path only decreases coordinates and has at most two children per
step. The optimum and release word need none of this expansion.

## 5. Generated controls

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_scattered_checks
```

The [checks](../bench/vldb/crj/rectangle_proof/lifetime_scattered_checks.py)
and [output](../bench/results/crj-rectangle-proof/lifetime-scattered.json)
compare independent quantities.

| Oracle | Coverage |
| --- | --- |
| Omitted, marked or ordinary at every position | 21,297 grids through 3 × 3 and 224,612 reachability comparisons |
| Enumerate all chains and unions of two | 33,866 marked sets on 1,099 forward DAGs through five vertices |
| Literal physical orders on every nonempty support through 3 × 3 | 2,692 profiles, 12,680 order prices, 68,462 budget tests and 11,466 physical replays |
| Dynamic programming on every real-event ideal in two separated rectangles | 26,680 states on 15 profiles through 8 × 8 |

The [scale controls](../bench/vldb/crj/rectangle_proof/lifetime_scattered_cases.py)
omit equal contiguous groups of width `g` in a 64 by 64 product.
Every endpoint pays 2,192 on first use. Each pair
`(i,(i+g) mod 64)` pays 5,440 at that event through the final
endpoint. Residues are zero.

For this charge pattern, the [two-corner formula](crj-lifetime-blocks.md)
also solves the same shapes analytically. Only a linear number of
required positions outside the two missing corners suffice.

| Group width | Holes | Residual terminals | Ideals | Trees per decision | Exact peak |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 64 | 0 | 1 | 1 | 287,072 |
| 2 | 128 | 2 | 4 | 8 | 290,320 |
| 4 | 256 | 6 | 16 | 40 | 296,816 |
| 8 | 512 | 14 | 64 | 176 | 309,808 |
| 16 | 1,024 | 30 | 256 | 736 | 335,792 |

Each case checks rejection one unit below the witness peak and
reprices the actual complete emitted order. A separate control has
twelve omissions, including repeated rows and columns, and thirty
objects. Stretching a common unmarked gap from a `64 × 65` shape
to `2^40 × (2^40+1)` preserves the entire release word. Both give
183 graph vertices, 516 arcs, eight ideals and peak 42,704. The
smaller witness is also checked on its 4,148 physical cells. The
large case uses only the compressed graph.
