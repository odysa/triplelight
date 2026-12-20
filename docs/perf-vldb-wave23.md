# Wave 23 · Evaluate grouped slices before constructing rows

For 18 synthetic SELECTs on 80,000 products and 1.6 million reviews,
the sum of HTTP query medians fell from 385.89 to 155.55 ms. The
corresponding sum for owned Rust results fell from 366.90 to 134.08 ms.
One negative control still accounts for 44% of the new HTTP sum.
These queries share a graph and a common subplan. The sum describes
this workload mix only.

## Group state and evaluation order

```mermaid
flowchart TD
  subgraph Before
    A[Two conditional counts per group] --> B[Construct full rows for alias and HAVING cases]
    B --> C[Compute a score for every group]
    C --> D[ORDER BY and slice]
    A --> E[Earlier direct score expression shortcut]
  end
  subgraph After
    F[Two counts in one word when safe] --> G[Evaluate count-only tests]
    G --> H[Order by group key]
    G --> I[Order by score or its name]
    H --> J[Compute scores for selected prefix]
    I --> K[Reuse eligible scores and rejected pairs]
    K --> L[Rank compact score slots]
    J --> M[Construct prefix rows]
    L --> M
  end
```

[Wave 18](perf-vldb-wave18.md) shared scores across equal count pairs
when the ordering expression was repeated verbatim. A fresh alias can
also supply a sort key. When the sort uses only the group term, no
score can change membership in the requested prefix. Evaluate the
numeric expression only after that selection. Keep the original
evaluator for errors and unbound results.

A deterministic HAVING expression that reads only the aggregate slots
of one side sees the same binding for every occurrence of that count.
Each side can reuse up to 4,096 boolean decisions. The score table
distinguishes rejected pairs from unbound scores. Of 4,096 memo slots,
256 are directly indexed by counts below 16. Large counts keep their
full width. Exhausting the memo capacity shares less work without
discarding groups. Per-group storage still grows with the input.
A key-dependent HAVING, volatile expression, explicit query memory
budget or requested prefix above 512 rows keeps the general path.

For aligned predicate columns, a value edge contributes either zero or
one to each half of a 64-bit word, including overlap. A key occurs at
most once per subject. The number of value edges therefore bounds both
the per-key count and all its partial sums. When that bound fits in
32 bits, addition cannot carry into the other half. The ordinary
aggregation path remains available when this proof does not apply.
Dense and sparse differential tests include 15 and 16, overlapping
ranges, arithmetic errors, alias references and mixed sort directions.

## Results in milliseconds

On one GCP `n2-highmem-4` boot with four vCPUs on two physical cores,
31 GiB RAM, 50 GB SSD and Ubuntu 24.04, compare release builds
`7f84ea8e` and `7960044d` using Rust 1.100.0. The same four-order
snapshot, 6,144 MiB cache, statistics and four Rayon workers serve
both builds. Each mode uses four fresh processes in ABBA order. Each
cell averages the two per-process medians after two warmups and 17
timed executions per query. HTTP drains the JSON body. Owned Rust
materializes RDF terms. The ID arm visits result IDs. All 18 ordered
typed answers agree across builds and modes in the
[paired report](../bench/results/vldb-wave23/packed.json). Peak HTTP
server RSS was 227.2 and 224.6 MiB. This is a development comparison
with two process starts per build. No timing is a cold-cache claim.

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| bi_q3_shared_ranges | 10 | 5.034 → 4.059 | 4.404 → 3.046 | 4.436 → 3.044 |
| range_overlap | 10 | 5.012 → 3.985 | 4.470 → 3.033 | 4.347 → 3.035 |
| reversed | 20 | 4.977 → 4.066 | 4.521 → 3.131 | 4.462 → 3.100 |
| single | 11 | 4.555 → 3.650 | 4.035 → 2.594 | 4.016 → 2.550 |
| product_first | 10 | 17.011 → 4.546 | 15.577 → 3.484 | 16.064 → 3.473 |
| sum | 10 | 5.170 → 4.267 | 4.596 → 3.182 | 4.571 → 3.168 |
| decimal | 10 | 4.909 → 4.058 | 4.388 → 3.001 | 4.466 → 2.989 |
| error | 10 | 5.533 → 4.537 | 4.845 → 3.516 | 4.940 → 3.584 |
| product | 10 | 5.150 → 4.239 | 4.697 → 3.206 | 4.782 → 3.258 |
| decimal_offset | 10 | 4.984 → 4.127 | 4.516 → 3.037 | 4.550 → 3.156 |
| having | 10 | 41.870 → 4.080 | 40.584 → 2.770 | 41.346 → 2.846 |
| named_score | 10 | 17.853 → 4.129 | 16.312 → 2.988 | 17.077 → 3.055 |
| key_offset | 27 | 17.318 → 4.769 | 15.589 → 3.664 | 16.410 → 3.696 |
| key_desc | 10 | 49.774 → 20.033 | 48.610 → 19.504 | 49.255 → 19.759 |
| key_error | 10 | 19.639 → 4.709 | 17.963 → 3.394 | 18.636 → 3.558 |
| count_window | 10 | 74.960 → 4.265 | 73.473 → 2.986 | 74.802 → 3.083 |
| count_error | 0 | 33.242 → 3.240 | 31.567 → 2.082 | 32.070 → 2.127 |
| key_having_control | 10 | 68.894 → 68.796 | 66.752 → 65.461 | 68.157 → 66.063 |
| Sum | | 385.886 → 155.554 | 366.900 → 134.079 | 374.388 → 135.545 |

