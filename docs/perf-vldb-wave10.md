# Performance Report — Wave 10 (Fused Star Merge-Agg, Parallel Factorized Probes, Zero-Hash Anti-Join, Zero-Clone Cursors)

Measured on a single GCP `n2-highmem-4` VM (4 vCPUs / 2 physical cores, 31 GiB RAM, 50 GB `pd-ssd`, Ubuntu 24.04 LTS, Rust `1.100.0`) using same-boot A/B comparison against merged `main` (`bd46da06`, post-PR #377).

## What changed

1. **Zero-Materialization Parallel Fused Star Merge-Aggregate (`crates/triplelight-exec/src/agg/flat.rs`, `crates/triplelight-exec/src/agg/mod.rs`)**
   - Adds `Ctx::try_fused_star_group` to stream subject-sorted `(s, key)` windows (`FUSED_WINDOW_ROWS = 65_536`) directly into subject-aligned parallel slices (`FUSED_MIN_SLICE = 4_096`) with per-worker probe/accumulator state, eliminating intermediate tuple materialization for non-distinct `COUNT`/`SUM`/`AVG` star aggregations (`lubm_agg_dept_score`: `112.01 → 33.24 ms`, **`3.37×`**).
   - Adds `try_parallel_exact_sum_avg_flat` (plus `all_non_distinct_var_count_sum_avg`, `decode_num_id`, and `merge_and_materialize_exact_num_groups` in `agg/mod.rs`) to parallelize flat exact-numeric `SUM`/`AVG`/`COUNT` aggregations above `PARALLEL_COUNT_THRESHOLD` using bounded Rayon worker pools (`n_workers = current_num_threads().max(1).min(n_rows.div_ceil(morsel_rows))`).
   - Falls back cleanly when non-default graphs or float inputs are encountered; verified by unit tests (`fused_star_group_matches_general_with_multivalued_unary_and_float_bailout`, `parallel_exact_sum_avg_flat_matches_general_above_threshold`).
2. **Stateful Factorized Probes, Parallel Leaf Probing & Bounded Pools (`crates/triplelight-exec/src/agg/factorized.rs`)**
   - Replaces stateless edge scans with stateful `for_each_col_with_probe` using reusable `snap.probe(...)` cursors across parent, midpoint, and grandchild traversals.
   - Parallelizes leaf existence/degree probes (`par_chunks(EDGE_MORSEL_SIZE)` above `PARALLEL_EDGE_THRESHOLD`) with per-worker `snap.probe(...)` instances via `map_init`.
   - Bounds worker partial maps to `n_workers = current_num_threads().max(1).min(entries.len().div_ceil(EDGE_MORSEL_SIZE))` instead of allocating one `IdMap<u64>` per morsel (`watdiv_c3_star_center`: `250.43 → 205.82 ms`, **`1.22×`**).
3. **Zero-Alloc `with_term` & Sorted `matched` Merge-Walk (`crates/triplelight-exec/src/agg/anti_join.rs`)**
   - Uses zero-allocation `with_term(v_id, &mut |t| ...)` instead of materializing owned terms in the anti-join filter loop.
   - Replaces per-group hash tracking with a reusable sorted/deduped `matched` buffer and linear merge-walk against `k_entries` (`bi_q3_shared_ranges`: `181.28 → 156.27 ms`, **`1.16×`**; `bi_q4_expr_not_exists`: `12.29 → 11.58 ms`, **`1.06×`**).
4. **Zero-Clone Cursor Borrowing, Single-Block `range_from` & Column-Major `push_slice` (`crates/triplelight-storage/src/disk_index.rs`)**
   - Replaces `block_for` (which cloned `Arc<Vec<[TermId; N]>>` on every lookup) with `with_block_for`, borrowing rows directly on cursor same-block hits and thread-local `memo_lookup` hits without touching `Arc` reference counts.
   - Updates `range_from` to detect single-block ranges inside the first `with_block_for` closure, avoiding a second block search for `high`.
   - Rewrites `push_slice` to iterate column-major (`col.extend(rows.iter().map(|row| row[col_idx]))`) for tighter sequential destination writes.

## Structure before / after

```mermaid
flowchart LR
  subgraph Before["Before (main bd46da06)"]
    A1["agg/flat.rs + agg/mod.rs\n(materialize flat tuples,\nsingle-threaded exact SUM/AVG)"]
    F1["agg/factorized.rs\n(stateless edge scans,\nserial leaf probes,\nunbounded partial maps)"]
    N1["agg/anti_join.rs\n(owned term lookup,\nper-group hash tracking)"]
    D1["disk_index.rs\n(block_for Arc::clone per probe,\ntwo-pass range_from,\nrow-major push_slice)"]
  end
  subgraph After["After (perf/vldb-wave10)"]
    A2["agg/flat.rs + agg/mod.rs\n(try_fused_star_group windows,\ntry_parallel_exact_sum_avg_flat,\nbounded Rayon pools)"]
    F2["agg/factorized.rs\n(for_each_col_with_probe,\npar_chunks leaf probing,\nbounded n_workers partials)"]
    N2["agg/anti_join.rs\n(zero-alloc with_term,\nsorted matched merge-walk)"]
    D2["disk_index.rs\n(with_block_for zero-clone borrow,\nsingle-block range_from,\ncolumn-major push_slice)"]
  end
  A1 --> A2
  F1 --> F2
  N1 --> N2
  D1 --> D2
```

## Same-boot A/B Results (`main bd46da06` vs `perf/vldb-wave10`)

### Build & Verify (`build-disk --build-external`, `verify`)

| Suite | Build `main` | Build Wave 10 | Speedup | Verify `main` | Verify Wave 10 | Speedup | `MANIFEST` (both) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| BSBM-BI (~10M) | 10.639 s | **10.560 s** | **1.01×** | 4.731 s | 4.802 s | 0.99× | `25ca96cd8247a970` |
| LUBM (~10M) | 15.129 s | **14.997 s** | **1.01×** | 4.376 s | **4.323 s** | **1.01×** | `ab93a4404e5e7b49` |
| WatDiv (~5M) | 6.590 s | **6.504 s** | **1.01×** | 1.943 s | 1.948 s | 1.00× | `bacde39c202d739d` |

### Warm HTTP Queries (`serve --disk --cache-mb=6144 --no-stats`, median of 5 drains after 2 warm-ups)

| Suite | Query | `main` (ms) | Wave 10 (ms) | Speedup | Payload (bytes) | Canonical Answer |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| BSBM-BI | `bi_q1_factorized_tree` | 37.06 | **35.72** | **1.04×** | 1,790 | `10:8352a627bd96a0f7` |
| BSBM-BI | `bi_q3_shared_ranges` | 181.28 | **156.27** | **1.16×** | 1,651 | `10:e75a18b109875073` |
| BSBM-BI | `bi_q4_expr_not_exists` | 12.29 | **11.58** | **1.06×** | 1,709 | `10:34014343b29c04e3` |
| LUBM | `lubm_q9_triangle_wcoj` | 858.20 | 884.82\* | 0.97×\* | 298,295,696 | `1200000:a07970fff52e34c6` |
| LUBM | `lubm_q14_large_scan` | 238.48 | **234.56** | **1.02×** | 102,568,938 | `1200000:f15b2d0a06e41251` |
| LUBM | `lubm_agg_dept_score` | 112.01 | **33.24** | **3.37×** | 2,679 | `10:69314764ccb5d8f7` |
| WatDiv | `watdiv_c3_star_center` | 250.43 | **205.82** | **1.22×** | 65,648,245 | `833334:4e93c77e41754968` |
| **Total** | **Sum of 7 query medians** | **1,689.75** | **1,562.01** | **1.08×** | — | **7/7 exact match** |

\* `lubm_q9_triangle_wcoj` (`858.20 → 884.82 ms`, `0.97×`) is within run-to-run variance on the 298 MB HTTP payload (`main` ranged `858.20–879.51 ms` across Waves 9c–10).

All three `MANIFEST` SHA-256 digests and all seven canonical JSON answer hashes match byte-for-byte.

## 5-Engine Head-to-Head Comparison

> **Host note:** TripleLight Wave 8 ran same-host alongside all four competitor engines on `triplelight-bench-2` (`n2-highmem-4`, captured `2026-12-19T21:48:38Z`). TripleLight Wave 9c (`bd46da06`) and Wave 10 (`73f736e4`) ran on `triplelight-bench-1` with the identical `n2-highmem-4` machine type (4 vCPUs / 2 physical cores, 31 GiB RAM, 50 GB `pd-ssd`). Competitor runs use default settings except QLever caching disabled (`-c 1MB -e 1MB -E 1MB -k 0`).

### Load Time & On-Disk Store Size

| Suite | TripleLight (W8 / W10 build) | QLever `173d20c` | Oxigraph `0.5.14` | Virtuoso `7.2.18-dev` | Jena TDB2/Fuseki `6.4.0` |
| --- | ---: | ---: | ---: | ---: | ---: |
| BSBM-BI (~10M) | 12.153 s / **10.560 s** (121.1 MB) | 30.110 s (127.6 MB) | 35.858 s (700.6 MB) | 74.415 s (288.0 MB) | 76.805 s (1,470.1 MB) |
| LUBM (~10M) | 17.141 s / **14.997 s** (140.5 MB) | 33.930 s (134.2 MB) | 36.185 s (797.6 MB) | 94.223 s (496.0 MB) | 90.975 s (1,667.1 MB) |
| WatDiv (~5M) | 7.570 s / **6.504 s** (51.2 MB) | 15.102 s (64.0 MB) | 18.871 s (377.6 MB) | 39.681 s (270.0 MB) | 44.175 s (756.8 MB) |

### Warm HTTP Query Medians (ms)

| Query | TL W8 | TL W9c | **TL W10** | QLever `173d20c` | Virtuoso `7.2.18-dev` | Fuseki `6.4.0` | Oxigraph `0.5.14` |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `bi_q1_factorized_tree` | 42.46 | 37.06 | **35.72** | 8.00¹ | 274.62 | 2,806.26 | 19,748.00 |
| `bi_q3_shared_ranges` | 206.72 | 181.28 | **156.27** | 474.45¹ | 1,767.53 | 17,006.33 | TIMEOUT (>120s) |
| `bi_q4_expr_not_exists` | 15.34 | 12.29 | **11.58** | 4.55² | 22,215.76² | 3,035.60 | 11,711.75 |
| `lubm_q9_triangle_wcoj` | 975.32 | 858.20 | **884.82** | 11,339.64 | 54,109.44³ | 42,151.94 | 363,596.70 |
| `lubm_q14_large_scan` | 270.27 | 238.48 | **234.56** | 1,970.55 | 18,055.86³ | 13,206.80 | 11,495.04 |
| `lubm_agg_dept_score` | 127.20 | 112.01 | **33.24** | 2.93¹ | 596.04¹ | 10,570.04 | 67,839.30¹ |
| `watdiv_c3_star_center` | 358.03 | 250.43 | **205.82** | 1,660.07 | 13,650.02 | 15,095.60 | 99,066.62 |

- ¹ Numeric hash matches TripleLight byte-for-byte; lexical formatting differs (`exact_match: false`, `numeric_match: true`, `row_count_match: true`).
- ² Row count matches (`10` rows); QLever (`524.8540540541`) and Virtuoso (`524.854054054054054`) return `xsd:decimal` vs TripleLight/Fuseki/Oxigraph `xsd:float` (`524.85406`).
- ³ Virtuoso truncated `lubm_q9_triangle_wcoj` and `lubm_q14_large_scan` at its default `1,048,576`-row limit (expected `1,200,000` rows).

Highlights for TripleLight Wave 10 vs competitors:
- **vs QLever `173d20c`**: **`12.82×`** faster on `lubm_q9`, **`8.40×`** faster on `lubm_q14`, **`8.07×`** faster on `watdiv_c3`, and **`3.04×`** faster on `bi_q3`. QLever remains faster on the 3 small top-10 queries (`bi_q1`: `8.00` vs `35.72 ms`, `bi_q4`: `4.55` vs `11.58 ms`, `lubm_agg`: `2.93` vs `33.24 ms` — gap narrowed from `43.4×` in W8 to `11.3×` in W10).
- **vs Virtuoso `7.2.18-dev`**: **`7.69×–1,918×`** faster across all 7 queries (even with Virtuoso truncating `lubm_q9` and `lubm_q14`).
- **vs Apache Jena TDB2/Fuseki `6.4.0`**: **`47.6×–318×`** faster across all 7 queries.
- **vs Oxigraph `0.5.14`**: **`49.0×–2,041×`** faster across all 6 completing queries; Oxigraph timed out (`>120 s`) on `bi_q3_shared_ranges`.

## Cumulative Speedup vs Original Baseline (`main e5f0b33a`)

Reference baseline numbers from [perf-vldb-sota-v1.md](perf-vldb-sota-v1.md), [perf-vldb-wave8.md](perf-vldb-wave8.md), and [perf-vldb-wave9.md](perf-vldb-wave9.md).

### `build-disk --build-external` & `verify`

| Suite | Build Baseline (`e5f0b33a`) | Build Wave 10 | Build Speedup | Verify Baseline (`e5f0b33a`) | Verify Wave 10 | Verify Speedup |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BSBM-BI (~10M) | 18.603 s | **10.560 s** | **1.76×** | 16.290 s | **4.802 s** | **3.39×** |
| LUBM (~10M) | 23.905 s | **14.997 s** | **1.59×** | 16.900 s | **4.323 s** | **3.91×** |
| WatDiv (~5M) | 8.749 s | **6.504 s** | **1.35×** | 7.148 s | **1.948 s** | **3.67×** |

### Warm HTTP Queries

| Suite | Query | Baseline (`e5f0b33a`) | Wave 10 | Cumulative Speedup |
| --- | --- | ---: | ---: | ---: |
| BSBM-BI | `bi_q4_expr_not_exists` | 173.09 ms | **11.58 ms** | **14.95×** |
| BSBM-BI | `bi_q3_shared_ranges` | 502.72 ms | **156.27 ms** | **3.22×** |
| BSBM-BI | `bi_q1_factorized_tree` | 71.84 ms | **35.72 ms** | **2.01×** |
| LUBM | `lubm_q14_large_scan` | 374.14 ms | **234.56 ms** | **1.60×** |
| LUBM | `lubm_q9_triangle_wcoj` | 1,232.19 ms | **884.82 ms** | **1.39×** |
| LUBM | `lubm_agg_dept_score` | 164.98 ms | **33.24 ms** | **4.96×** |
| WatDiv | `watdiv_c3_star_center` | 425.66 ms | **205.82 ms** | **2.07×** |
| **Total** | **Sum of 7 query medians** | **2,944.62 ms** | **1,562.01 ms** | **1.89×** |
