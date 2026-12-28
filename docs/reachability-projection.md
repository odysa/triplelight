# Which parts of a relation can a path query ignore?

Suppose a build team asks which products rely on a set of changed components.
One search can start at a product and follow its dependencies. Another can
start at a component and trace its users. The cheaper direction can vary
within a single batch. We want to keep both choices available while paying
for less data and less search.

This experiment tests one part of that design. A compressed index can tell
the executor which vertices could possibly join two consecutive edges.
The executor combines those vertices with the endpoints of the current
batch. The resulting search has a useful guarantee about logical work.
How the reader skips the other vertices determines whether it saves time.

## The interface

For a single immutable predicate, let `K` contain each vertex with an
incoming edge from a different vertex and an outgoing edge to a different
vertex. Store a pair of local ranks for each member, one in each role.
Both columns follow the same global term order. For a batch with sources
`S` and targets `T`, expose just the edges

```text
u → v   where   u ∈ S ∪ K    and    v ∈ T ∪ K.
```

This is a query-specific view. Keep the underlying relation intact. If
`K` is empty, every positive answer requires a direct edge. Otherwise the
reader can scan a row and test membership, or seek forward to the next
possible rank. Both must expose the same sorted sequence and row ends.
Reverse access swaps the two roles.

```mermaid
flowchart LR
  G[Ordered predicate] --> L[Forward and reverse row access]
  G --> K[Nonself predecessor and successor ranks]
  D[Bound pairs with repetitions] --> R[Source and target ranks]
  K --> V[Query view]
  R --> V
  L --> V
  V --> E{Any possible interior vertex?}
  E -->|No| M[Direct edge tests]
  E -->|Yes| P[Shared FIFO searches with meetings]
  D --> B[Replay original multiplicities]
  M --> B
  P --> B
```

A shortest path between distinct endpoints has no repeated vertex.
A shortest positive return is a loop or a simple cycle. Every interior
vertex of either witness is in `K`. Diagonal demands keep their loops.
A vertex appearing only in a loop does not enter `K` on that account.
We preserve Boolean decisions for registered `p+` pairs, including
positive returns. This is insufficient for walk counts, arbitrary path
expressions, `p*` node membership or requests beyond the declared roles.

## Why the order matters

An event is one neighbor reply or one end of row. Each oriented root owns
its own FIFO traversal. A hit has a direct witness or two nonempty
prefixes meeting at a vertex. Exhaustion on either side can prove a miss.
The offline comparator buys one prefix per root, reusing it for all its
demands. The [oracle](../bench/results/reachability-projection-01/methods/src/join.rs)
computes the minimum sum of prefix lengths for the given graph, demands
and allowed certificates.

Erasing irrelevant events contracts each traversal in order. Mapping an
offline solution to its surviving events can only lower the optimum.
For the eager paired scheduler, keep the same demand order, advance both
directions by one event per paid round and keep every prefix that may be
needed again. Then for **every demand prefix**, the new work is at most
both the original work and twice the new optimum. Individual pivots can
still get worse. This statement includes mixed meetings and also holds
separately with direct proofs alone.

The [proof and counterexamples](../bench/results/reachability-projection-01/proof/README.md)
explain why changing the demand order, charging seek costs or dropping
state can invalidate the comparison. The
[executable check](../bench/results/reachability-projection-01/proof/trim.js)
covers all 512 three-vertex graphs with loops, 49 source and target set
choices per graph and 147,456 transitions. It retains 1,708 individual
round increases. The claim concerns the eager scheduler. Shortcuts,
deferred work and other schedulers require separate analysis.

## What the reader changes

In the [primary experiment](../bench/results/reachability-projection-01/README.md),
each row below covers the **same 1,536 panels**. Each duration is a ratio
of total solve time to full CRJ on the same layout, geometrically averaged
across six paired process blocks. J uses two packed orders. M uses one
wavelet matrix. N uses one bit-sliced relation with an occupancy guide.

| Operator | Events | Reader calls | Delivered labels | J | M | N |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full CRJ | 33,824 | 33,824 | 14,466 | 1.000 | 1.000 | 1.000 |
| Filter during scans | 32,436 | 20,760 | 435,566 | 1.049 | 1.774 | 1.033 |
| Seek to retained ranks | 32,436 | 23,098 | 14,312 | 0.756 | 0.864 | 0.737 |
| Seek and use a direct test for empty K | 2,520 | 8,221 | 7,463 | 0.495 | 0.550 | 0.499 |