The [five-query control](../bench/results/vldb-wave23/control.json)
uses seven timed executions. Its queries overlap the larger suite.

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| bi_q3_shared_ranges | 10 | 5.189 → 4.409 | 4.416 → 2.966 | 4.483 → 2.978 |
| range_overlap | 10 | 4.819 → 4.122 | 4.476 → 2.941 | 4.507 → 3.007 |
| reversed | 20 | 5.171 → 4.126 | 4.504 → 2.969 | 4.491 → 3.068 |
| single | 11 | 4.565 → 3.683 | 4.121 → 2.447 | 4.039 → 2.542 |
| product_first | 10 | 17.032 → 4.657 | 15.917 → 3.480 | 16.458 → 3.566 |
| Sum | | 36.776 → 20.997 | 33.435 → 14.803 | 33.978 → 15.161 |

## Earlier experiments

The runs below share the graph, queries, answers and boot. Each uses
its own baseline. In particular, the direct table alone did not produce
a consistent gain. The final comparison also includes packed accumulation
and starts from a newer baseline with aligned predicate columns. These
experiments cannot isolate a marginal effect for every component.

| Experiment | Revisions | Timed per start | HTTP sum ms | Shared ranges ms |
|---|---|---:|---:|---:|
| [Delayed projection](../bench/results/vldb-wave23/screen.json) | `26233c90` → `449678f4` | 9 | 395.17 → 180.40 | 5.705 → 5.972 |
| [Memoized rejection](../bench/results/vldb-wave23/memo.json) | `05de8020` → `3255df46` | 9 | 373.83 → 162.16 | 4.731 → 4.990 |
| [Small pairs](../bench/results/vldb-wave23/direct.json) | `05de8020` → `2627ecf2` | 15 | 377.36 → 174.17 | 4.687 → 5.504 |

## Reproduction

Follow the [mode setup](../bench/vldb/README.md#compare-http-and-embedded-rust)
with the synthetic `bsbm.nt` base and the two release directories.
Keep all input files and binaries fixed for one comparison.

```sh
export RAYON_NUM_THREADS=4
python3 bench/vldb/modes.py synthetic:grouped-slices "$base" packed.json \
  --baseline baseline --release candidate --runs 17
python3 bench/vldb/modes.py synthetic:rankings "$base" control.json \
  --baseline baseline --release candidate --runs 7
python3 bench/vldb/mode_summary.py synthetic:grouped-slices packed.json \
  --reference bench/results/vldb-wave23/screen.json
python3 bench/vldb/mode_summary.py synthetic:rankings control.json
```
