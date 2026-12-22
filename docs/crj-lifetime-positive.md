# Directed path-width inside positive paired traversals

The [unit construction](crj-lifetime-intervals.md) transfers every
directed path-width instance to raw sparse traversal by giving many
requests an empty list. The same parameter equivalence holds with
**every request positive, no list end read and no aliasing of
endpoint roles**. This version applies to each of the six tested
tape projections. The support still has maximum degree three.

Use one fixed query with one distinct tag per requested pair.

```sparql
SELECT (COUNT(*) AS ?total) WHERE {
  ?s :a ?w . ?w :b ?t . ?s :p+ ?t
}
```

Each requested pair is evaluated once. Preserve increasing
partner order on each side, check direct and literal meeting
certificates before advancing, advance both tapes together and
retain distinct arrivals until the last request of their owner.
Charge the trial immediately before any last-use release.
This is the [paired lifetime model](crj-lifetime-sparse.md).
The result concerns its scheduling cost, without a claim about
the best evaluator for the query or about elapsed time.

Let `H` be any nonempty directed graph with `n` vertices and
`m` nonloop arcs. Use `w` for directed path-width with the
bag-size-minus-one convention. The construction gives

```text
b = 2m + 4n
number of requested pairs = 9n + 8b
number of paid tape events = 30n + 10b
minimum peak = 5(w(H) + 3).
```

The input graph, tags and support have linear size. Thus budget
`K` on `w(H)` maps to budget `5(K+3)` here. In the other direction
the weighted interval reduction applies to the induced price
profile, which one legal sweep reveals. Prices are independent
of the interleaving because the two predecessor requests at each
cell fix both incoming tapes.

```mermaid
flowchart LR
    subgraph Before
        X[Primary activation] --> E[Empty auxiliary lists] --> Y[Primary release]
    end
    subgraph After
        P[Primary five arrivals] --> A[Direct to first slot]
        A --> S[Two arrivals on each sender tape]
        S --> M[Direct to outgoing slot]
        M --> N[Next sender]
        M --> U[Delivery and meeting]
        U --> V[Direct along incoming chain] --> T[Primary release]
    end
```

## Primary dependencies

