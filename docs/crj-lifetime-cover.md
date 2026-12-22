# Certifying the number of terminal chains

The [online lifetime bounds](crj-lifetime-chains.md) take an ordered
partition of the terminal requests. It is possible to find a minimum
partition and an equally large set of mutually incomparable terminal
events directly on the sparse graph. With a chain budget `b`, an early
rejection gives `b+1` incomparable terminals.

```mermaid
flowchart LR
    subgraph Before
        A[Request edges and terminal markers] --> B[Supply a chain partition]
        B --> C[Check reachability]
    end
    subgraph After
        D[Balanced terminal intervals] --> E[Concatenate child covers]
        E --> F[Shrink the flow]
        F --> G[Terminal partition and obstruction]
        F --> H[Reject above budget]
    end
```

This is an adaptation of the divide-and-conquer path cover technique
of [Cáceres, Cairo, Mumey, Rizzi and Tomescu, Theorem 1 and Section 3](https://arxiv.org/pdf/2107.05717#page=3).
Only marked terminals require coverage here. The implementation uses
the original graph edges throughout and pays for rescanning them.
No path cover improvement is claimed.

## Certificate

Take a finite request DAG with `N` events and `M` edges, numbered
topologically. Mark its `t≥1` distinct terminals. A chain is a list
of marked events where each reaches the next by a directed path.
Connecting the entries yields an ordinary path, possibly passing
through unmarked events or other terminals. Conversely a collection
of paths covering all marks yields a partition by assigning each
terminal to one containing path. Sharing transit vertices is essential.

Split each event into input and output nodes. Set a lower flow bound of one on each marked
internal arc and zero on all other arcs.
Connect original predecessors' outputs to successors' inputs. Allow
paths to start at any input or stop at any output by connecting them
to a common source and sink. All capacities are unlimited. An
integral flow of value `k` decomposes into `k` paths since the graph
is acyclic.

Given any feasible flow, traverse a forward arc if its flow can be
reduced by one and a backward arc whenever flow can be added.
A source-to-sink path in this residual graph lowers the value by
one by performing those changes. Once none exists, let `X` be the
nodes reached from the source. No original arc enters `X` since its
reverse could be traversed. All original arcs leaving `X` are at
their lower bounds. The value is exactly the count of marked internal
arcs crossing this cut. Their terminals are incomparable. A path
between two would have to re-enter `X`. Each chain contains at most
one of these terminals, proving both lower and upper bounds directly.

A returned partition can be checked by the
[queue rank pass](crj-lifetime-chains.md#queue-construction).
Independently, propagate one bit per vertex in topological order,
recording whether a marked obstruction event is an ancestor or the
vertex itself. If an obstruction event already receives a true bit
from a predecessor, the certificate fails.

## Cost

Bisect the terminal list in topological order. At each merge use
the induced interval from the first through the last terminal.
A path connecting any two of these events cannot leave and return
because indices increase. Hence an antichain found in an interval
is still valid on the whole graph. A one-terminal interval is
already solved by that vertex alone. At a merge, taking all paths
from both children gives a feasible initial flow.

Write `k` for the minimum possible number of full chains. Each child
uses at most `k` paths, or at most `b` when a cap is applied and it
has not already rejected. Put `K=k` without a cap and `K=min(k,b)`
otherwise, with `b≥1`. A merge performs at most `2K` flow decreases
and one final search. It decomposes the resulting paths by tracing
positive-flow arcs. Each path visits any node at most once. The
cost per level is `O(K(N+M))` since intervals at a given level are
disjoint. Total time is `O(K(N+M) log(2+t))` and working storage
`O(KN+M)`. This includes the path lists pending during recursion.
The [implementation](../bench/vldb/crj/rectangle_proof/lifetime_cover.py)
uses integer-key maps with expected constant access cost. The
cap stops recursion as soon as a solved interval yields an obstruction.

## Independent checks

Reproduce the [receipt](../bench/results/crj-rectangle-proof/lifetime-cover.json)
with

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_cover_checks
```

The [checker](../bench/vldb/crj/rectangle_proof/lifetime_cover_checks.py)
compares against exhaustive partition search on 511 sparse supports,
10,105 forward graphs with terminal choices through five events and
448 fixed-seed graphs of 6–12 events. These gave 22,128 verified
partitions and 7,326 correct refusals just below the minimum.

* The cyclic boundary support on 8,192 rows and 8,192 columns has
  32,762 real events, 16,382 terminals and width two. The flow
  search visited 991,072 residual adjacency entries.
* Removing just cell `(63,32)` on a `64×64` product gives width
  three. A budget of two rejects with three incomparable terminals.
* A source layer of 32 terminals and a sink layer of 32 connected
  only through one unmarked middle event needs 32 chains. Each
  covering path passes through that same interior event. With 4,096
  terminals per layer and cap two the rejection was found after
  just three flow searches, in addition to reading the graph.

Search counts exclude construction, initialization and decomposition.
The receipt lists merge sizes separately. There are no timing claims.
