# Wave 74. Keep only the edge IDs needed by a path query

An edge whose endpoint passes a reachability test contributes one solution. A query can hide one endpoint, and two different edges can then produce the same visible solution. This is common in property path sequences. Writing the visible ID once for every surviving edge preserves that multiplicity.

```mermaid
flowchart LR
  subgraph Before
    A[Ordered edge matches] --> B[Full binding per edge] --> C[Project and collect IDs]
  end
  subgraph After
    D[Ordered edge matches] --> E{Needed for output or order}
    E -->|One ID| F[Append to final column]
    E -->|Two IDs| G[Append pairs and project in place]
    E -->|General expression| H[Ordinary bindings]
  end
```

A subject scan already groups matches by subject. Object probes can visit a different order. Keep the hidden subject until after sorting when it determines visible order. When only the subject is visible, equal subjects are interchangeable but still produce separate rows. The broad reverse-search fallback reuses the flat join's ID buffer. An interruptible sort polls during key extraction. Without an interrupt no poll counter is needed.

## Paired measurements

These are [12 generated diagnostics](../bench/vldb/path_edges.md) on 172,213 triples. They include a cycle, an absent target, both column orders, one-column projections, an alias, a wide search and a one-step control. A Python reference enumerates 183,040 rows across the suite. The HTTP and both embedded modes agree with its typed bags. Separate Rust tests check row and column order.

One GCE `n2-highmem-4` boot, release builds, statistics enabled, 6,144 MiB cache, one or four Rayon workers. Each mode starts fresh processes in A B B A order. Each start warms twice and records 11 calls per query. Sum the per-query means of the two process medians in milliseconds. Counts show queries with a lower candidate time. The worker count is in the file suffix and was set through `RAYON_NUM_THREADS`.

| Comparison | Workers | HTTP through last byte | Owned Rust | Embedded IDs |
|---|---:|---:|---:|---:|
| `f3a0754a` → `c82503c1` | 1 | 30.292 → 25.973 (9) | 24.039 → 20.021 (9) | 9.465 → 5.762 (11) |
| Same | 4 | 29.287 → 24.673 (11) | 17.865 → 14.212 (9) | 9.525 → 5.274 (12) |
| `f3bfde87` → `c82503c1` | 1 | 25.825 → 25.633 (9) | 20.034 → 19.623 (9) | 5.806 → 5.896 (7) |
| Same | 4 | 25.293 → 24.080 (12) | 14.791 → 14.871 (9) | 5.778 → 5.625 (10) |

The first pair includes compact output and the polling change. The second isolates polling. Its sums are mixed, including slower single-worker IDs and four-worker owned queries. With two starts per arm small differences are descriptive. With four workers `column` alone accounts for 1.755 ms of the 4.251 ms saved on IDs in the full comparison. It projects 81,920 edges to one column. HTTP on the empty `miss` moved from 0.393 to 0.401 ms. These samples measure one generated graph, with no claim of a workload-wide win on other data.

## Query budget

At 1 MiB both thread settings go from 8 to 12 complete answers in the full comparison. The baseline refused `scan`, `subject`, `witness` and `column`. The candidate's successful answers match the same reference. A separate 81,920-pair guard needs at least 1,310,720 bytes for two IDs per row. Both arms return HTTP 503 on that guard and answer `probe` correctly afterward. The limit covers query working memory, excluding the cache and response encoding.

Run `python3 bench/vldb/check_edges.py bench/results/vldb-wave74` to regenerate the graph, queries and typed answers and check the [eight reports](../bench/results/vldb-wave74). The checker validates same-boot timing identities, sample counts, medians, pressure outcomes and the candidate plan annotations. The pressure checks bind the mode executables and oracle by hash. They supply correctness evidence only. The measured branches are isolated descendants of the [two-edge star experiment](perf-vldb-wave73.md). Integration with main passed separate tests.
