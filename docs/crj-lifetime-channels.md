# Two occurrences per type already give NP-complete queue scheduling

A FIFO schedule removes one item at a time, from the front of any
nonempty queue. A type is open at a cut if an item of that type has
been removed and another remains. The charge is the maximum open
count over cuts. A sequence digraph has one vertex per type and an
arc `x → y` between distinct types if some occurrence of `x`
precedes one of `y` in any queue.

**Result.** Deciding a bound on the minimum FIFO charge or on the
directed path-width of the sequence digraph is NP-complete even
under all of the following conditions.

* Each type occurs twice, once in each of two disjoint families of queues.
* Two queues share at most one type. Each queue has length at most nine.
* The sequence digraph is an orientation of the line graph of a
  simple bipartite graph. Both in- and out-degrees are at most eight.

The reduction gives an affirmative answer to the hardness question
in Section 6(b) of
[Gurski, Rehs and Rethmann, *Characterizations and Directed
Path-Width of Sequence Digraphs*](https://link.springer.com/article/10.1007/s00224-022-10104-w).
Their `d_Q` counts the maximum number of queues containing a type
and `c_Q` its maximum total multiplicity. Here both are exactly
two. Repeating each left occurrence consecutively two or three
times leaves every arc and `d_Q` unchanged. This gives the other
two requested cases `c_Q = 3,4` for directed path-width. The
length bound of nine is for the two-occurrence representation.
The number of queues is part of the input.

The connection between FIFO and directed path-width is established
in [Gurski, Rethmann and Wanke, Theorems 3.4 and 3.5](https://arxiv.org/pdf/1307.1915#page=12)
and in Section 5.4 of the sequence digraph paper. An arc-by-arc
construction with one short queue per oriented edge can repeat
high-degree types many times. Here every link receives its own type.

```mermaid
flowchart LR
    subgraph Before
        x[Graph vertex] --> y[Reused type in every incident queue]
    end
    subgraph After
        I[Sender I] ---|X| U[Private U]
        U ---|Z| V[Private V]
        V ---|Y| O[Receiver O]
        I ---|P for same vertex| O
    end
```

## A linear reduction with exact values

Let `G` be a nonempty simple undirected graph with `n` vertices
and `m` edges. Given a permutation, the frontier of a prefix
consists of its vertices incident to an edge leaving the prefix.
Let `w` be the maximum frontier size for this permutation and
`vs(G)` the minimum `w`. See [Kinnersley](https://www.sciencedirect.com/science/article/abs/pii/002001909290234M)
for its relation to path-width. Vertex Separation is NP-complete
even for planar graphs of maximum degree three by
[Monien and Sudborough](https://www.sciencedirect.com/science/article/pii/030439758890028X).
Loops and parallel copies do not affect frontiers. Use this source
for both decision reductions below.

Take both orientations of each edge and add every self-pair.
Write `d = 2m+n`. For each resulting ordered pair `(v,u)` take
**two** separate channels with three fresh types `X_h, Z_h, Y_h`
per channel `h`. Give each vertex a separate primary type `P_v`.
Use the following queues, with any fixed orders within each block.

| Family | Queue | Order |
| --- | --- | --- |
| Left | `I_v` | `P_v` then all `X_h` from `v` |
| Right | `U_h` | `X_h, Z_h` |
| Left | `V_h` | `Z_h, Y_h` |
| Right | `O_u` | all `Y_h` to `u` then `P_u` |

This gives `2n+4d` queues and `n+6d` types. The queue graph has
one edge per type between its two queues. It is simple and
bipartite since each channel has private intermediate queues and
only the primary joins its two vertex queues directly. All pairs
of types at a queue are oriented by its order, giving the claimed
line graph. The two vertex queues per vertex have length
`1+2(1+degree) ≤ 9`. A primary has at most eight predecessors
and at most eight successors. An `X` has at most eight predecessors
in `I`, at most seven successors there and one more successor in
`U`. The `Y` argument reverses these inequalities. Each `Z` has
one predecessor and one successor.

### From a permutation to a schedule

Process the vertices in permutation order. At `v` take `P_v` from
`I_v`. For each outgoing channel in queue order take the two `X_h`
items consecutively, first from `I_v` and then `U_h`, and immediately
take the two `Z_h` items from `U_h` then `V_h`. After all sends
to date, clear every still uncleared receiver `O_u` whose entire
closed neighborhood has been processed. For each of its channels
in receiver order take `Y_h` from `V_h` and `O_u` consecutively.
Finish with `P_u` from `O_u`. The self-pair ensures `I_u` is
already processed by then.

Before each such stage the open types are precisely the current
frontier primaries. The new primary adds one and each channel
uses at most one further slot. A self-channel always exists, so
the stage actually uses both extra slots. The peak is `w+2`.

### From any schedule to a permutation

Order vertices by the times `P_v` is taken from `I_v`. Some
receivers might have run ahead. For any next vertex `v` take the
cut just after this item, with `S` the vertices ordered before it.
Let `A` be the frontier of `S` together with `v`.

For each `u` in `A` choose a sender `a` outside `S` adjacent to
it, using `a=v` on the self-pair when `u=v`. Neither `X` of the
two selected channels has been taken from `I_a`, including when
`a=v`. Consider the receiver for `u`.

* If it already removed both selected `Y` items, each of the two
  private channels has an open type. Indeed, if `U` has taken `X`
  that type is open. Otherwise `U` has yet to reach `Z`, so `Z`
  is open if `V` took it. In the remaining case `V` has yet to
  reach `Y`, leaving `Y` open.
* Otherwise the receiver is still blocked before `P_u`. The sender
  `I_u` already removed that primary, so `P_u` is open and cannot
  close in the next step.

These charged types are disjoint across receivers. The first case
for even one receiver gives at least `|A|+1` open types. Otherwise
there are `|A|` blocked primaries. If no other type is open, the
next step has to open a new one. Work remains because a selected
`X` is still unprocessed. This again forces `|A|+1`.

Every proper prefix occurs in this argument, and the full prefix
has empty frontier. Thus every schedule costs at least `w+2` for
its extracted permutation. Optimizing both directions gives
`FIFO = vs(G)+2`, including isolated vertices.

## Directed width and certificates

For completeness, use a nonempty interval `[l_x,r_x]` of bag
indices for each vertex. An arc `x → y` requires `l_x ≤ r_y`.
The width is the largest number of intervals covering one index
minus one. Reversing all bag indices handles the opposite arc
convention.

Given the FIFO interleaving, assign each type the interval from
its first removal through one step before its last removal. Every
interval is nonempty and every arc constraint holds. Conversely
given intervals, assign each item the running maximum of the left
endpoints in its queue through that item. Its own left endpoint is
included, and all earlier items of other types give incoming arcs,
so the assigned time lies in its interval. Merge the queues by
these times, preserving local order on ties. At every nonempty
prefix each open type covers the time of the last removal. Hence

```text
directed path-width = FIFO − 1 = vs(G) + 1.
```

A second certificate is a vertex order with maximum incoming
boundary at most the width. The boundary counts placed vertices
receiving an arc from an unplaced one. Order vertices by left
endpoints with arbitrary ties. Each such boundary vertex covers
the next introduction index together with the vertex introduced
there. Conversely use positions in the order for left endpoints
and extend each interval to the latest of its own position and
those of all its in-neighbors. Each index is covered by the newly
placed vertex and exactly the preceding incoming boundary.

Both certificates have polynomial verification time. Shifting the
Vertex Separation decision threshold by two for FIFO and one for
directed width proves the stated hardness.

## Finite checks and scope

The [queue generator](../bench/vldb/crj/rectangle_proof/lifetime_channels.py)
uses sorted incidence order. Its [independent checks](../bench/vldb/crj/rectangle_proof/lifetime_channel_checks.py)
visit all 75 simple labeled graphs on one through four vertices.
For all 1,589 permutations the emitted schedule obeys each queue
and attains its frontier width plus two. The checks also verify
the shape and both multiplicity paddings. Two smaller exact
searches rule out a bound one below the prediction.

* Incoming boundary search covers 11 graphs through three vertices
  and 72,295 encountered subsets. It may place all sources of the
  remaining digraph first, since this adds no incoming boundary
  and can only remove previous obligations.
* Queue-prefix search covers 10 forests through three vertices and
  60,936 encountered states. A front item closing an open type
  can always be moved forward, because doing so only shortens its
  open interval and preserves every local order.

With just one channel per ordered pair the single-edge graph has
FIFO peak two and directed width one. This negative control
explains the two private channels. Constructive checks on
1,024-vertex paths, cycles and ladders attain peaks three, four
and four. The [receipt](../bench/results/crj-rectangle-proof/lifetime-channels.json)
is reproducible from the repository root.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_channel_checks \
  | diff -u bench/results/crj-rectangle-proof/lifetime-channels.json -
```

This is a result on explicitly ordered queues. The
[paired traversal model](crj-lifetime-gate.md) has separate
endpoint refunds, additional order constraints, and a trial peak
before either release. The [degree-three transfer](crj-lifetime-degree.md)
gives separate accounting for all of those costs.
