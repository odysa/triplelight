# Performance Report — Wave 7 (Eager Anti-Join Aggregation, Parallel JSON, Zero-Alloc NT Ingest, Parallel Leapfrog)

Measured on a single GCP `n2-highmem-4` VM (`Intel(R) Xeon(R) CPU @ 2.80GHz`, 4 vCPUs, 31 GiB RAM, 50 GB `pd-ssd`, Ubuntu 24.04 LTS, Rust `1.100.0`) using same-boot A/B comparison against merged `main` (`1d745259`, post-PR #372).

## What changed

1. **Eager Anti-Join Aggregation (`crates/triplelight-exec/src/agg/anti_join.rs`)**
   - Implements Yan & Larson (VLDB '94) eager aggregation for BSBM BI Q4-style `[NOT] EXISTS` queries.
   - Evaluates `left` once for distinct group keys, evaluates `right` once into a flat buffer, pre-aggregates per hub key `?k`, and scans the anti-join predicate once per group key in parallel via Rayon.
2. **Parallel JSON Serialization (`crates/triplelight-exec/src/results.rs`)**
   - Skips `needs_escape` scanning for valid IRIs and datatype IRIs.
   - Parallelizes sorted/RLE single-column and multi-column JSON row formatting with Rayon (`>= 8192` rows).
3. **Zero-Alloc N-Triples Ingest (`crates/triplelight-core/src/ntriples.rs`, `crates/triplelight-storage/src/external_build.rs`)**
   - Adds `for_each_ntriples_raw` passing borrowed canonical term slices directly into `dedup_shard`, allocating a `String` only on cache miss.
4. **Leapfrog WCOJ Optimizations (`crates/triplelight-exec/src/bgp/mod.rs`)**
   - Reuses constant-prefix counts, performs sequential level-0 scans with coarse Rayon chunking (`2048`), and probes small leading iterators (`<= 8`) directly via `Probe::seek`.
   - Gates single-iterator `for_each_distinct` scans behind `allow_scan: bool` so `count_star` and `count_leapfrog` remain scan-free.
5. **Deep-Module Unification (`crates/triplelight-exec/src/agg/`, `crates/triplelight-exec/src/lib.rs`)**
   - Moves `eval_group`, `group_rows`, `group_spilled`, and `group_general` from `lib.rs` into `agg/mod.rs`.
   - Narrows internal `agg` submodule helpers to `pub(super)` / private and encapsulates all `agg/{anti_join,factorized,shared}.rs` logic inside `impl<S: Snapshot + ?Sized> Ctx<'_, S>` so `agg` exposes only `eval_group` and `try_shared_count_join` to `lib.rs`.
   - Passes `ci/deslop.sh` (`deslop: ok (1 known findings left)`).

## Structure before / after

```mermaid
flowchart LR
  subgraph Before["Before (main 1d745259)"]
    L1["lib.rs\n(eval_group, group_rows,\ngroup_spilled, group_general)"]
    A1["agg/\n(count, flat, general, spilled,\nfactorized, shared)\n+ free helpers & impls"]
    L1 -->|"7 pub(crate) hooks"| A1
  end
  subgraph After["After (perf/vldb-wave7)"]
    L2["lib.rs\n(delegates eval_group &\ntry_shared_count_join)"]
    A2["agg/ (deep module)\nmod.rs: eval_group + group_*\nanti_join, factorized, shared,\ncount, flat, general, spilled\n(all inside impl Ctx)"]
    L2 -->|"2 pub(crate) entry points"| A2
  end
```

## Same-boot A/B Results (`main 1d745259` vs `perf/vldb-wave7`)

### Build & Verify (`build-disk --build-external`, `verify`)

| Suite | Build `main` | Build Wave 7 | Speedup | Verify `main` | Verify Wave 7 | Speedup | `MANIFEST` (both) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| BSBM-BI (~10M) | 12.684 s | 11.750 s | **1.08×** | 11.207 s | 11.126 s | **1.01×** | `25ca96cd8247a970` |
| LUBM (~10M) | 17.878 s | 17.405 s | **1.03×** | 11.489 s | 11.095 s | **1.04×** | `ab93a4404e5e7b49` |
| WatDiv (~5M) | 7.630 s | 7.352 s | **1.04×** | 4.942 s | 4.889 s | **1.01×** | `bacde39c202d739d` |

### Warm HTTP Queries (`serve --disk --cache-mb=6144 --no-stats`, median of 5 drains after 2 warm-ups)

| Suite | Query | `main` (ms) | Wave 7 (ms) | Speedup | Payload (bytes) | Canonical Answer |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| BSBM-BI | `bi_q4_expr_not_exists` | 144.73 | **14.00** | **10.33×** | 1,709 | `10:34014343b29c04e3` |
| BSBM-BI | `bi_q3_shared_ranges` | 186.71 | 173.56 | **1.08×** | 1,651 | `10:e75a18b109875073` |
| BSBM-BI | `bi_q1_factorized_tree` | 39.54 | 40.10 | 0.99× | 1,790 | `10:8352a627bd96a0f7` |
| LUBM | `lubm_q9_triangle_wcoj` | 998.89 | 922.46 | **1.08×** | 298,295,696 | `1200000:a07970fff52e34c6` |
| LUBM | `lubm_q14_large_scan` | 274.19 | 271.00 | **1.01×** | 102,568,938 | `1200000:f15b2d0a06e41251` |
| LUBM | `lubm_agg_dept_score` | 124.57 | 123.40 | **1.01×** | 2,679 | `10:69314764ccb5d8f7` |
| WatDiv | `watdiv_c3_star_center` | 363.40 | 343.57 | **1.06×** | 65,648,245 | `833334:4e93c77e41754968` |
| **Total** | **Sum of 7 query medians** | **2,132.03** | **1,888.09** | **1.13×** | — | **7/7 exact match** |

All three `MANIFEST` SHA-256 digests and all seven canonical JSON answer hashes match byte-for-byte.
