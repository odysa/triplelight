# Performance Report — Wave 8 (Parallel Deterministic Stats, Chunk-Queue JSON, Zero-Alloc Decode/Scan, Wide-Table Fast Decode)

Measured on a single GCP `n2-highmem-4` VM (4 vCPUs, 31 GiB RAM, 50 GB `pd-ssd`, Ubuntu 24.04 LTS, Rust `1.100.0`) using same-boot A/B comparison against merged `main` (`39cedd0b`, post-PR #373).

## What changed

1. **Parallel Deterministic Statistics & Encapsulation (`crates/triplelight-plan/src/stats.rs`, `crates/triplelight-plan/src/stats_tests.rs`, `crates/triplelight-storage/src/disk_snapshot/mod.rs`, `crates/triplelight-core/src/storage.rs`)**
   - Parallelizes `Stats::from_snapshot` / `from_shard_scans` across fixed subject-aligned SPO shards using `std::thread::scope` with deterministic, invariant-preserving Misra-Gries merge.
   - Encapsulates `Property` frequencies/subjects behind narrow methods and splits `persist_tests` into `stats_tests.rs` (keeping `deslop-please` clean).
2. **Chunk-Queue Streaming JSON, Direct Ordered Write & Alloc-Free CSV (`crates/triplelight-exec/src/results.rs`, `src/bin/server.rs`, `crates/triplelight-storage/src/lazy_dictionary.rs`)**
   - Adds `IdsJsonStream::next_chunks` so the server's `JsonBody` streams chunks directly without a full-window join.
   - Writes ordered `rows_json_sorted_1col` directly to output buffers.
   - Adds galloping lookup for unsorted `LazyIndex::with_ids`.
   - Removes per-cell `String` allocation in `serialize_csv`.
3. **Zero-Alloc Block Decode, Split Cached/Uncached Range Scans & MRU Memo (`crates/triplelight-storage/src/block_codec.rs`, `crates/triplelight-storage/src/disk_index.rs`, `crates/triplelight-storage/src/store.rs`)**
   - Adds `block_codec::decode_into` with hoisted overflow checks, byte-width fast paths, and split refill loops.
   - Adds `DiskIndex::read_block_into`, cached `scan_range_into`, and `scan_range_into_uncached`, plus scratch `first_keys` reuse and MRU `BLOCK_MEMO` promotion.
4. **Wide-Table Fast Decode & Scratch Reuse (`crates/triplelight-storage/src/store/packed_ids.rs`, `crates/triplelight-storage/src/store/wide_tables.rs`, `crates/triplelight-exec/src/bgp/flat.rs`, `src/embedded.rs`)**
   - Optimizes `PackedIds::decode_block` and adds `RangeFit` classification.
   - Eliminates ranged-column double-decoding in `Scan::next_dense_batch` (single-decode fast path) and removes per-block `sel`/`flat` allocations via scratch reuse in `evaluate_wide`.

## Structure before / after

```mermaid
flowchart LR
  subgraph Before["Before (main 39cedd0b)"]
    S1["stats.rs\n(single-threaded scan +\nexposed Property fields +\ninline persist_tests)"]
    R1["results.rs -> server.rs\n(full-window JSON join,\nper-cell CSV String alloc)"]
    D1["block_codec / DiskIndex\n(allocating decode,\nno cached/uncached split)"]
    W1["wide_tables.rs\n(double-decoded ranged cols,\nper-block sel/flat allocs)"]
  end
  subgraph After["After (perf/vldb-wave8)"]
    S2["stats.rs + stats_tests.rs\n(parallel SPO-shard scans,\ndeterministic Misra-Gries merge,\nencapsulated Property API)"]
    R2["results.rs -> server.rs\n(IdsJsonStream::next_chunks,\ndirect sorted 1-col JSON,\nalloc-free CSV)"]
    D2["block_codec / DiskIndex\n(decode_into, cached scan_range_into,\nscan_range_into_uncached,\nMRU BLOCK_MEMO)"]
    W2["wide_tables.rs / packed_ids.rs\n(RangeFit, single-decode\nScan::next_dense_batch,\nevaluate_wide scratch reuse)"]
  end
  S1 --> S2
  R1 --> R2
  D1 --> D2
  W1 --> W2
```

## Same-boot A/B Results (`main 39cedd0b` vs `perf/vldb-wave8`)

### Build & Verify (`build-disk --build-external`, `verify`)

| Suite | Build `main` | Build Wave 8 | Speedup | Verify `main` | Verify Wave 8 | Speedup | `MANIFEST` (both) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| BSBM-BI (~10M) | 11.810 s | 11.752 s | **1.00×** | 11.110 s | 10.591 s | **1.05×** | `25ca96cd8247a970` |
| LUBM (~10M) | 16.821 s | 16.778 s | **1.00×** | 11.143 s | 10.765 s | **1.04×** | `ab93a4404e5e7b49` |
| WatDiv (~5M) | 7.321 s | 7.169 s | **1.02×** | 4.930 s | 4.731 s | **1.04×** | `bacde39c202d739d` |

### Background Statistics Build (`serve` stderr `statistics ready after`)

| Suite | `main` (s) | Wave 8 (s) | Speedup |
| --- | ---: | ---: | ---: |
| BSBM-BI (~10M) | 2.59 | **2.52** | **1.03×** |
| LUBM (~10M) | 2.74 | **2.64** | **1.04×** |
| WatDiv (~5M) | 1.23 | **1.19** | **1.03×** |

### Warm HTTP Queries (`serve --disk --cache-mb=6144 --no-stats`, median of 5 drains after 2 warm-ups)

| Suite | Query | `main` (ms) | Wave 8 (ms) | Speedup | Payload (bytes) | Canonical Answer |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| BSBM-BI | `bi_q1_factorized_tree` | 39.49 | **38.51** | **1.03×** | 1,790 | `10:8352a627bd96a0f7` |
| BSBM-BI | `bi_q3_shared_ranges` | 167.29 | 178.96\* | 0.93×\* | 1,651 | `10:e75a18b109875073` |
| BSBM-BI | `bi_q4_expr_not_exists` | 14.32 | **13.80** | **1.04×** | 1,709 | `10:34014343b29c04e3` |
| LUBM | `lubm_q9_triangle_wcoj` | 960.89 | **929.28** | **1.03×** | 298,295,696 | `1200000:a07970fff52e34c6` |
| LUBM | `lubm_q14_large_scan` | 259.71 | **258.34** | **1.01×** | 102,568,938 | `1200000:f15b2d0a06e41251` |
| LUBM | `lubm_agg_dept_score` | 123.74 | **116.11** | **1.07×** | 2,679 | `10:69314764ccb5d8f7` |
| WatDiv | `watdiv_c3_star_center` | 342.03 | **337.94** | **1.01×** | 65,648,245 | `833334:4e93c77e41754968` |
| **Total** | **Sum of 7 query medians** | **1,907.47** | **1,872.94** | **1.02×** | — | **7/7 exact match** |

\* `bi_q3_shared_ranges` suite variance note: independent re-measurement showed overlapping distributions — baseline `[170.71, 173.7, 173.72, 179.09, 190.02]` (**173.72 ms** median) vs Wave 8 `[167.25, 170.6, 177.42, 184.71, 186.2]` (**177.42 ms** median).

### Key Catch Fixed Before PR

An initial version of `DiskIndex::scan_range_into` skipped populating the block cache on cache misses, which caused `lubm_agg_dept_score` to regress to **144.69 ms (0.85×)**. Splitting the API into cached `scan_range_into` and explicit `scan_range_into_uncached` eliminated the regression and flipped `lubm_agg_dept_score` to **116.11 ms (1.07×)**.

All three `MANIFEST` SHA-256 digests and all seven canonical JSON answer hashes match byte-for-byte.

## Cumulative Speedup vs Original Baseline (`main e5f0b33a`)

Reference baseline numbers from [perf-vldb-sota-v1.md](perf-vldb-sota-v1.md).

### `build-disk --build-external`

| Suite | Baseline (`e5f0b33a`) | Wave 8 | Cumulative Speedup |
| --- | ---: | ---: | ---: |
| BSBM-BI (~10M) | 18.603 s | **11.752 s** | **1.58×** |
| LUBM (~10M) | 23.905 s | **16.778 s** | **1.42×** |
| WatDiv (~5M) | 8.749 s | **7.169 s** | **1.22×** |

### Warm HTTP Queries

| Suite | Query | Baseline (`e5f0b33a`) | Wave 8 | Cumulative Speedup |
| --- | --- | ---: | ---: | ---: |
| BSBM-BI | `bi_q4_expr_not_exists` | 173.09 ms | **13.80 ms** | **12.54×** |
| BSBM-BI | `bi_q3_shared_ranges` | 502.72 ms | **177.42 ms**† | **2.83×** |
| BSBM-BI | `bi_q1_factorized_tree` | 71.84 ms | **38.51 ms** | **1.87×** |
| LUBM | `lubm_q14_large_scan` | 374.14 ms | **258.34 ms** | **1.45×** |
| LUBM | `lubm_q9_triangle_wcoj` | 1,232.19 ms | **929.28 ms** | **1.33×** |
| LUBM | `lubm_agg_dept_score` | 164.98 ms | **116.11 ms** | **1.42×** |
| WatDiv | `watdiv_c3_star_center` | 425.66 ms | **337.94 ms** | **1.26×** |
| **Total** | **Sum of 7 query medians** | **2,944.62 ms** | **1,871.40 ms**† | **1.57×** |

† Uses the independent re-measurement median for `bi_q3_shared_ranges` (`177.42 ms`; suite run was `178.96 ms`, yielding a sum of `1,872.94 ms`, still **1.57×**).