The two projected traversals buy the same 32,436 events. Scanning delivers
over 30 times as many labels to the filter. Seeking costs more calls but
wins on all three layouts. The last row bypasses traversal for 356 of 384
predicates. It still pays for direct tests. These counters measure reader
operations. See [all counters](../bench/results/reachability-projection-01/counters.tsv)
and [all paired contrasts](../bench/results/reachability-projection-01/contrasts.tsv).

**Every positive primary answer has a direct edge.** In a separate 112
panels on 28 predicates we placed nontrivial witnesses in the requests.
There were 292 positive slots with no direct edge, including repetitions
and reversed views. Here projected forward search beat projected CRJ on
all 28 predicates on every layout. On M, projected CRJ's total time was
0.981 of full CRJ, yet its paired p99 ratio was 1.901. At this size p99 is
the maximum. On the primary group the last row also increased M's p99 by
9.2%. The declared screen guarded total time and p95, so a pass by itself
is insufficient for deployment.

## What was measured

- Start with the [100 million row systematic projection](../bench/results/unified-stream-01/README.md)
  of the 1,253,567,798-triple Wikidata store. Group the projected edges by
  predicate ID. Use upper bounds 63, 255, 1,023, 4,095, 16,383 and 65,536.
  Within each stratum take the first 64 by SHA-256 of the ASCII string
  `l4-census-177/` followed by the decimal predicate ID, breaking ties by
  ID. Retain every projected edge for each selected predicate. This gives
  2,953,293 edges in total. It excludes the 115 largest predicates and
  cannot estimate the frequency of these cases in WDBench.
- Use the [demand generator](../bench/results/reachability-projection-01/methods/src/balanced.rs).
  For the primary workload take four edge quantiles separately in each
  order. Cross their endpoints, repeat the four diagonal positions and
  run both the graph and its transpose with reversed demands. The
  continuation supplement deliberately places bridge witnesses.
- Independent graph traversal and 2,968 Apache Jena ARQ 5.4.0 queries
  agreed on 11,791 unique triples of predicate and endpoints. Replaying
  the original slot order covered 32,960 of 32,960 answers. The queries
  used distinct endpoint selection with a bound source and target lists
  over injectively mapped IRIs. They check positive reachability only.
- All 59,328 qualification calls and 1,067,904 subsequent calls completed
  with matching answers. There were zero timeouts, memory failures, errors
  or wrong masks. The latter count includes 355,968 warmups. An early
  review script expected an oracle result on three modes that do not
  compute one. Correcting this check changed no solver or observation.
- The six serial workers shared one 64 GiB Apple M1 Max boot. There was no
  core isolation or cache eviction. A filesystem service used roughly one
  core at the beginning and end. Solve time excludes image construction,
  the 182,024-byte rank sidecar build and protocol costs. This is a
  standalone Rust operator test with resident data. It supplies no
  production SPARQL or HTTP latency estimate.

## Relation to prior work

[Query Preserving Graph Compression](https://yinghwu.github.io/mat/papers/Query%20preserving%20graph%20compression-sigmod2012.pdf)
studies preserving answers under graph reduction.
[PReaCH](https://arxiv.org/pdf/1404.4465) exploits source and sink
structure. [Ring](https://aidanhogan.com/docs/ring-rpqs.pdf) already
executes regular path queries over compact data, including inverse
navigation. [Batch shortest path queries](https://www.cs.ucr.edu/~ygu/papers/SPAA25/ppsp.pdf)
already use vertex cover to share root searches. The precise question
here is whether a reduction preserves the order of usable certificates
and controls the **cumulative work of an online schedule**. The
counterexamples specify which stronger conclusions would be false.

## Reproduce the checks

Run the following from the repository root with Python 3.12 or later,
Node.js, Rust 1.100.0 and `shasum`.

```sh
bash bench/results/reachability-projection-01/check.sh --exhaustive
```

This reconstructs five historical tables, checks the proof examples and
solves two public synthetic fixtures. Independent Python enumeration
checks the exact prefix optima on those fixtures. The
[methods](../bench/results/reachability-projection-01/methods/README.md)
also support new acquisitions. Public records omit the original graph,
raw identifiers and answers, so exact historical answer qualification
requires independent access to the source data.
