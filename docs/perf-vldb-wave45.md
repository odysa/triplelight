# Wave 45 · Ordered witness reuse in anchored property paths

Consider `?s :p*/:q* :anchor`. If three different middle terms connect
the same source to the anchor, the projected source appears three times.
Two routes from that source to the **same** middle term produce only one
such match. An existence test loses this distinction. Producing the entire
prefix closure can also explore a large unrelated graph.

```mermaid
flowchart TB
  subgraph Before
    P[Enumerate prefix pairs] --> J[Join each middle term to the fixed suffix]
    J --> H[Project and keep multiplicities]
  end
  subgraph After
    A[Walk back from the constant] --> K[Matching middle terms]
    K --> T[Propagate one term or mark several]
    T --> U[Emit the sole witness]
    T --> R[Find a representative through unique live edges]
    R --> B[Search once in prefix order]
    B --> C[Replay an earlier output range]
    U --> O[Project and keep multiplicities]
    C --> O
  end
```

## Correctness and cost

For two distinct unbound prefix columns and a supported fixed-end suffix,
enumerate the matching middle terms once. A nullable suffix can match its
anchor outside the graph, but a free prefix cannot produce that term until
it occurs in the graph domain. Propagate each term backwards along the
prefix predicate. Each vertex changes state at most twice, from unseen to
one term or several, and possibly from one to several. A second route to
the same term preserves the count. For `?`, propagate only one step.

Every marked vertex is a possible start. Emit starts in graph order,
subjects first and then object-only terms. One known witness takes a single
output operation. For several terms the traversal uses breadth-first order
on the productive subgraph. A dead vertex cannot lead to a matching term,
so pruning its outgoing paths preserves the relative order of discoveries.

The first experiment made the second step expensive on cyclic graphs.
The fix uses a second observation. If a vertex is not itself a matching
middle term and has only one productive successor, its ordered witness
list is identical to that successor's. Save the first discovery edge and
clear it on seeing any other productive edge, even when both lead to the
same term. These retained links point to earlier discoveries and cannot
form a cycle. Compress them during lookup. For a representative with
several terms, retain only its range in output that already exists. Each
new source still produces its own rows in order. Traversal owns graph
state and range offsets. The evaluator owns row creation and reservations.

The optimization caps propagation at 1,048,576 vertices and scales this
cap down to the available query budget divided by 384 bytes. It limits
edge visits, checks cancellation, and abandons a partial proof when it
cannot complete the traversal within its allowance. General evaluation
remains available for unsupported expressions, including the positive
prefix control here. This does not bound the size of the answer, or make
every ambiguous region linear in the graph size.

## Paired performance

One GCP n2-highmem-4 boot, Rust 1.100.0, four Rayon workers, statistics
enabled, 6,144 MiB index cache. Each comparison starts A, B, B and A
for each API. Each start warms twice and measures nine times per query.
Take the median per start, then the mean of the two medians per binary.
Cells below sum the eleven per-query values in milliseconds. Parentheses
give the number of lower candidate latencies. HTTP consumes the complete
JSON response. Owned Rust materializes RDF terms. The ID API consumes
the ID rows. These boundaries have different output costs.

`3a7f6b65` → `f11477ae` isolates the final change. The compact graph
contains 4,109 triples. Padding adds 16,384 disconnected edges. All
queries retain the same answer on both graphs.

| Comparison | Graph | HTTP | Owned Rust | IDs |
| --- | --- | ---: | ---: | ---: |
| `direct` | Compact | 37.026 → 18.979 (11/11) | 27.147 → 11.403 (11/11) | 22.407 → 7.370 (10/11) |
| `direct` | Padded | 91.677 → 18.779 (11/11) | 83.639 → 12.073 (10/11) | 77.371 → 7.465 (11/11) |

The final change improved all ten eligible cases on each graph and API.
Both regressions were on `positive-control`. The compact ID time rose
from 1.837 to 1.858 ms and padded owned time from 3.068 to 3.081 ms.
On the compact graph the 11,966-row `cycle` ID time fell from 2.203
to 1.698 ms. The padded version fell from 5.307 to 1.736 ms. We report
the observed direction even for small differences within likely run noise.

