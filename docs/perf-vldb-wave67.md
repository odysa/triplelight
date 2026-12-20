# Wave 67. Reuse ordered path discoveries for membership and projection

A traversal starting at a fixed RDF term often discovers a long sorted run before encountering a smaller ID. That run can answer membership probes directly. Keep the output queue in discovery order, binary-search its increasing prefix and hash only the tail after the first inversion. If the prefix covers a dense interval the scan can skip that interval. A projection of the sole variable can consume the queue as its flat ID column. Aliases, hidden terms and modifiers retain normal projection.

An existential test has a different contract. For a closure over at most eight distinct directed links, take the minimum next ID across oriented PSO and POS probes. This lets [two-ended reachability](perf-vldb-wave43.md) share proofs across all producers without building separate closures for the arms. A sink must be a sink across **every** arm. Output traversals still follow the expression's arm order. Repeated alternatives inside a closure produce a reachable pair once. Two alternatives outside it retain their SPARQL multiplicity.

```mermaid
flowchart TD
  subgraph Before
    B[Alternative step] --> W[General walks and row projection]
  end
  subgraph After
    L[Oriented link plan] --> P[Bound candidate and fixed target]
    P --> M[Minimum over arm probes and shared proofs]
    L --> F[One fixed endpoint]
    F --> Q[Queue with ordered prefix and hashed tail]
    Q --> I[One projected ID column]
    Q --> G[General projection for other shapes]
    X[Wider or nested expressions] --> W2[General walk]
  end
```

## Evidence and limits

One GCP n2-highmem-4, same boot `9384d36d-f88a-4864-9529-5b2fd12be749` throughout the timed comparisons. Rust 1.100.0 release builds with the server feature, four index orders, statistics on and 6,144 MiB cache. Each API used ABBA process order, two warm-ups and seven timed executions per case and start. Each cell sums the per-case mean of two process medians in milliseconds. These are paired synthetic experiments. The number of Rayon workers is a setting, with no claim of scaling. The APIs return different representations.

| Fixture | Workers | HTTP through final byte | Owned Rust | Embedded IDs |
|---|---:|---:|---:|---:|
| 11 union tests | 1 | 254.532 → 7.181 | 298.328 → 2.030 | 281.762 → 1.504 |
| 11 union tests | 4 | 254.845 → 6.770 | 283.715 → 1.820 | 279.365 → 1.546 |
| 15 frontier tests | 1 | 13.528 → 9.921 | 5.868 → 2.708 | 4.181 → 1.354 |
| 15 frontier tests | 4 | 13.528 → 9.815 | 5.426 → 2.740 | 4.078 → 1.354 |

At four workers the union comparison wins 11/11 HTTP and 9/11 in each embedded mode. Nine cases repeatedly test a shared dead component in a 5,122-triple graph. This shape explains the large difference. Both embedded controls slowed down. For example, the single-predicate ID query moved from 0.039 to 0.056 ms and the outer alternative from 0.163 to 0.179 ms. On the 8,899-triple frontier fixture each API wins 14/15. No large-graph coverage or competitive ranking follows from these small controls.

The cumulative pair is `03143b7e` to `bd636e25`. The one-worker ablations use the same binaries at each boundary but independent runs. Each row compares its own two timings.

| Change and fixture | Pair | HTTP | Owned | IDs |
|---|---|---:|---:|---:|
| Union membership, union | `03143b7e → ea70fd11` | 253.423 → 6.962 | 279.775 → 1.985 | 279.246 → 1.304 |
| Ordered queue prefix, frontier | `ea70fd11 → ae8e2c17` | 13.597 → 11.457 | 5.619 → 3.383 | 4.408 → 2.277 |
| Direct endpoint projection, frontier | `ae8e2c17 → bd636e25` | 11.646 → 9.729 | 3.215 → 2.716 | 2.059 → 1.542 |

The integrated code also accepts an empty set of known links for identity tests (`b52938bd`). A missing predicate can still satisfy `*` or `?` at a fixed term. This later change is tested separately and excluded from the timings.

## Memory and answers

The separate traced HTTP checks impose 1 MiB of query working memory. At both worker counts, the union cases went from 9/11 to 11/11 checked answers. `product` and `hidden` now complete with 1,152 rows each. Both builds returned all 15 frontier answers, rejected the two unfiltered guards with HTTP 503 and then served checked recovery queries. The independent [ring diagnostic](../bench/vldb/path_lab.md) returned every one of its 25 small answers. The larger instance moved from 7 to 8 complete answers out of 25 by admitting `choice_product` with 969 rows. The other 17 cases still refused, including four oversized outputs. Query working memory excludes the server cache and runtime.

The [generator](../bench/vldb/path_frontiers.md) independently constructs the edge sets, reachability and typed result bags. Rust tests cover exact traversal order, duplicates, unbound columns, scratch terms and missing links. The [17 reports](../bench/results/vldb-wave67/) can be checked offline with Python 3.10+.

```sh
python3 bench/vldb/check_frontiers.py bench/results/vldb-wave67
python3 -m unittest bench.vldb.test_path_frontiers bench.vldb.test_path_lab bench.vldb.test_path_producers
```

To repeat the timed collection follow the generator commands with `--runs 7` and `RAYON_NUM_THREADS` set to 1 and 4. Use the current checkout for the drivers and the stated revisions for executables.