Use the bipartite graph `D` of the
[reverse reduction](crj-lifetime-intervals.md#reverse-direction).
It has `2n` left vertices, `n` right vertices, `b` arcs, at least
one arc in and out per vertex and `w(D)=w(H)+1`. Left vertices
are primary rows and right vertices are primary columns.

Build two sets of requests. The first implements every left-to-right
arc. For the other use the same instructions on the right-to-left
arcs, transposing all its requests and reversing all its `:p` edges.
Write `P_i` for a primary sender and `Q_j` for a primary receiver
in the current orientation. The same vertex is a sender in one
orientation and a receiver in the other. Everything except those
primaries has private names by orientation, kind and index.

Number arcs `e=(i,j)` in lexicographic order by source then target.
Index auxiliary symbols by arc number except where a source or
target is indicated. The numeric ID order is the following, with
increasing index within each family.

| Layer | Symbols |
| --- | --- |
| 0 | Private triggers `h` and sender trigger fillers |
| 1 | First slots `A_i` |
| 2 | Outgoing slots `M_e` |
| 3 | Delivery columns `V_e` |
| 4 | Primaries |
| 5 | Sender rows `S_e` |
| 6 | Delivery rows `U_e` |
| 7 | Primary trigger fillers |
| 8 | Private delivery fillers `Z_e` |
| 9 | Incoming rows `B_e` grouped by target, with one earlier `B_{j,−1}` per target |

Hereafter `F_X=[...]` specifies the relevant outgoing adjacency
prefix of `X`, and `R_Y=[...]` the corresponding predecessor prefix
of `Y`. Include each arc thus specified. The auxiliary roles using
only cached certificates need no specified prefix.

### Opening a primary

Let `T_i` be the last incoming `B` row from the opposite orientation
for this vertex, hence a column here. The primary has three requests
in order, `(P_i,h)`, `(P_i,A_i)` and `(P_i,T_i)`.
Give the first request

```text
F_P = [A_i, three private fillers, T_i]
R_h = [four other private fillers, T_i].
```

Each `h` here and below belongs to just one request. The first
meeting is on round five. Both tapes together cost ten at the
trial. After releasing the trigger, five units remain on the
primary. Both following requests are direct hits. The third
closes the primary and must wait for the other orientation.

### Launching an outgoing arc

For `e=(i,j)` let `L` be `A_i` if this is the first arc of `i`
and otherwise the previous outgoing `M` of `i`. Use

```text
(S_e, h)   (S_e, L)   (S_e, M_e)
F_S = [L, M_e]
R_h = [private filler, M_e].
```

The first call costs two rounds and the following two are direct.
The peak contribution of this group by itself is four.
The order at `A_i` places the primary before the first sender.
At `M_e` it places this sender first, then the next sender of
the same source if present, and then `U_e`. This creates a chain
for each primary with an exit toward each destination.

### Delivering the arc

Let `B'` be the preceding incoming `B` for `j`, using `B_{j,−1}`
if `e` is first. Choose the following requests and lists.

```text
(U_e, h)   (U_e, M_e)   (U_e, V_e)
(B', V_e)   (B_e, V_e)
F_U = [M_e, Z_e, B_e]
R_h = [M_e]
R_V = [B', B_e].
```

The first call pays one round. The next call is direct.
The middle call pays two more rounds through the meeting at
`B_e`. The two remaining calls are direct from `R_V`. A single
delivery peaks at `3+2=5` and leaves no charged arrivals.
The order on `B_e` puts `V_e` first, then the next delivery
column at that target if present. At the last `B_e` for that
target the next request is instead `(B_e,Q_j)`. This is the
receiver's closing request already described in the opposite
orientation.

### Checking the construction

For each symbol `x` add `x → a_x` and `b_x → x` under `:p`,
where every new guard has a distinct ID above all the listed
layers. These guards distinguish all original outgoing and
incoming lists. No original symbol shares its role with a guard,
because a guard with a nonempty list points only to an original
symbol. The tested projections `Raw`, `Group`, `Coalesced`,
`Cells`, `Marks` and `Stream` all keep the original arrivals.
All prefixes used above end before any guard or list end.

The specified prefixes are consistent. At a receiver the closing
edge `B_e → Q_j` is supplied by the opposite primary. Other
edges involving `B_e` affect no prescribed prefix there, since
its own tape is never advanced. Likewise the `A` and `M`
tapes remain empty. Every scheduled request using such a tape
is already covered by its opposite tape. Distinct fillers avoid
early meetings, and none of the paid calls has an earlier
direct hit. Adding up the three requests and ten events per
primary and eight requests and ten events per arc gives the
counts above. No endpoint has more than three requested partners.

A primary opening reaches its own closing and the closings of
exactly its out-neighbors. Indeed it can follow the entire
chain of outgoing slots. Exiting at `U_e` admits movement only
along the incoming chain for that target. Triggers have no
other uses, and a closing is last at both endpoints. This
also rules out additional dependencies through the other
orientation.

## Exact peak

In any schedule, order the vertices of `D` by their openings.
Every earlier vertex waiting for a sender outside the prefix
still holds five units. The next opening needs ten units at
its own pre-refund trial. With `f` waiting earlier vertices this
requires `5f+10`. The largest such `f` is at least `w(D)`.

Conversely take any order of `D`. Open the next primary, perform
all its outgoing launches, then process each opened receiver
whose full set of incoming launches is now complete and that
has yet to close. For that receiver deliver all arcs in increasing
order and close it. This is legal because all predecessor
senders are done, the receiver already launched its outgoing
arcs, and delivery follows the order at every incoming row.

Between openings precisely the waiting primary tapes remain.
Within one such step at most `f+1` primary tapes and one
launch or delivery of peak at most five coexist after the
opening. Hence the same `5f+10` bound suffices, yielding
`5w(D)+10 = 5(w(H)+3)` for an optimal order. Counting a
singleton trigger only after its own refund would invalidate
the lower bound.

## Verification

```sh
nice -n 19 python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_positive_checks \
  | diff -u bench/results/crj-rectangle-proof/lifetime-positive.json -
```

[The generator](../bench/vldb/crj/rectangle_proof/lifetime_positive.py)
and [checks](../bench/vldb/crj/rectangle_proof/lifetime_positive_checks.py)
cover all 4,165 labeled digraphs through four vertices. For
every graph the test extracts the primary dependencies from
the full purchase graph and compares them to `D`. It also
verifies the degree and size identities. On all graphs through
three vertices and every 65th four-vertex mask, 133 cases,
it independently solves `D` by subset optimization and `H`
by permutation search. It replays the lifted optimum, the lift
of its reverse input order and a row sweep in each of the six
projections. The [recorded totals](../bench/results/crj-rectangle-proof/lifetime-positive.json)
are 2,394 traversals, 504,306 requested pairs, 784,620 paid
events and zero list ends. Every per-cell history, answer and
trial charge agrees with its corresponding check.
