# Wave 73. Restrict a join by its path witnesses

A query may ask for items whose labels reach a fixed target through an arbitrary number of steps. The engine can work backward from the target and use the surviving labels during the join. **An existence test, a projected path and a repeated alternative have different multiplicities.** The consumer must preserve the distinction even if the results look identical after projection.

## When the rewrite applies

| Shape | Safe reduction | Information that must survive |
|---|---|---|
| A source in a BGP feeds a nullable path and a suffix with a fixed target | Propagate viable middle terms backward before expanding the sources | Every producer occurrence and every matching middle term |
| A union of directed links followed by a test | Limit each arm to matching endpoints | Repeated arms and overlap between arms in expression order |
| Independent triple patterns with one filtered edge | Count viable edges before loading the independent factors | The original nested-loop order and full Cartesian multiplicity |
| Two edges share a center and a leaf has a path restriction | Seek centers using viable leaves and probe the companion edge | The plan's order within each center and repeated hidden values |

```mermaid
flowchart TB
  subgraph Before
    A[Graph pattern or link union] --> B[Intermediate bindings]
    B --> C[Path expansion and suffix test]
  end
  subgraph After
    D[Fixed target] --> E[Bounded reverse search]
    E --> F{Usable proof}
    F -->|No| G[General evaluation]
    F -->|Yes| H[Ordered source or endpoint probes]
    H --> I[Replay surviving witnesses and companion bindings]
    I --> J[Projection]
  end
```

[Witness propagation](../crates/triplelight-exec/src/path/sequence/witness/mod.rs) labels a vertex with one known middle term until two distinct terms meet. A label can change at most twice. Shared discovery only proves which starts can succeed. Ambiguous starts still enumerate their witnesses, using the [ordered replay rules](perf-vldb-wave45.md). Restricting the [producer](../crates/triplelight-exec/src/path/sequence/witness/producer.rs) does not turn it into a set. Inside a closure, visiting a vertex twice produces no second endpoint. Outside it, a repeated alternative contributes another bag occurrence.

The source proof needs a fresh middle variable. It bounds labels by the smallest available incident predicate range and charges memory and edge visits. The product and star operators decline broad or skewed candidates. A missing step can still succeed by identity in a nullable path. The integration includes the [Wave 67](perf-vldb-wave67.md) missing-predicate tests and retains every occurrence of a known alternative.

## Experiments

These are **four separate comparisons** on one GCP n2-highmem-4 boot. Each uses 1 or 4 Rayon workers, 6,144 MiB cache, statistics on, and ABBA process order per mode. Each process warms a query twice and times eleven requests. The table sums the means of paired process medians in milliseconds. Parentheses count lower per-query means. HTTP drains each response. Owned Rust returns decoded terms. Embedded IDs return encoded results. The 31 generated cases have 27,332 expected rows across the four fixtures.

| Comparison | Threads | HTTP | Owned Rust | Embedded IDs |
|---|---:|---:|---:|---:|
| Source | 1 | 26.585 → 7.068 (8/9) | 20.367 → 2.039 (8/9) | 19.575 → 1.569 (8/9) |
| Source | 4 | 26.542 → 7.161 (8/9) | 20.058 → 1.922 (8/9) | 19.396 → 1.429 (9/9) |
| Alternatives | 1 | 4.852 → 3.879 (3/3) | 4.055 → 3.256 (2/3) | 1.533 → 0.684 (2/3) |
| Alternatives | 4 | 5.038 → 4.591 (2/3) | 3.171 → 2.351 (2/3) | 1.547 → 0.696 (3/3) |
| Product | 1 | 5.664 → 4.054 (6/7) | 1.931 → 0.651 (5/7) | 1.784 → 0.465 (5/7) |
| Product | 4 | 5.622 → 4.144 (5/7) | 2.057 → 0.785 (5/7) | 1.942 → 0.484 (6/7) |
| Star | 1 | 17.635 → 6.642 (10/12) | 10.198 → 0.931 (10/12) | 10.272 → 0.626 (12/12) |
| Star | 4 | 17.501 → 6.201 (12/12) | 10.002 → 0.818 (10/12) | 10.107 → 0.623 (12/12) |

The source product and its hidden-middle variant drive most of the source savings. In the four-worker run the ineligible source control rose from 1.491 to 2.520 ms over HTTP. The unfiltered alternatives case returned 21,126 rows and rose from 3.278 to 3.710 ms over HTTP, while the four-row filtered version fell from 1.317 to 0.465 ms. The broad and skewed product controls slowed over HTTP. For stars the largest changes occur when the restrictive leaf appears late. The eight-row late case took 3.353 → 0.023 ms in IDs. Treat microsecond-scale differences from two starts per binary cautiously.

| Fixture | A | B | Triples | 1 MiB HTTP completion at both thread counts |
|---|---|---|---:|---|
| Source | `bd636e25` | `47952d8f` | 3,153 | 7/9 → 9/9 |
| Alternatives | `ca7c284d` | `5a0ee3d4` | 12,180 | 1/3 → 3/3 |
| Product | `5a0ee3d4` | `3f6fdab4` | 29,740 | 6/7 → 7/7 |
| Star | `3f6fdab4` | `f3a0754a` | 116,237 | 10/12 → 12/12 |

The first baseline reuses the Wave 67 executable. The alternatives baseline also contains intervening work. The product and star comparisons reuse each preceding candidate. The timings refer to these incremental builds. The combined revision `204bd003` also encapsulates replay and preserves the newer nullable behavior. No aggregate speedup is inferred for the combined revision or for WDBench.

## Reproduce

Run from the repository root. The [offline check](../bench/vldb/check_witness.py) generates graphs, query bytes and expected typed bags. It checks the paired executables and timings, successful responses, refusal controls and subsequent recovery requests in the [raw reports](../bench/results/vldb-wave73/). It also repeats the lab checks on a second graph size. Keep the Wave 67 result directory beside Wave 73.

```sh
python3 bench/vldb/check_witness.py bench/results/vldb-wave73
python3 bench/vldb/check_frontiers.py bench/results/vldb-wave67
python3 -m unittest discover -s bench/vldb -p 'test_path*.py'
```

For a new run, follow the [mode setup](../bench/vldb/README.md#compare-http-and-embedded-rust), [source and product generators](../bench/vldb/path_producers.md), [ring lab](../bench/vldb/path_lab.md) and [two-edge star controls](../bench/vldb/path_stars.md). Use the driver from this revision with both executables. For each thread count set `RAYON_NUM_THREADS`, create fresh stores with A, run `modes.py` with `--runs 11`, and run separate traced HTTP tests at `--memory-mib 1`. The alternatives timing selects only `alternatives`, `alternatives_exit` and `point` from the 320-node pressure ring. Both small-ring comparisons returned all 25 results. On the larger ring, 8 of 25 became 11 at the source step and 11 became 13 at the alternative step. The other twelve still exceeded the query budget and the point probe recovered after every refusal.
