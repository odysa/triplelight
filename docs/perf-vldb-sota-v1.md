# VLDB Performance Optimization Report (`perf/vldb-sota`)

Same-boot A/B evaluation comparing baseline `main` (`e5f0b33a`) against `perf/vldb-sota` (`b98f9eb5`) on Google Cloud `n2-highmem-4` (matching the instance class used in [benchmarks-development.md](benchmarks-development.md)).

## Environment & Methodology

- **Machine:** GCP `n2-highmem-4` (`us-central1-a`), 4 vCPUs, 32 GiB RAM, 100 GB `pd-ssd`, Debian 12 (x86-64).
- **Build:** `rustc 1.100.0`, `cargo build --release --features server --bin triplelight` (`mimalloc` global allocator).
- **Datasets (deterministic generators):**
  - **BSBM-BI (~10M triples, 1.26 GB):** 80 product types, 1,000 producers, 10,000 reviewers, 40 features, 80,000 products, 1.6M reviews, 800k offers.
  - **LUBM (~10M triples, 1.60 GB):** 1.2M students, 24k faculty, 48k courses.
  - **WatDiv (~5M triples, 565 MB):** 500k users with multi-valued `likes`/`friendOf` and 6-way star topology.
- **Storage & verification:** `build-disk <data.nt> <dir> --build-external` with byte-for-byte `MANIFEST` SHA-256 identity check; `verify <dir>` decoding and validating every index and dictionary block.
- **Queries:** Warm HTTP server (`serve <dir> <port> --disk --cache-mb=6144 --no-stats`), 2 warm-up drains + 5 timed complete SPARQL JSON drains per query (median reported). Canonical sorted JSON row hashes were asserted identical between baseline and optimized binaries on every query.
- **Byte-identity:** All 3 on-disk store formats (`RDFSNAP6`, `RDFIDX04`, `RDFDID03`/`RDFDID04`) are **100% byte-identical** between `main` and `perf/vldb-sota`.

## GCP `n2-highmem-4` Same-Boot A/B Results

### Disk Build & Verification

| Suite | Operation | Baseline (`e5f0b33a`) | Optimized (`b98f9eb5`) | Speedup | `MANIFEST` SHA-256 |
| --- | --- | ---: | ---: | ---: | --- |
| BSBM-BI 10M | `build-disk --build-external` | 18.603 s | **13.119 s** | **1.42×** | `25ca96cd8247a970` (identical) |
| LUBM 10M | `build-disk --build-external` | 23.905 s | **18.716 s** | **1.28×** | `ab93a4404e5e7b49` (identical) |
| WatDiv 5M | `build-disk --build-external` | 8.749 s | **7.863 s** | **1.11×** | `bacde39c202d739d` (identical) |
| BSBM-BI 10M | `verify` (all blocks) | 16.290 s | **11.610 s** | **1.40×** | — |
| LUBM 10M | `verify` (all blocks) | 16.900 s | **11.739 s** | **1.44×** | — |
| WatDiv 5M | `verify` (all blocks) | 7.148 s | **5.183 s** | **1.38×** | — |

### Warm HTTP SPARQL JSON Queries

| Suite | Query | Baseline (`e5f0b33a`) | Optimized (`b98f9eb5`) | Speedup | Rows : Answer Hash | JSON Bytes |
| --- | --- | ---: | ---: | ---: | --- | ---: |
| BSBM-BI 10M | `bi_q3_shared_ranges` | 502.72 ms | **196.05 ms** | **2.56×** | `10:e75a18b109875073` | 1,651 |
| BSBM-BI 10M | `bi_q1_factorized_tree` | 71.84 ms | **40.52 ms** | **1.77×** | `10:8352a627bd96a0f7` | 1,790 |
| LUBM 10M | `lubm_q14_large_scan` | 374.14 ms | **231.39 ms** | **1.62×** | `1200000:f15b2d0a06e41251` | 102,568,938 |
| LUBM 10M | `lubm_q9_triangle_wcoj` | 1,232.19 ms | **789.31 ms** | **1.56×** | `1200000:a07970fff52e34c6` | 298,295,696 |
| WatDiv 5M | `watdiv_c3_star_center` | 425.66 ms | **314.76 ms** | **1.35×** | `833334:4e93c77e41754968` | 65,648,245 |
| LUBM 10M | `lubm_agg_dept_score` | 164.98 ms | **130.73 ms** | **1.26×** | `10:69314764ccb5d8f7` | 2,679 |
| BSBM-BI 10M | `bi_q4_expr_not_exists` | 173.09 ms | **152.07 ms** | **1.14×** | `10:34014343b29c04e3` | 1,709 |
| **Total (7 queries)** | **Sum of medians** | **2,944.62 ms** | **1,854.83 ms** | **1.59×** | **7/7 exact match** | — |

Every new execution strategy was confirmed active via `/explain` on the GCP VM (`factorized-tree`, `shared-count-join-dense`, `project-star-center`, stateful-cursor `leapfrog`, flat `Project(Bgp)`).

## Summary of Optimizations

