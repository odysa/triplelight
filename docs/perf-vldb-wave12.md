# Wave 12 · Reuse predicate columns across SPARQL queries

For a predicate with at most one object per subject, the subject IDs can align
two scans directly. The executor translates each distinct object into a group,
number, mask or subtree weight once per request. This avoids millions of probes
when a query changes its constants but reads the same relationships.

## How it works

```mermaid
flowchart LR
  subgraph Before
    A["PSO for each predicate"] --> B["Seek per subject or merge rows"]
    B --> C["Resolve terms and hash groups"]
  end
  subgraph After
    D["First use"] --> E["Existing scan or cursor"]
    F["Repeated predicate"] --> G{"Complete functional scan fits?"}
    G -->|no| E
    G -->|yes| H["Subject offsets and local object codes"]
    H --> I["Align intervals and skip holes"]
    J["Current request"] --> K["Translate distinct objects"]
    I --> L["Worker-local group totals"]
    K --> L
  end
```

For a subject `s`, let `K[s]` and `V[s]` be local codes or zero for an absent
edge. In an inner join, `s` contributes one row exactly when both codes are
nonzero. Accumulate its translated value into lane `K[s]`. A duplicate subject
in either scan invalidates the partial-function assumption and declines this
path. A tree can multiply incoming weights by the sum of matching child weights
without expanding the join. For exact integer sums an absolute bound must rule
out overflow in every partial sum.

The survivor state is an immutable physical projection of one predicate.
It contains no query text, constants, filters or answers. Concurrent readers can
fall back while a single builder validates the entire scan. A touched overlay
predicate bypasses its base column. A cancelled builder publishes nothing.

- At least 4,096 rows, subject span at most 1.25 times row count, at most
  262,144 distinct objects, up to 256 directory entries per snapshot.
- Four bytes per subject slot and eight bytes per distinct object plus one
  missing lane. For `s` cache shares the projection allowance is
  `cache / (s × (s + 1))`, taken from PSO. Four orders and no named graphs give
  seven shares and about 110 MiB at 6,144 MiB. This bounds retained payload.
  Temporary construction buffers, query work and allocator overhead also affect RSS.
- Requests with a working-memory budget skip column construction and use.
  For a selective existence test involving 4–64 groups, a separate optimization
  visits only relevant hubs and represents membership in one word per hub when
  exact prefix counts favor that direction. Cursor traversal is also faster for
  ordinary multiple-value predicates. The revision comparison includes all three changes.

## Same-boot comparison with optimizer statistics

A is `ffbabbe2` and B is `aeb55b45`. Both include the multiway intersection
fix. The same example source was compiled against both revisions. Both programs
used Rust 1.100.0 release builds on the same GCP `n2-highmem-4` boot as
[Wave 11](perf-vldb-wave11.md), with four vCPUs, 31 GiB RAM and a 50 GB SSD.
Each mode ran A, B, B, A sequentially on the same immutable four-order bases.
The embedded database used a fresh copy per process. Each process finished
building statistics before its first measured request.

Each cell gives A → B in milliseconds. The number per revision is the mean of
two fresh-process medians, each with two warm-ups and five timed queries.
HTTP includes the complete JSON response. Owned includes parsing, planning,
execution and producing RDF terms through `Database::query`. IDs uses
`Database::read().query_ids`. Both embedded paths consume the returned rows.
Validation, JSON export for checking and result destruction are outside the
embedded timer. These modes perform different amounts of work.

| Synthetic stress case | Rows | HTTP ms | Embedded owned ms | Embedded IDs ms |
|---|---:|---:|---:|---:|
| `bi_q1_factorized_tree` | 10 | 35.82 → 6.19 | 38.19 → 4.86 | 38.17 → 4.63 |
| `bi_q3_shared_ranges` | 10 | 155.39 → 36.86 | 170.10 → 36.50 | 169.15 → 35.74 |
| `bi_q4_expr_not_exists` | 10 | 11.23 → 5.36 | 10.88 → 4.37 | 10.77 → 4.69 |
| `lubm_q9_triangle_wcoj` | 1,200,000 | 860.21 → 833.47 | 601.33 → 602.42 | 153.06 → 154.03 |
| `lubm_q14_large_scan` | 1,200,000 | 241.02 → 241.01 | 96.76 → 98.81 | 9.96 → 10.05 |
| `lubm_agg_dept_score` | 10 | 28.39 → 2.86 | 27.75 → 1.80 | 28.01 → 1.71 |
| `watdiv_c3_star_center` | 833,334 | 202.08 → 204.04 | 118.29 → 116.82 | 57.53 → 56.79 |
| Sum of medians | | 1,534.13 → 1,329.80 | 1,063.32 → 865.58 | 466.64 → 267.63 |