### What changed during development

The first label-only version reduced the compact HTTP sum from 42.779
to 38.217 ms but raised ID latency on `cycle` from 3.598 to 8.818 ms,
`many` from 3.636 to 8.810 ms and `hidden` from 3.618 to 8.769 ms.
The direct early comparison including ordered range reuse put those
three at 2.111, 2.052 and 2.043 ms. This improvement is concentrated.
Adding reuse to the label version won just four of eleven ID cases
on each graph. On the padded graph the early combined change increased
the owned positive control from 3.954 to 3.994 ms.

| Comparison | Graph | HTTP | Owned Rust | IDs |
| --- | --- | ---: | ---: | ---: |
| `labels` | Compact | 42.779 → 38.217 (8/11) | 36.014 → 34.611 (7/11) | 30.955 → 29.796 (8/11) |
| `labels-roots` | Compact | 39.086 → 20.005 (9/11) | 34.517 → 13.717 (6/11) | 29.605 → 9.650 (4/11) |
| `walkB-roots` | Compact | 43.433 → 19.871 (11/11) | 35.122 → 13.282 (11/11) | 30.975 → 9.548 (11/11) |
| `walkB-final` | Compact | 44.154 → 17.820 (11/11) | 35.437 → 11.457 (11/11) | 30.774 → 7.267 (11/11) |
| `labels` | Padded | 159.487 → 40.849 (11/11) | 149.384 → 35.117 (11/11) | 145.878 → 30.146 (11/11) |
| `labels-roots` | Padded | 40.195 → 20.686 (8/11) | 35.368 → 14.016 (5/11) | 30.299 → 9.833 (4/11) |
| `walkB-roots` | Padded | 158.489 → 20.788 (11/11) | 149.500 → 14.079 (10/11) | 144.661 → 9.821 (11/11) |
| `walkB-final` | Padded | 161.005 → 19.009 (11/11) | 153.446 → 12.220 (11/11) | 147.027 → 7.627 (11/11) |

The [raw records](../bench/results/vldb-wave45/) include two generated
oracles and all ten comparisons. `labels` compares `0c98ffee` to
`f8658c20`. `labels-roots` then compares `f8658c20` to `ebf4a7fd`.
`walkB-roots` tests `0c98ffee` directly against `ebf4a7fd`.
`walkB-final` compares the same early baseline with `f11477ae` after
other mainline changes and interface work. Treat that last comparison
as an integration check. Use `direct` for attribution. These are
constructed graphs with many shared tails. The results do not estimate
how often this shape occurs in an external workload.

## Reproduce

Use separate release directories named by `A` and `B`, each holding
`triplelight` and `examples/embedded_bench` from the corresponding
checkout. Build both with `cargo build --locked --release --features
server --bin triplelight --example embedded_bench`. Run this from the
candidate with a new directory for each graph. The archived builds of
the stores used `0c98ffee`.

```bash
set -eu
export RAYON_NUM_THREADS=4
for n in 0 16384
do
  w="$WORK/witness-$n"
  python3 bench/vldb/path_witnesses.py "$w" --noise "$n" --binary "$BUILDER"
  python3 bench/vldb/modes.py "$w/queries" "$w/store" "$w/direct.json" \
    --baseline "$A" --release "$B" --runs 9
  python3 bench/vldb/path_witnesses.py "$w" --noise "$n" --check "$w/direct.json"
  python3 bench/vldb/mode_summary.py "$w/queries" "$w/direct.json"
done
```

The Python oracle independently enumerates endpoint sets before joining,
then compares the full typed bags including empty results and duplicate
projected sources. Rust tests compare the exact ordered pairs over all
512 directed graphs on three vertices, two orientations, two prefix
operators and eight subsets of matching terms (16,384 combinations).
Additional tests cover query budgets, slices and the evaluator fallback.
