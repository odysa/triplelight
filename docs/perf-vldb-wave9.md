# Performance Report — Wave 9 (Parallel Stats, Parallel Verify/BlockWriter, Singleflight Dict, Branchless In-Block Search, Zero-Copy Exec)

Measured on a single GCP `n2-highmem-4` VM (4 vCPUs / 2 physical cores, 31 GiB RAM, 50 GB `pd-ssd`, Ubuntu 24.04 LTS, Rust `1.100.0`) using same-boot A/B comparison against merged `main` (`8229174f`, post-PR #375).

## What changed

1. **Parallel `WithTables` Statistics Shard Forwarding (`crates/triplelight-plan/src/stats.rs`, `crates/triplelight-plan/src/stats_tests.rs`, `crates/triplelight-storage/src/store/wide_tables.rs`, `src/bin/triplelight.rs`)**
   - Adds `WithTables::scan_for_stats_shards` and forwards `Backend::scan_for_stats_shards`, fixing the silent 1-shard fallback that kept background stats builds single-threaded on `WithTables` snapshots.
   - Replaces unbounded per-shard spawning with a bounded `available_parallelism()` worker pool pulling shards dynamically in `stats.rs`, plus pre-reserving `merged.subjects` / `merged.subject_sets` in `merge_builders`.
2. **In-Block Search & Guarded Reference Bits (`crates/triplelight-storage/src/disk_index.rs`) — `perf/inblock-search-1213`**
   - Uses a 16-row linear scan before galloping on in-block lookups, branchless `row_lt`/`row_le` comparisons, and guarded `referenced` stores to avoid unnecessary dirty cache-line writes.
3. **Dictionary Singleflight Miss Deduplication (`crates/triplelight-storage/src/lazy_dictionary/mod.rs`, `crates/triplelight-storage/src/lazy_dictionary/tests.rs`) — `perf/dict-inflight-on-pool`**
   - Adds singleflight `Condvar` coordination with a `generation` guard on cold dictionary misses so concurrent readers wait on an in-flight block decode instead of redundantly decoding the same block.
   - Splits unit tests into `lazy_dictionary/tests.rs` to keep the module narrow and readable.
4. **Parallel `BlockWriter`, Parallel `verify_permutations` & Larger `BufWriter`s (`crates/triplelight-storage/src/disk_index.rs`, `crates/triplelight-storage/src/disk_snapshot/mod.rs`, `crates/triplelight-storage/src/external_build.rs`)**
   - Parallelizes `BlockWriter` zstd compression and SHA-256 hashing in batches (`ENCODE_BATCH_BLOCKS = 32`).
   - Parallelizes `DiskSnapshot::verify_permutations` in 64-block chunks across non-SPO permutations using `base.contains(&spo)?`.
   - Adds `check_text_order_with_ranges` so Phase 4 verification checks dense contiguous kind ID intervals directly before falling back to `with_term`.
   - Bumps `BufWriter` capacities in `external_build.rs` (256 KiB for dictionary/quads, 1 MiB for `.triples.raw`).
5. **1-Entry Probe Cache & POS Bound Counting (`crates/triplelight-exec/src/bgp/mod.rs`, `crates/triplelight-exec/src/bgp/sorted_probe_tests.rs`, `crates/triplelight-exec/src/range.rs`) — `reuse/count-251` & PR #368**
   - Adds a 1-entry `LastProbe` cache per morsel in `Bgp::count_binary` and splits sorted-probe tests into `bgp/sorted_probe_tests.rs`.
   - Uses a stateful `Perm::Pos` cursor and counts matching object bounds before allocating `objects` in `range.rs::object_range` / `objects_until`.
6. **Zero-Copy `flat` Reuse, Bulk Probe & Streaming JSON Fast Paths (`crates/triplelight-exec/src/bgp/flat.rs`, `crates/triplelight-exec/src/bgp/mod.rs`, `crates/triplelight-exec/src/results.rs`)**
   - `lubm_q14`: zero-copy `flat` buffer reuse in `try_flat_select`, bulk `extend_from_slice` in `Bgp::probe_row`, and compile-time-literal formatting in `rows_json_sorted_1col` with `+4` slack.
   - `lubm_q9`: `chunk.to_vec()` fast path, `SolutionsWriter::row_ids`, and merged `"\"}` literal push in `term_ref_json`.
   - *Benchmarked and removed:* a `WindowDict` prototype was tested and removed after A/B measurement showed `0.92×` on the warm 6 GiB RAM cache.
7. **Bounded Work-Stealing Aggregation & Zero-Alloc Helpers (`crates/triplelight-exec/src/agg/shared.rs`, `crates/triplelight-exec/src/agg/mod.rs`, `crates/triplelight-exec/src/agg/count.rs`, `crates/triplelight-exec/src/expr/mod.rs`)**
   - `agg/shared.rs`: uses a bounded `n_workers` pool with dynamic `AtomicUsize` work-stealing and hoisted `key_probe`, fixing a 16-tile allocation blowup.
   - `agg/mod.rs` & `agg/count.rs`: zero-alloc `literal_num` / `term_ref_num`, a 1-entry key cache in `fast_group_iter`, and zero-copy `matching_tail` / `matching_rows` fast paths in `count_distinct`.

## Structure before / after

```mermaid
flowchart LR
  subgraph Before["Before (main 8229174f)"]
    S1["WithTables / Backend\n(silent 1-shard stats fallback,\nunbounded shard spawns)"]
    D1["lazy_dictionary.rs\n(redundant cold misses,\ninline tests) +\nserial BlockWriter / verify"]
    E1["exec\n(allocating flat select,\nper-row probe_row pushes,\n16-tile agg/shared alloc blowup)"]
  end
  subgraph After["After (perf/vldb-wave9)"]
    S2["WithTables / Backend\n(scan_for_stats_shards forwarding,\nbounded available_parallelism pool)"]
    D2["lazy_dictionary/mod.rs + tests.rs\n(Condvar singleflight + generation guard)\n+ parallel BlockWriter (32-block batches)\n+ chunk-parallel verify_permutations"]
    E2["exec\n(zero-copy flat + bulk probe_row,\nLastProbe + POS bound counting,\nbounded work-stealing agg/shared)"]
  end
  S1 --> S2
  D1 --> D2
  E1 --> E2
```

## Same-boot A/B Results (`main 8229174f` vs `perf/vldb-wave9`)

### Wave 9c — Build & Verify (`build-disk --build-external`, `verify`)

| Suite | Build `main` | Build Wave 9c | Speedup | Verify `main` | Verify Wave 9c | Speedup | `MANIFEST` (both) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| BSBM-BI (~10M) | 11.796 s | **10.584 s** | **1.11×** | 10.589 s | **4.678 s** | **2.26×** | `25ca96cd8247a970` |
| LUBM (~10M) | 16.765 s | **15.056 s** | **1.11×** | 10.818 s | **4.357 s** | **2.48×** | `ab93a4404e5e7b49` |
| WatDiv (~5M) | 7.176 s | **6.600 s** | **1.09×** | 4.820 s | **1.953 s** | **2.47×** | `bacde39c202d739d` |

### Wave 9b — Background Statistics Build (3 interleaved runs, median)

Fixing the `WithTables`/`Backend` `scan_for_stats_shards` forwarding unlocked true multi-shard stats builds on disk snapshots (overall wall-clock **2.20–2.24×**).

| Suite | `main` (s) | Wave 9b (s) | Speedup |
| --- | ---: | ---: | ---: |
| BSBM-BI (~10M) | 2.52 | **1.11** | **2.27×** |
| LUBM (~10M) | 2.65 | **1.17** | **2.26×** |
| WatDiv (~5M) | 1.19 | **0.51** | **2.33×** |

### Wave 9c — Warm HTTP Queries (`serve --disk --cache-mb=6144 --no-stats`, median of 5 drains after 2 warm-ups)

| Suite | Query | `main` (ms) | Wave 9c (ms) | Speedup | Payload (bytes) | Canonical Answer |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| BSBM-BI | `bi_q1_factorized_tree` | 39.31 | **36.76** | **1.07×** | 1,790 | `10:8352a627bd96a0f7` |
| BSBM-BI | `bi_q3_shared_ranges` | 174.78 | 183.13\* | 0.95×\* | 1,651 | `10:e75a18b109875073` |
| BSBM-BI | `bi_q4_expr_not_exists` | 14.13 | **12.24** | **1.15×** | 1,709 | `10:34014343b29c04e3` |
| LUBM | `lubm_q9_triangle_wcoj` | 892.85 | **879.51** | **1.02×** | 298,295,696 | `1200000:a07970fff52e34c6` |
| LUBM | `lubm_q14_large_scan` | 250.29 | **238.83** | **1.05×** | 102,568,938 | `1200000:f15b2d0a06e41251` |
| LUBM | `lubm_agg_dept_score` | 116.00 | 117.25 | 0.99× | 2,679 | `10:69314764ccb5d8f7` |
| WatDiv | `watdiv_c3_star_center` | 353.56 | **237.25** | **1.49×** | 65,648,245 | `833334:4e93c77e41754968` |
| **Total** | **Sum of 7 query medians** | **1,840.92** | **1,704.97** | **1.08×** | — | **7/7 exact match** |

\* `bi_q3_shared_ranges` (`174.78 → 183.13 ms`) falls within the known run-to-run variance observed in [perf-vldb-wave8.md](perf-vldb-wave8.md) (baseline range `170.71–190.02 ms`, Wave 8 range `167.25–186.2 ms`).

All three `MANIFEST` SHA-256 digests and all seven canonical JSON answer hashes match byte-for-byte.

## Cumulative Speedup vs Original Baseline (`main e5f0b33a`)

Reference baseline numbers from [perf-vldb-sota-v1.md](perf-vldb-sota-v1.md) and [perf-vldb-wave8.md](perf-vldb-wave8.md).

### `build-disk --build-external` & `verify`

| Suite | Build Baseline (`e5f0b33a`) | Build Wave 9c | Build Speedup | Verify Baseline (`e5f0b33a`) | Verify Wave 9c | Verify Speedup |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BSBM-BI (~10M) | 18.603 s | **10.584 s** | **1.76×** | 16.290 s | **4.678 s** | **3.48×** |
| LUBM (~10M) | 23.905 s | **15.056 s** | **1.59×** | 16.900 s | **4.357 s** | **3.88×** |
| WatDiv (~5M) | 8.749 s | **6.600 s** | **1.33×** | 7.148 s | **1.953 s** | **3.66×** |

### Warm HTTP Queries

| Suite | Query | Baseline (`e5f0b33a`) | Wave 9c | Cumulative Speedup |
| --- | --- | ---: | ---: | ---: |
| BSBM-BI | `bi_q4_expr_not_exists` | 173.09 ms | **12.24 ms** | **14.14×** |
| BSBM-BI | `bi_q3_shared_ranges` | 502.72 ms | **183.13 ms** | **2.75×** |
| BSBM-BI | `bi_q1_factorized_tree` | 71.84 ms | **36.76 ms** | **1.95×** |
| LUBM | `lubm_q14_large_scan` | 374.14 ms | **238.83 ms** | **1.57×** |
| LUBM | `lubm_q9_triangle_wcoj` | 1,232.19 ms | **879.51 ms** | **1.40×** |
| LUBM | `lubm_agg_dept_score` | 164.98 ms | **117.25 ms** | **1.41×** |
| WatDiv | `watdiv_c3_star_center` | 425.66 ms | **237.25 ms** | **1.79×** |
| **Total** | **Sum of 7 query medians** | **2,944.62 ms** | **1,704.97 ms** | **1.73×** |
