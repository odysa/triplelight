# Wave 55 · DISTINCT across projection and grouping

On a generated graph with 120,000 subjects, the sum of 19 warm HTTP query medians fell from **1,000.10 to 575.16 ms** using four workers. The sum for decoded Rust results fell from **1,023.03 to 532.08 ms**. The input has frequent duplicate projections, repeated groups, and a small number of distinct values. These properties matter for the result.

## Where an exact key lives

```mermaid
flowchart TB
    subgraph Before
      A[Graph pattern] --> B[Build projected keys]
      B --> C[Keep a hash set of owned keys]
      C --> D[Materialize projected rows]
      E[Each input group] --> F[Distinct solution set and separate value sets]
    end
    subgraph After
      G[Graph pattern] --> H{Do projected variables identify every edge?}
      H -->|Yes| I[Project directly and permute a complete row in place]
      H -->|No| J[Borrow exact keys from retired rows]
      J --> K[Keep first occurrence in input order]
      L[First solution of each group] --> M[Borrow key or own a partial tuple]
      M --> N[Open a set only at the second distinct solution]
      L --> O[Track each distinct value aggregate independently]
    end
```

A single empty input and a set of stored triples give a useful guarantee. For a basic graph pattern, a complete variable mapping determines one triple for each conjunct. A filter can only remove mappings. Hidden witnesses, dropped pattern variables, triple terms and active graph views prevent this shortcut. A projected-away variable can still distinguish two solutions before projection. The count of distinct solutions also differs from the count of distinct values of one expression.

When a key is needed, the flat executor can overwrite retired input slots in physical slot order. The materialized path keeps the first row of each equivalence class using borrowed IDs, marking duplicates before any row moves. Hash collisions still require full ID equality. The grouped executor assigns encounter-order positions. Contiguous keys borrow a slice, sparse pairs use two inline IDs, and wider sparse keys use an exact gathered tuple. The existing charge for a borrowed key remains conservative. Group order matters when a surrounding slice has no explicit sort. The uniqueness shortcut preserves that order.

## Paired evidence

One Ubuntu 24.04 GCP `n2-highmem-4` boot with four vCPUs on two cores, 31 GiB of RAM and a 50 GB SSD. Rust 1.100.0 release builds use the same four-order store in each comparison, statistics on and a 6,144 MiB cache. For each mode the process order is ABBA. Each query gets two warmups and five timed calls per process. We average the two process medians per build and sum across queries. HTTP includes the final JSON byte. Rust consumes owned terms or internal IDs. Neither embedded time includes export, validation or destruction. This is a development measurement with two starts per build.

All seven [paired reports and their oracles](../bench/results/vldb-wave55/) agree on every independently generated typed bag. The 126 query instances include repeated controls. The HTTP RSS columns give the largest process high-water marks across each arm including other queries in that process.

| Report | Versions | Queries | HTTP ms | Owned ms | IDs ms | HTTP peak MiB |
|---|---|---:|---:|---:|---:|---:|
| plain | A → B | 16 | 776.99 → 545.96 | 802.04 → 497.99 | 803.49 → 489.86 | 214.3 → 201.2 |
| output | A → B | 18 | 875.41 → 606.27 | 937.99 → 601.89 | 862.47 → 532.21 | 222.8 → 230.4 |
| large | A → B | 16 | 3,490.46 → 2,408.09 | 3,588.38 → 2,399.92 | 3,614.17 → 2,356.60 | 591.7 → 571.9 |
| group | B → C | 19 | 697.04 → 677.06 | 663.73 → 655.07 | 650.51 → 650.83 | 231.2 → 229.1 |
| pair | C → D | 19 | 674.37 → 583.50 | 647.79 → 557.13 | 640.54 → 548.44 | 229.4 → 229.3 |
| combined | A → D | 19 | 1,012.92 → 585.31 | 1,064.70 → 566.67 | 1,046.73 → 555.76 | 216.8 → 229.1 |
| parallel | A → D | 19 | 1,000.10 → 575.16 | 1,023.03 → 532.08 | 1,038.15 → 541.95 | 273.9 → 282.4 |

The baselines and variants are A `706ed0ad`, B `45d59eae` (solution and projection changes), C `9a6d33f5` (borrow contiguous group keys and skip unused value sets) and D `d8fbc882` (inline sparse pairs and reuse adjacent count IDs). Each row is its own paired run. Changes after D integrate the branch with main and share test helpers.

The four-worker comparison improves 16 of 19 HTTP queries, 18 owned and 17 ID queries. HTTP `filter` fell from 87.10 to 15.75 ms, `groups` from 30.42 to 10.80 ms, and `singleton-sparse` from 120.63 to 53.06 ms. HTTP `index` rose from 0.450 to 0.484 ms, `scalar` from 0.486 to 0.530 ms and `sparse` from 10.811 to 10.986 ms. The extra peak memory in this comparison is 8.5 MiB. The group-only and pair-only ID comparisons improve just 5 and 6 of 19 queries respectively. Much of the latter gain comes from `singleton` and `singleton-sparse`. The full 120,000-row `complete-all` projection in the separate output run took 43.61 → 22.39 ms over HTTP and 22.87 → 2.14 ms in ID mode.

## Reproduce

Use [the generated DISTINCT driver](../bench/vldb/distinct_tuples.md) from D or later with each pair of release directories. Set `RAYON_NUM_THREADS=1` except for `parallel`, which uses 4. Use `--items 120000 --runs 5` except for `large`, which uses 480,000 items. Add `--full-projections` only for `output` and `--group-controls` only for the last four rows. These repetitions do not establish the independent six-block comparison in the evaluation plan.