### Zero-Materialization Analytical Execution (`triplelight-exec`)
- **Factorized Tree Aggregation** (`agg/factorized.rs`): Bottom-up Yannakakis / InsideOut cardinality propagation for acyclic `GROUP BY ?g COUNT(*)` / `COUNT(?v)` BGPs, with **min-cardinality-first sibling ordering**, **fused 2-hop pass-through chain propagation** (zero intermediate bridge `HashMap`s), and parallel stateful `Probe::seek` loops.
- **Shared Multi-Counter Execution & Adaptive Index Transposition** (`agg/shared.rs`): Fuses compatible range-filtered `COUNT` subqueries (including `xsd:dateTime` / `xsd:date` ranges with no 15% selectivity cap) into one tagged parallel scan, selecting cache-friendly direct-indexed `[u32; 2]` dense tiles when the key ID span is tight and falling back to sparse `IdMap<[u64; 2]>` when fragmented.
- **Parallel Multiplicity-Aware Star Projection & RLE JSON** (`bgp/mod.rs`, `bgp/flat.rs`, `results.rs`): Projects single-center star BGPs by intersecting center candidates (with single-list scan + pattern-0 count fusion) and multiplying leaf cardinalities in parallel chunks, feeding a non-decreasing RLE 1-column JSON serializer that decodes each unique ID once.
- **Zero-Explosion Flat Pipeline & Fast-Group Aggregation** (`bgp/flat.rs`, `agg/mod.rs`, `agg/flat.rs`, `expr/filter.rs`): Evaluates `[Slice] -> [Distinct|Reduced] -> Project -> (Bgp | Filter(Bgp))` and general fast-group BGPs (`COUNT`/`SUM`/`AVG`/`MIN`/`MAX`/`SAMPLE` over bare variables or pure single-variable expressions) directly over flat `Vec<TermId>` buffers without allocating `Vec<Row>`, plus `HAVING` duplicate-`COUNT` alias support and morsel-driven parallel `COUNT`.
- **Stateful-Cursor, Fanout-Ordered Leapfrog Triejoin (WCOJ)** (`bgp/mod.rs`): Threads per-worker stateful `Probe` cursors through `lf_depth` / `lf_count_depth`, uses stack-allocated iterator arrays, orders iterators by prefix cardinality, and parallelizes `extend_range` / `extend_member_set` / `extend_hash`.
- **Deduplicated `EXISTS` / `NOT EXISTS` & In-Place Filtering** (`expr/filter.rs`, `lib.rs`): Deduplicates repeated probe keys in `exists_batch` (0/1/2-slot zero-alloc fast paths), compacts pushed filters in place, and short-circuits all-unbound `Project`.

### Storage, Dictionary, Ingestion & Planner (`triplelight-storage`, `triplelight-core`, `triplelight-plan`)
- **Flat-Arena `DecodedBlock` & Unchecked Trusted-Block Decoder** (`term_block_codec.rs`, `lazy_dictionary.rs`): Replaces `Vec<(TermId, Term)>` with contiguous `ids: Box<[TermId]>` + `nt_arena: Box<[u8]>`, skips redundant RFC 3987 / BCP 47 parsing after SHA-256 verification (`canonical == false`), switches `DictionaryCache` to `RwLock` + `AtomicBool` reference bits, adds packed `last_ids: Vec<u64>`, and adds a sorted `with_ids` gallop fast path.
- **Zero-Spill Streaming `FixedSort`, Adaptive MSB Radix Sort & Single-Pass Index Writer** (`fixed_sort.rs`, `disk_index.rs`, `external_build.rs`): In-place adaptive MSB radix sort (with Rayon parallelism for `FixedSort<17>`), zero-spill single-run `finish_stream`, byte-identical single-pass `write_index_seekable`, and full-wave `index_workers`.
- **Arena `ExternalSort`, SWAR N-Triples Parser & Codec Polish** (`external_sort.rs`, `external_build.rs`, `ntriples.rs`, `block_codec.rs`, `disk_index.rs`, `memory.rs`): Flat byte arena + inline 8-byte prefix sort, SWAR 8-byte/iter N-Triples line/escape scanning with zero-copy borrowed lines and 256 KiB shard readers, stack-allocated 64-bit word bit-packing/unpacking, and split `DiskIndex` `last_keys` directory.
- **Stats & DP Planner** (`stats.rs`, `planner.rs`): Coalesced `(s, p)` runs, literal-tag early skip in `PairBuilder::push`, reusable `BgpScratch`, and allocation-free bitmask/stack-array `PrefixModel::rows_mask`.

## Verification Gates

- `cargo test --workspace --lib`: **all passed, 0 failures** (`triplelight-storage`: 161 passed; `triplelight-exec`: 57 passed; `triplelight-core`: 9 passed).
- `cargo clippy --workspace --all-targets -- -D warnings`: **0 warnings, 0 errors**.
- `cargo check --workspace --features rdf-12`: **ok**.
- `ci/deslop.sh`: **`deslop: ok (1 known findings left)`** (0 new findings; `lib.rs` kept under 2,000 lines at 1,907 lines, `agg/factorized.rs` and `agg/shared.rs` implemented as `impl Ctx` methods).
