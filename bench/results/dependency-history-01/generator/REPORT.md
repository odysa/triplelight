# Transfer report

The published history supplies **30 distinct lock states and 29 transitions**. The questions are constructed from actual resolved dependency edits. They model review and regression checks. No human query trace or build outcome was observed.

The graph contains 5,108 direct triples over 144 stable package identities. An individual state has 32–129 packages, 56–234 directed edges and 1–10 workspace members. There are 244 added references and 66 removals. Every lock transition changes at least one edge. The longest shortest positive path over all states has eight edges. No state has a positive-length return path.

## Workload

| Family | Candidate panels | Nonempty | Sparse | Slots | Distinct pairs | Positive | Indirect positive | Negative |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Review | 58 | 37 | 0 | 1,388 | 1,021 | 739 | 494 | 649 |
| Alternate | 58 | 14 | 0 | 26 | 26 | 20 | 20 | 6 |
| Monitor | 29 | 28 | 17 | 1,271 | 978 | 782 | 594 | 489 |

Distinct counts sum each panel's own set of ordered pairs. A sparse panel omits some pairs from the Cartesian product of its requested sources and targets. A positive is indirect when no single edge suffices.

Review is the primary transfer case. It includes 367 repeated slots beyond the first occurrence of each pair, with up to five occurrences per pair. Its 26 self-pair slots are all negative. Deduplicating within panels leaves 504 distinct positive pairs, 350 of them indirect. The typical concern is whether dropping, adding or replacing a dependency affects just one workspace member or several.

Alternate includes 17 retained-endpoint removals, all still reachable, and nine additions, three already reachable. The other 284 events lack one or both endpoints in the opposite graph. In `alternate-13-add`, package 120 already reaches package 40 in predicate 157 via a shortest eight-edge chain.

```text
120 → 113 → 87 → 9 → 10 → 70 → 109 → 43 → 40
```

Monitor reuses all 1,068 addition review slots and adds 203 standing checks across 18 panels. All standing checks happen to be positive, 191 at distance two and 12 at distance three. This is a useful limit on what the subgroup can establish. The family has 293 repeated slots and one empty panel. The families share graphs and questions. Their counts do not describe independent samples.

## Direction choice

A forward anchor completely expands all reachable adjacency rows from one requested source. Reverse does so from one requested target in the transposed graph. Each distinct expanded row costs one unit, including an empty row, plus one unit per outgoing arc inspected. Expand the anchor row once even when the anchor has no positive path back to itself. The Boolean result for a self-pair still requires a positive-length return.

One such expansion covers every demand incident to that anchor on its side. Repeated demands share the expansion within that panel. Do not share expansions between panels. The model excludes planning, answer materialization, preprocessing, compression, caching, physical I/O, early stopping and elapsed time. It describes a full-expansion strategy only.

| Family | Forward anchors | Reverse anchors | Best whole-side count | Min anchors | Forward work | Reverse work | Best whole-side work | Min work | Work at min anchors |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Review | 208 | 239 | 96 | 96 | 31,616 | 3,817 | 3,217 | 3,217 | 9,090 |
| Alternate | 17 | 23 | 14 | 14 | 3,756 | 368 | 307 | 307 | 1,111 |
| Monitor | 154 | 318 | 154 | 112 | 23,394 | 5,324 | 4,735 | 4,735 | 13,632 |

Best whole-side totals select the cheaper whole orientation separately in each nonempty panel. Minimum totals allow an arbitrary mixture of forward and reverse anchors. The final column gives the least work achievable among all minimum-cardinality covers, with full knowledge of cost. These are hindsight bounds for the stated action model.

**Fewer anchors can mean more work.** In review, counting anchors favors forward in 17 panels, reverse in 19 and ties once. Counting expansion work favors forward in two and reverse in 35. The two comparisons give strictly opposite choices in 15 panels. Two consecutive additions illustrate the change.

| Case | Requested sources | Requested targets | Forward work | Reverse work |
|---|---:|---:|---:|---:|
| review-06-add | 1 | 42 | 242 | 831 |
| review-07-add | 1 | 3 | 248 | 19 |

In `monitor-13-post`, 13 pairs connect six sources and eight targets. A cardinality-optimal cover uses source 111 and target 40 and costs 307 units. All eight reverse expansions cost 102. Thirteen monitor panels admit a strictly smaller mixed cardinality cover than either complete side. **No weighted cover improves on the cheaper whole orientation in any of these panels.** This negative result limits the case for a more complex planner on this history. It says nothing about a different graph or an operator that can stop early.

## Verification and limits

The generator computes shortest distances by independent forward and reverse breadth-first expansions and requires agreement with bitset Warshall closure seeded only with direct edges. A separate checker reads the RDF, extends the previous path frontier by one edge at a time and recomputes first distances. It checks binary pair slices, per-anchor charges, query slots, multiplicity and reported distances.

For exact planning the generator enumerates every forward subset. A demand whose source is omitted forces its reverse endpoint. All positive-cost minimal solutions therefore occur among those choices. The checker independently computes an integral minimum cut. Source-to-left and right-to-sink arcs cost their respective anchor charges. Each requested left-to-right arc costs more than the sum of all charges, so no minimum cut can leave a demand uncovered. To break cardinality ties by work, add one plus the sum of all charges to each anchor cost. The quotient and remainder of the minimum by that constant give the minimum count and least work at that count. Tests also enumerate all 512 directed relations on three vertices, including cycles and isolated vertices, and all 64 possible endpoint-selection masks per relation.

This is a small transfer workload on one evolving Rust project, with repeated states of related dependency subgraphs. Cargo.lock can include optional, target-specific, development and build dependencies. A path proves a recorded dependency chain. Establishing actual compilation or application impact would require a separate evaluation. The histories have no cycles and favor reverse scanning by work. The rules and comparisons are exploratory. The packet validates logical answers and model arithmetic. The full-expansion model makes no runtime prediction.
