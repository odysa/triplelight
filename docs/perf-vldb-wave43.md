# Wave 43 · Reuse path membership proofs across bindings

A path filter with many input rows often needs a yes or no for each
row and the same target. Several inputs can enter the same cycle. An
early exit proves that one source succeeds, but an interrupted search
cannot label all other visited vertices as successes or failures.

```mermaid
flowchart TD
  subgraph Before
    A[Bound input row] --> B[Enumerate reachable endpoints]
    B --> C[Match the fixed endpoint]
  end
  subgraph After
    D[Binding stream] --> E{Known answer for the source}
    E -->|No| F[Interleave forward DFS with reverse discovery]
    F --> G[Record successful routes or completed dead components]
    G --> H[Keep matching input rows in place]
    E -->|Yes| H
  end
```

Reverse discovery certifies sources that have a route to the target.
Failed forward components close at a lowlink root. A source equal to
the target still needs a nonempty return for `+`. Once the reverse
search finishes its marks are sufficient for every remaining binding.
Repeated bindings survive with their original multiplicities. The
evaluator falls back when a row needs endpoint enumeration.

A first index shortcut skips a range of proven sinks after seeking to
the next source. A second skips internal edges of a dense active ID
range only after the frame reaches the DFS root. It checks distinct
cardinality against the inclusive span. Neither shortcut skips the
target. The [controls and related work](../bench/vldb/path_membership.md)
give the cases, budget assumptions and limits of the contribution.

## Measurements

Two separate ABBA comparisons use the same baseline `46ea9c7b`.
`search` is `59acd766`, with shared proofs. `interval` is `0268a66c`,
which adds the two shortcuts. The latter implementation was integrated
with the later working-set changes in `e8c16974`. The table describes
the isolated revisions. The two B columns in different comparisons
are not paired against each other.

Each cell sums 14 query latencies in milliseconds. For each query we
average the two process medians after two warmups and 17 measured calls
per start. The HTTP timer includes the last byte. Decoded Rust includes
owned terms. IDs use a separate embedded API. All three return and
check the complete answer. All eight [raw reports](../bench/results/vldb-wave43)
match the independent generated bags, query digests and store manifests
within each fixture. These are small unbudgeted controls.

| Implementation | Fan-in | Threads | HTTP A → B | Decoded A → B | IDs A → B |
|---|---:|---:|---:|---:|---:|
| search | 192 | 1 | 9.289 → 7.152 | 2.915 → 0.948 | 3.083 → 0.846 |
| search | 192 | 4 | 9.291 → 7.159 | 3.412 → 1.222 | 3.399 → 0.890 |
| search | 1,024 | 1 | 12.001 → 7.479 | 5.607 → 1.241 | 5.778 → 1.385 |
| search | 1,024 | 4 | 12.434 → 7.475 | 6.084 → 1.489 | 5.961 → 1.157 |
| interval | 192 | 1 | 9.155 → 7.014 | 3.409 → 1.358 | 3.351 → 1.273 |
| interval | 192 | 4 | 9.806 → 7.361 | 3.435 → 1.385 | 3.121 → 0.843 |
| interval | 1,024 | 1 | 12.727 → 7.375 | 6.174 → 0.929 | 6.090 → 1.137 |
| interval | 1,024 | 4 | 12.489 → 7.303 | 6.140 → 1.189 | 6.041 → 1.344 |

The wide four-thread interval comparison got most of its HTTP savings
from two 54-row queries. Inverse fell from 2.210 to 0.567 ms and
reversed from 2.159 to 0.542 ms. The single-source dense miss regressed
from 0.411 to 0.440 ms. Search alone had two HTTP regressions in this
setting. The samples quantify within-process variability with only
two starts per arm. The fixtures do not represent an entire graph
workload or a comparison with another engine.

## Reproduce

One n2-highmem-4 boot, Rust 1.100.0 release builds with the server and
embedded example, 6,144 MiB cache, statistics on. Generate each fixture
once using the baseline. In the [driver instructions](../bench/vldb/path_membership.md)
set `RAYON_NUM_THREADS` to 1 or 4, use the default 128 items and depth 96,
and set `--fan-in` on `prepare` to 192 for normal or 1,024 for wide.
Set `--runs 17` on `modes.py`. Reuse the same prepared directory for
both comparisons and run `verify` on each report.