The seven typed answers agreed across both binaries and all three modes,
including the order for the deterministic ORDER BY cases. Large scans and
triangle results dominate the sum. Small differences between the two fresh
starts are insufficient to establish a general win or regression. These are
operator stress cases, not a full benchmark-suite score.

See the [runner and reproduction commands](../bench/vldb/README.md#compare-http-and-embedded-rust)
and the full samples for [BSBM-like](../bench/results/vldb-wave12/bsbm.json),
[LUBM-like](../bench/results/vldb-wave12/lubm.json) and
[WatDiv-like](../bench/results/vldb-wave12/watdiv.json) inputs.
Each JSON file includes executable and query hashes, the manifest identity,
first and second requests, all timed samples and separate embedded drop times.

## Admission cost and parameter changes

This separate HTTP experiment used `89ccf5ad` → `f5a5cf15`, before the
independent multiway correction. Optimizer statistics were off. The same
seven answer digests match the corrected run above. Server starts and
repetitions followed the same ABBA pattern. Each row shows average first
and second request latency, then the mean of warm medians. Requests share a
server within each dataset in the order shown. Peak RSS is the larger process
high-water mark so far, rounded to MiB. It is cumulative within that dataset.

| Query | First ms | Second ms | Warm ms | Peak RSS MiB |
|---|---:|---:|---:|---:|
| `bi_q1_factorized_tree` | 86.61 → 64.85 | 38.12 → 58.97 | 36.54 → 6.05 | 162 → 228 |
| `bi_q3_shared_ranges` | 203.02 → 166.92 | 150.52 → 72.60 | 158.09 → 35.82 | 282 → 334 |
| `bi_q4_expr_not_exists` | 21.71 → 14.13 | 11.28 → 19.14 | 11.17 → 5.58 | 282 → 350 |
| `tree_CA` | 36.19 → 5.70 | 37.45 → 5.02 | 36.43 → 5.63 | 284 → 362 |
| `range_overlap` | 164.26 → 39.50 | 165.56 → 36.30 | 159.01 → 36.43 | 305 → 394 |
| `anti_type31` | 10.25 → 3.80 | 10.95 → 3.48 | 9.90 → 3.85 | 305 → 394 |
| `lubm_q9_triangle_wcoj` | 1,001.64 → 1,048.49 | 837.58 → 871.01 | 856.11 → 844.26 | 471 → 470 |
| `lubm_q14_large_scan` | 251.46 → 236.98 | 249.38 → 230.85 | 232.11 → 249.99 | 471 → 469 |
| `lubm_agg_dept_score` | 44.87 → 45.73 | 28.25 → 22.78 | 27.59 → 2.76 | 471 → 469 |
| `watdiv_c3_star_center` | 275.29 → 272.87 | 196.60 → 200.37 | 203.05 → 203.22 | 276 → 280 |

The first repeated tree and anti-join requests can pay more than their
baseline counterparts while the engine builds columns. Their warm medians
alone would overstate the gains for short sessions. The BSBM-like process
also reached a higher peak RSS. The large scan was slower in this run and
effectively tied in the statistics-enabled run. None of those costs are
subtracted from the recorded samples.

The additional tree query substitutes Canada for the US, the range query
uses overlapping windows and the anti-join changes the product type from 0
to 31. The first request for each new parameter set benefits from the
preceding workload. See [their definitions](../bench/vldb/paired.py) and
[all samples](../bench/results/vldb-wave12/reuse.json).
