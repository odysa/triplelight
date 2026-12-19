# Wave 11 · Smaller disk indexes and aggregate execution

On one GCP `n2-highmem-4` boot, switching the four triple orders to CRC-32C saved **10,158,400 bytes** across three synthetic stores. Each new store passed exhaustive verification. The candidate also verified all three older stores and reproduced all seven canonical answers on both formats. The strongest query improvement was the integer star aggregate. The seven-query total is sensitive to large response drains.

## What changed

```mermaid
flowchart LR
  subgraph Before["Before · f1d09887"]
    A["Index block"] --> B["SHA-256 per block · 48 B metadata in RAM"]
    C["Star windows"] --> D["Group vectors and per-row probes"]
    E["Tree and anti-join"] --> F["Hash lookups and sorting"]
  end
  subgraph After["After · 89ccf5ad"]
    G["Index block"] --> H["CRC-32C · 16 B metadata in RAM"]
    G --> I["Legacy SHA-256 on older indexes"]
    J["Overlapped scans"] --> K["Integer accumulators with overflow guard"]
    L["Tree and anti-join"] --> M["Dense lookup or sparse map · ordered merge"]
  end
```

New triple and quad indexes store four checksum bytes per block instead of 32. The directory identity remains SHA-256. This changes the integrity tradeoff and requires newer readers after a build or compaction. See [persistence and rollback](persistence.md). A dense tree lookup skips queries with memory budgets. Parallel numeric folds require a bound that rules out intermediate overflow. The regression tests exercise a sum spanning worker boundaries and a small tree with more than 2⁶³ solutions.

## Same-boot A/B

See the [reproduction instructions](../bench/vldb/README.md). Both Linux x86-64 binaries were built with Rust 1.100.0, `cargo build --release --locked --features server --bin triplelight`. The host had 4 vCPUs, 31 GiB RAM, Ubuntu 24.04 and a 50 GB SSD persistent disk. A is `f1d09887`, B is `89ccf5ad`. Inputs are [deterministic generators](../bench/vldb/workload.py) with [line counts and hashes](../bench/results/vldb-wave11/inputs.txt). These stress cases use patterns inspired by BSBM, LUBM and WatDiv. They differ from the official benchmark datasets and query sets.

Build uses one `build-disk --build-external` per revision, A then B. Build times are descriptive single observations. File sizes sum logical lengths including the manifest. Verification and background statistics each use three interleaved A/B pairs on native stores, reporting medians in seconds. Statistics are the server’s logged interval, excluding time before the worker starts.

| Input | A bytes | B bytes | Saved | Build s | Verify s | Stats s |
|---|---:|---:|---:|---:|---:|---:|
| bsbm | 126,972,613 | 122,944,421 | 4,028,192 | 10.610 → 10.401 | 4.821 → 4.501 | 1.06 → 0.89 |
| lubm | 147,275,716 | 143,023,188 | 4,252,528 | 15.007 → 14.880 | 4.340 → 3.939 | 1.12 → 0.84 |
| watdiv | 53,633,428 | 51,755,748 | 1,877,680 | 6.513 → 6.557 | 1.958 → 1.833 | 0.48 → 0.41 |

Each server ran alone with `serve --disk --cache-mb=6144 --no-stats`. Each query used two full warm-up drains followed by five timed SPARQL JSON drains over loopback. The first warm-up was checked by sorting typed bindings including duplicates and comparing a SHA-256 digest. The digest preserves multiplicity and discards row order. Each query has one server start per revision. Small differences need replication.

| Query | A ms | B ms | Latency change | Rows and digest prefix |
|---|---:|---:|---:|---|
| `bi_q1_factorized_tree` | 35.86 | 36.04 | +0.5% | `10:8352a627bd96a0f7` |
| `bi_q3_shared_ranges` | 160.79 | 158.48 | -1.4% | `10:e75a18b109875073` |
| `bi_q4_expr_not_exists` | 11.44 | 11.27 | -1.5% | `10:34014343b29c04e3` |
| `lubm_q9_triangle_wcoj` | 848.67 | 858.33 | +1.1% | `1200000:a07970fff52e34c6` |
| `lubm_q14_large_scan` | 257.90 | 244.37 | -5.2% | `1200000:f15b2d0a06e41251` |
| `lubm_agg_dept_score` | 33.82 | 27.18 | -19.6% | `10:69314764ccb5d8f7` |
| `watdiv_c3_star_center` | 210.56 | 204.44 | -2.9% | `833334:4e93c77e41754968` |
| Sum of seven medians | 1559.04 | 1540.11 | -1.2% | 7/7 matched |

[Raw samples and format checks](../bench/results/vldb-wave11/ab.json) include all four magic headers, native manifests, exact file sizes, full answer digests and compatibility runs. The [earlier run](../bench/results/vldb-wave11/original.json) used `9bd47933` before the overflow and cancellation safeguards. It totaled 1,577.27 → 1,589.38 ms. Results from different runs are kept separate.

## Correction to the earlier competitor comparison

On a second dedicated `n2-highmem-4`, QLever `173d20c` retained an unpinned entry before 19 of 28 requests despite `-c 1MB -e 1MB -E 1MB -k 0`. The original configuration allowed reuse. Sending `?cmd=clear-cache-complete` and verifying `?cmd=cache-stats` outside each timed interval produced zero entries before every drain. This clears query results and intermediates while leaving filesystem caches warm. The tiny warm medians from Wave 10 cannot establish an execution-time gap.

| Synthetic case | Earlier QLever ms | QLever after explicit clear ms | TripleLight 9bd47933 with stats ms | Answer check |
|---|---:|---:|---:|---|
| Tree | 8.00 | 97.45 | 40.25 | Numeric match |
| Shared ranges | 474.45 | 483.75 | 183.42 | Numeric match |
| Anti-join | 4.55 | 921.91 | 13.09 | Different numeric types and values, exclude |
| Integer star | 2.93 | 126.95 | 30.88 | Numeric match |

[QLever cache observations](../bench/results/vldb-wave11/qlever-clear.json) and [TripleLight stats-on drains](../bench/results/vldb-wave11/stats-on.json) use the second host. Numeric normalization permits lexical differences. The comparison has different cache policies and lacks matched process memory caps. It is a diagnostic, insufficient for a general ranking. Store sizes under `store_mb` in these two JSON files use MiB.
